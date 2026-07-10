"""
Carrier Verification Service — verifies EU carriers before they can book loads.

A carrier is eligible when both checks pass:
1. Their VAT ID is registered and valid (checked against the EU VIES REST API).
2. Their EU Community Licence (road-haulage operating authority) is active.

The VIES check is real when ``CARRIER_VERIFICATION__PROVIDER=vies`` (default).
The Community Licence check is always simulated — the EU licence register
(ERRU) is only accessible to national enforcement authorities and has no
public API. The simulation is deterministic on the VAT number so demo
scenarios are reproducible (see ``_licence_check``).

Falls back to fully mocked verification when the provider is ``mock`` or the
VIES API is unavailable.
"""

import asyncio
import logging
import re
from typing import Optional

import httpx
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from core.domain.carrier import CarrierInfo, CarrierVerificationResponse
from core.domain.enums import CarrierAuthorityStatus
from config.settings import CarrierVerificationSettings

logger = logging.getLogger(__name__)

# Member-state codes accepted by VIES (EL = Greece, XI = Northern Ireland)
_VIES_COUNTRY_CODES = {
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES", "FI", "FR",
    "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO",
    "SE", "SI", "SK", "XI",
}

_VAT_ID_PATTERN = re.compile(r"^([A-Z]{2})([0-9A-Z+*.]{2,12})$")


def parse_vat_id(raw: str) -> Optional[tuple[str, str]]:
    """Split a raw VAT ID into (country_code, number). Returns None if malformed."""
    cleaned = re.sub(r"[\s\-.]", "", raw or "").upper()
    match = _VAT_ID_PATTERN.match(cleaned)
    if not match:
        return None
    country, number = match.groups()
    if country not in _VIES_COUNTRY_CODES:
        return None
    return country, number


class CarrierVerificationService:
    """Verifies carrier VAT registration (VIES) and Community Licence status."""

    def __init__(self, settings: CarrierVerificationSettings) -> None:
        self._settings = settings
        self._provider = settings.provider.lower()
        self._base_url = settings.vies_base_url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=settings.timeout_seconds)

    async def close(self) -> None:
        """Close the underlying HTTP client and release connections."""
        await self._client.aclose()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
    )
    async def _get(self, url: str) -> dict:
        """Make GET request with retry logic."""
        response = await self._client.get(url)
        response.raise_for_status()
        return response.json()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def verify_by_vat_id(self, vat_id: str) -> CarrierVerificationResponse:
        """Verify a carrier using their EU VAT identification number."""
        parsed = parse_vat_id(vat_id)
        if not parsed:
            return CarrierVerificationResponse(
                success=False,
                error=(
                    "Invalid VAT ID format. Expected a country prefix followed by "
                    "the number, e.g. DE143454214 or ATU12345678."
                ),
            )
        country, number = parsed

        if self._provider == "mock":
            return await self._mock_verification(country, number)
        return await self._vies_verification(country, number)

    # ------------------------------------------------------------------
    # VIES provider (real VAT check + simulated licence check)
    # ------------------------------------------------------------------

    async def _vies_verification(self, country: str, number: str) -> CarrierVerificationResponse:
        url = f"{self._base_url}/ms/{country}/vat/{number}"
        try:
            data = await self._get(url)
        except httpx.HTTPStatusError as exc:
            logger.error(
                "VIES lookup for %s%s failed with HTTP %s — using mock",
                country, number, exc.response.status_code,
            )
            return await self._mock_verification(country, number)
        except Exception:
            logger.exception("VIES lookup failed for %s%s — using mock", country, number)
            return await self._mock_verification(country, number)

        # VIES flags temporary member-state outages via userError
        user_error = (data.get("userError") or "").upper()
        if user_error not in ("", "VALID", "INVALID"):
            logger.warning(
                "VIES unavailable for %s%s (userError=%s) — using mock",
                country, number, user_error,
            )
            return await self._mock_verification(country, number)

        if not data.get("isValid", False):
            return CarrierVerificationResponse(
                success=True,
                carrier=CarrierInfo(
                    vat_id=f"{country}{number}",
                    country_code=country,
                    vat_valid=False,
                    authority_status=CarrierAuthorityStatus.NOT_AUTHORIZED,
                    is_eligible=False,
                    eligibility_reason="VAT ID is not registered in VIES",
                ),
            )

        name = (data.get("name") or "").strip() or None
        address = " ".join((data.get("address") or "").split()) or None
        return CarrierVerificationResponse(
            success=True,
            carrier=self._apply_licence_check(
                country=country,
                number=number,
                company_name=name,
                address=address,
            ),
        )

    # ------------------------------------------------------------------
    # Community Licence check (simulated — ERRU has no public API)
    # ------------------------------------------------------------------

    @staticmethod
    def _licence_check(number: str) -> tuple[bool, Optional[str]]:
        """
        Deterministic licence status keyed on the VAT number:
          last digit 1 → licence suspended
          otherwise    → licence active

        Returns (active, suspended_since).
        """
        digits = re.sub(r"[^0-9]", "", number)
        if digits and digits[-1] == "1":
            return False, "2025-11-03"
        return True, None

    def _apply_licence_check(
        self,
        country: str,
        number: str,
        company_name: Optional[str],
        address: Optional[str],
        phone: Optional[str] = None,
        fleet_size: Optional[int] = None,
    ) -> CarrierInfo:
        """Combine a valid VAT result with the simulated licence status."""
        licence_active, suspended_since = self._licence_check(number)

        if licence_active:
            authority_status = CarrierAuthorityStatus.ACTIVE
            eligibility_reason = None
        else:
            authority_status = CarrierAuthorityStatus.SUSPENDED
            eligibility_reason = (
                f"EU Community Licence suspended since {suspended_since}"
            )

        return CarrierInfo(
            vat_id=f"{country}{number}",
            country_code=country,
            company_name=company_name,
            address=address,
            phone=phone,
            vat_valid=True,
            community_licence_active=licence_active,
            licence_suspended_since=suspended_since,
            fleet_size=fleet_size,
            authority_status=authority_status,
            is_eligible=licence_active,
            eligibility_reason=eligibility_reason,
        )

    # ------------------------------------------------------------------
    # Mock (development / testing fallback)
    # ------------------------------------------------------------------

    async def _mock_verification(self, country: str, number: str) -> CarrierVerificationResponse:
        """
        Deterministic mock keyed on the VAT number's last digit:
          0 → VAT not registered (not authorized)
          1 → VAT valid but licence suspended
          otherwise → fully eligible
        """
        await asyncio.sleep(0.5)

        digits = re.sub(r"[^0-9]", "", number)
        last_digit = int(digits[-1]) if digits else 9

        if last_digit == 0:
            return CarrierVerificationResponse(
                success=True,
                carrier=CarrierInfo(
                    vat_id=f"{country}{number}",
                    country_code=country,
                    company_name="Test Carrier (VAT Not Registered)",
                    vat_valid=False,
                    authority_status=CarrierAuthorityStatus.NOT_AUTHORIZED,
                    is_eligible=False,
                    eligibility_reason="VAT ID is not registered in VIES",
                ),
            )

        return CarrierVerificationResponse(
            success=True,
            carrier=self._apply_licence_check(
                country=country,
                number=number,
                company_name=f"Spedition Muster GmbH #{digits or number}",
                address=f"Industriestraße 12, 80339 München, {country}",
                phone="+49 89 1234567",
                fleet_size=18,
            ),
        )
