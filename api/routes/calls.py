"""Unified call completion endpoint — handles all call outcomes."""

import logging
import uuid
from datetime import datetime, UTC
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator

from api.auth import verify_api_key
from api.dependencies import get_data_store, get_load_service, get_negotiation_service
from api.telemetry import get_instruments, set_span_attributes
from api.store import DataStore
from core.domain.call import CallAnalysis, CallRecord
from core.domain.enums import CallOutcome, CarrierSentiment
from services.loads.load_service import LoadService
from services.negotiation.negotiation_service import NegotiationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/calls", tags=["Calls"])


class CallCompleteRequest(BaseModel):
    """Payload sent by the voice agent after a call ends — all fields optional except outcome."""

    outcome: CallOutcome
    run_id: Optional[str] = None          # Agent conversation/run ID — used as record ID if provided
    caller_number: Optional[str] = None
    call_duration_seconds: Optional[int] = None
    carrier_vat_id: Optional[str] = None
    carrier_name: Optional[str] = None
    load_id: Optional[str] = None
    agreed_rate: Optional[float] = None
    transcript: Optional[str] = None
    sentiment: Optional[CarrierSentiment] = None

    @field_validator("call_duration_seconds", mode="before")
    @classmethod
    def coerce_empty_string_to_none(cls, v):
        """Some agent platforms send '' instead of null when duration is unavailable."""
        if v == "":
            return None
        return v

    @field_validator("outcome", mode="before")
    @classmethod
    def normalise_outcome(cls, v):
        """Map agent-reported outcome aliases to our enum values."""
        _ALIASES = {
            "transfer_to_rep": "price_agreed_transfer",
            "transferred": "price_agreed_transfer",
            "no_deal": "no_agreement",
            "hung_up": "call_dropped",
            "caller_hung_up": "call_dropped",
            "unknown": "call_dropped",
            "": "call_dropped",
        }
        if isinstance(v, str):
            return _ALIASES.get(v, v)
        return v

    def resolved_outcome(self) -> CallOutcome:
        """If a rate was agreed but the agent reported a drop/failure, correct to price_agreed_transfer."""
        _FAILURE_OUTCOMES = {CallOutcome.CALL_DROPPED, CallOutcome.CARRIER_HUNG_UP, CallOutcome.NO_AGREEMENT}
        if self.agreed_rate and self.agreed_rate > 0 and self.outcome in _FAILURE_OUTCOMES:
            return CallOutcome.PRICE_AGREED_TRANSFER
        return self.outcome


class CallCompleteResponse(BaseModel):
    success: bool
    record_id: str


@router.post("/complete", response_model=CallCompleteResponse)
async def complete_call(
    payload: CallCompleteRequest,
    store: DataStore = Depends(get_data_store),
    load_service: LoadService = Depends(get_load_service),
    negotiation_service: NegotiationService = Depends(get_negotiation_service),
    _: bool = Depends(verify_api_key),
):
    """
    Record a completed call. Called by the voice agent (as a tool) after every call, regardless of outcome.

    Looks up load details, fetches negotiation history, and writes the full record to the dashboard.
    """
    record_id = payload.run_id or str(uuid.uuid4())
    outcome = payload.resolved_outcome()

    logger.info(
        "CALL COMPLETE — id=%s outcome=%s vat=%s load=%s agreed_rate=%s",
        record_id, outcome.value,
        payload.carrier_vat_id, payload.load_id,
        f"€{payload.agreed_rate:,.0f}" if payload.agreed_rate else "n/a",
    )

    # Load details (origin, destination, loadboard rate)
    load = await load_service.get_load_by_id(payload.load_id) if payload.load_id else None

    # Negotiation round count from session
    session = (
        negotiation_service.get_session_summary(payload.load_id, payload.carrier_vat_id)
        if payload.load_id and payload.carrier_vat_id else None
    )
    neg_rounds = len(session["rounds"]) if session else 0

    loadboard_rate = load.loadboard_rate if load else None

    # Derive sentiment — use extracted value or fall back by outcome
    sentiment = payload.sentiment or _sentiment_from_outcome(outcome)

    # Build rule-based analysis from available call data
    analysis = _build_analysis(outcome, payload.agreed_rate, loadboard_rate, neg_rounds,
                               payload.carrier_name or payload.carrier_vat_id, payload.load_id)

    record = CallRecord(
        id=record_id,
        timestamp=datetime.now(UTC),
        caller_number=payload.caller_number,
        carrier_vat_id=payload.carrier_vat_id,
        carrier_name=payload.carrier_name,
        load_id=payload.load_id,
        outcome=outcome,
        sentiment=sentiment,
        final_rate=payload.agreed_rate,
        loadboard_rate=loadboard_rate,
        negotiation_rounds=neg_rounds,
        duration_seconds=payload.call_duration_seconds,
        origin_city=load.origin.city if load else None,
        origin_country=load.origin.country if load else None,
        destination_city=load.destination.city if load else None,
        destination_country=load.destination.country if load else None,
        transcript_preview=(payload.transcript or "")[:200] or None,
        call_analysis=analysis,
    )

    store.add_call(record)
    logger.info("Record saved — id=%s", record_id)

    set_span_attributes({
        "call.id": record_id,
        "call.outcome": outcome.value,
        "call.negotiation_rounds": neg_rounds,
        "call.agreed_rate": payload.agreed_rate,
        "call.load_id": payload.load_id,
    })
    instruments = get_instruments()
    instruments.calls_completed.add(1, {"outcome": outcome.value})
    instruments.negotiation_rounds.record(neg_rounds)
    if payload.call_duration_seconds:
        instruments.call_duration.record(payload.call_duration_seconds)
    if payload.agreed_rate and outcome in (CallOutcome.LOAD_BOOKED, CallOutcome.PRICE_AGREED_TRANSFER):
        instruments.revenue_booked.add(payload.agreed_rate)

    return CallCompleteResponse(success=True, record_id=record_id)


