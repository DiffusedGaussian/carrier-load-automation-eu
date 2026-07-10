"""Carrier verification endpoints (voice agent tool)."""

import logging

from fastapi import APIRouter, Depends

from api.auth import verify_api_key
from api.dependencies import get_carrier_verification_service
from api.telemetry import get_instruments, set_span_attributes
from core.domain.carrier import CarrierVerificationRequest, CarrierVerificationResponse
from services.carrier_verification.verification_service import CarrierVerificationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/carriers", tags=["Carrier Verification"])


@router.post("/verify", response_model=CarrierVerificationResponse)
async def verify_carrier(
    request: CarrierVerificationRequest,
    service: CarrierVerificationService = Depends(get_carrier_verification_service),
    _: bool = Depends(verify_api_key),
):
    """Verify a carrier's eligibility using their EU VAT ID. Requires X-API-Key header."""
    logger.info("VERIFY IN  — vat_id=%r", request.vat_id)
    result = await service.verify_by_vat_id(request.vat_id)
    _record_verification(result)
    if result.carrier:
        logger.info(
            "VERIFY OUT — eligible=%s name=%r reason=%s",
            result.carrier.is_eligible,
            result.carrier.company_name,
            result.carrier.eligibility_reason or "ok",
        )
    else:
        logger.info("VERIFY OUT — success=%s error=%s", result.success, result.error)
    return result


@router.get("/verify/{vat_id}", response_model=CarrierVerificationResponse)
async def verify_carrier_get(
    vat_id: str,
    service: CarrierVerificationService = Depends(get_carrier_verification_service),
    _: bool = Depends(verify_api_key),
):
    """GET version of carrier verification for easier testing. Requires X-API-Key header."""
    result = await service.verify_by_vat_id(vat_id)
    _record_verification(result)
    return result


def _record_verification(result) -> None:
    """Add trace attributes and count the verification by result."""
    if result.carrier:
        outcome = "eligible" if result.carrier.is_eligible else "ineligible"
        set_span_attributes({
            "carrier.country": result.carrier.country_code or "unknown",
            "carrier.eligible": result.carrier.is_eligible,
            "carrier.authority_status": result.carrier.authority_status.value,
        })
    else:
        outcome = "invalid_input"
    get_instruments().carrier_verifications.add(1, {"result": outcome})
