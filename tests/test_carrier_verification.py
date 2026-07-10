"""
Tests for CarrierVerificationService mock verification.

Mock rules (CARRIER_VERIFICATION__PROVIDER=mock):
  - VAT number ending in 0 → VAT not registered, NOT_AUTHORIZED, ineligible
  - VAT number ending in 1 → VAT valid but licence SUSPENDED, ineligible
  - All others             → ACTIVE, eligible
"""

import pytest

from config.settings import CarrierVerificationSettings
from core.domain.enums import CarrierAuthorityStatus
from services.carrier_verification.verification_service import (
    CarrierVerificationService,
    parse_vat_id,
)


@pytest.fixture
def service():
    """CarrierVerificationService forced to the mock provider."""
    return CarrierVerificationService(CarrierVerificationSettings(provider="mock"))


# ---------------------------------------------------------------------------
# Valid VAT IDs
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_eligible_carrier(service):
    resp = await service.verify_by_vat_id("DE123456789")
    assert resp.success is True
    assert resp.carrier is not None
    assert resp.carrier.is_eligible is True
    assert resp.carrier.authority_status == CarrierAuthorityStatus.ACTIVE
    assert resp.carrier.vat_valid is True
    assert resp.carrier.community_licence_active is True
    assert resp.error is None


@pytest.mark.asyncio
async def test_not_registered_carrier(service):
    resp = await service.verify_by_vat_id("DE123456780")
    assert resp.success is True
    assert resp.carrier.is_eligible is False
    assert resp.carrier.vat_valid is False
    assert resp.carrier.authority_status == CarrierAuthorityStatus.NOT_AUTHORIZED
    assert resp.carrier.eligibility_reason is not None


@pytest.mark.asyncio
async def test_suspended_licence_carrier(service):
    resp = await service.verify_by_vat_id("DE123456781")
    assert resp.success is True
    assert resp.carrier.is_eligible is False
    assert resp.carrier.vat_valid is True
    assert resp.carrier.community_licence_active is False
    assert resp.carrier.authority_status == CarrierAuthorityStatus.SUSPENDED
    assert resp.carrier.licence_suspended_since is not None


# ---------------------------------------------------------------------------
# Input format handling
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_lowercase_and_spaces_normalised(service):
    resp = await service.verify_by_vat_id("de 123 456 789")
    assert resp.success is True
    assert resp.carrier.vat_id == "DE123456789"


@pytest.mark.asyncio
async def test_austrian_vat_format(service):
    """Austrian VAT IDs have a 'U' after the country prefix (ATU...)."""
    resp = await service.verify_by_vat_id("ATU12345678")
    assert resp.success is True
    assert resp.carrier.country_code == "AT"
    assert resp.carrier.is_eligible is True


@pytest.mark.asyncio
async def test_vat_with_dashes_and_dots(service):
    resp = await service.verify_by_vat_id("DE-123.456.789")
    assert resp.success is True


@pytest.mark.asyncio
async def test_missing_country_prefix_returns_error(service):
    resp = await service.verify_by_vat_id("123456789")
    assert resp.success is False
    assert resp.error is not None


@pytest.mark.asyncio
async def test_non_eu_country_returns_error(service):
    """Switzerland is not in VIES — UID numbers can't be verified there."""
    resp = await service.verify_by_vat_id("CHE123456789")
    assert resp.success is False


@pytest.mark.asyncio
async def test_empty_vat_returns_error(service):
    resp = await service.verify_by_vat_id("")
    assert resp.success is False


# ---------------------------------------------------------------------------
# parse_vat_id
# ---------------------------------------------------------------------------

def test_parse_valid_german_vat():
    assert parse_vat_id("DE143454214") == ("DE", "143454214")


def test_parse_strips_formatting():
    assert parse_vat_id("de 143-454.214") == ("DE", "143454214")


def test_parse_rejects_unknown_country():
    assert parse_vat_id("XX123456789") is None


def test_parse_rejects_garbage():
    assert parse_vat_id("not-a-vat") is None