def _build_analysis(
    outcome: CallOutcome,
    agreed_rate: Optional[float],
    loadboard_rate: Optional[float],
    neg_rounds: int,
    carrier: Optional[str],
    load_id: Optional[str],
) -> Optional[CallAnalysis]:
    """Build a rule-based CallAnalysis from call data available at completion time."""
    carrier_label = carrier or "Carrier"
    load_label = load_id or "the load"

    if outcome == CallOutcome.CARRIER_INELIGIBLE:
        return CallAnalysis(
            summary=f"{carrier_label} was verified as ineligible — call ended before negotiation.",
            professionalism_score=None,
            deal_quality="n/a",
            key_moments=["Carrier failed VAT/licence eligibility check"],
            red_flags=["Carrier not eligible to haul"],
            recommendations="Do not book. Flag VAT ID for review.",
        )

    if outcome in (CallOutcome.CALL_DROPPED, CallOutcome.CARRIER_HUNG_UP):
        return CallAnalysis(
            summary=f"Call with {carrier_label} ended unexpectedly before a deal was reached.",
            professionalism_score=5,
            deal_quality="n/a",
            key_moments=["Call dropped or carrier disconnected"],
            red_flags=[],
            recommendations="Try calling back if the lane is still open.",
        )

    if outcome == CallOutcome.NO_MATCHING_LOADS:
        return CallAnalysis(
            summary=f"No loads available matching {carrier_label}'s criteria.",
            professionalism_score=None,
            deal_quality="n/a",
            key_moments=["No matching loads found"],
            red_flags=[],
            recommendations="Add carrier to callback list when matching loads become available.",
        )

    if outcome == CallOutcome.NO_AGREEMENT:
        return CallAnalysis(
            summary=f"{carrier_label} and Alpenland could not agree on a rate for {load_label} after {neg_rounds} round(s).",
            professionalism_score=6,
            deal_quality="poor",
            key_moments=[f"Negotiation ended after {neg_rounds} round(s) without agreement"],
            red_flags=["Rate gap too wide to close"],
            recommendations="Monitor lane rates. Re-engage carrier if loadboard rate increases.",
        )

    if outcome in (CallOutcome.PRICE_AGREED_TRANSFER, CallOutcome.LOAD_BOOKED):
        if not agreed_rate or not loadboard_rate:
            deal_quality = "good"
            savings_text = "Rate agreed"
        else:
            savings_pct = (loadboard_rate - agreed_rate) / loadboard_rate * 100
            if savings_pct >= 5:
                deal_quality = "excellent"
            elif savings_pct >= 0:
                deal_quality = "good"
            elif savings_pct >= -5:
                deal_quality = "fair"
            else:
                deal_quality = "poor"
            savings_text = (
                f"Agreed €{agreed_rate:,.0f} vs loadboard €{loadboard_rate:,.0f} "
                f"({'saved' if savings_pct >= 0 else 'over'} {abs(savings_pct):.1f}%)"
            )

        return CallAnalysis(
            summary=(
                f"{carrier_label} agreed to haul {load_label} at €{agreed_rate:,.0f} "
                f"after {neg_rounds} negotiation round(s). Call transferred to sales rep."
            ) if agreed_rate else f"{carrier_label} agreed to haul {load_label}. Call transferred to sales rep.",
            professionalism_score=8,
            deal_quality=deal_quality,
            key_moments=[
                savings_text,
                f"Completed in {neg_rounds} negotiation round(s)",
                "Transferred to sales rep",
            ],
            red_flags=[],
            recommendations="Proceed with booking — confirm pickup details with carrier.",
        )

    return None


def _sentiment_from_outcome(outcome: CallOutcome) -> CarrierSentiment:
    """Fallback sentiment when not extracted from transcript."""
    if outcome in (CallOutcome.PRICE_AGREED_TRANSFER, CallOutcome.LOAD_BOOKED):
        return CarrierSentiment.POSITIVE
    if outcome in (CallOutcome.CARRIER_INELIGIBLE, CallOutcome.NO_MATCHING_LOADS):
        return CarrierSentiment.NEUTRAL
    if outcome in (CallOutcome.CALL_DROPPED, CallOutcome.CARRIER_HUNG_UP):
        return CarrierSentiment.NEUTRAL
    return CarrierSentiment.NEUTRAL
