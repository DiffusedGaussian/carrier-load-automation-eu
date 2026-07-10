"""Negotiation endpoint (voice agent tool)."""

import logging

from fastapi import APIRouter, Depends

from api.auth import verify_api_key
from api.dependencies import get_negotiation_service
from api.telemetry import get_instruments, set_span_attributes
from core.domain.negotiation import EvaluateOfferRequest, EvaluateOfferResponse
from services.negotiation.negotiation_service import NegotiationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Negotiation"])


@router.post("/negotiation/evaluate", response_model=EvaluateOfferResponse)
async def evaluate_offer(
    request: EvaluateOfferRequest,
    service: NegotiationService = Depends(get_negotiation_service),
    _: bool = Depends(verify_api_key),
):
    """Evaluate a carrier's rate offer. Called once per negotiation round. Requires X-API-Key header."""
    logger.info(
        "NEGOTIATE IN  — load=%s vat=%s offer=€%.0f loadboard=€%.0f round=%d",
        request.load_id, request.carrier_vat_id,
        request.carrier_offer, request.loadboard_rate, request.current_round,
    )
    result = await service.evaluate_offer(request)
    set_span_attributes({
        "negotiation.load_id": request.load_id,
        "negotiation.round": request.current_round,
        "negotiation.carrier_offer": request.carrier_offer,
        "negotiation.loadboard_rate": request.loadboard_rate,
        "negotiation.status": result.status.value,
        "negotiation.counter_offer": result.counter_offer,
    })
    get_instruments().offers_evaluated.add(1, {"status": result.status.value})
    logger.info(
        "NEGOTIATE OUT — accept=%s status=%s counter=€%s",
        result.accept, result.status.value,
        f"{result.counter_offer:,.0f}" if result.counter_offer else "n/a",
    )
    return result
