"""
Legacy webhook endpoint — optionally receives an async call-complete payload
from a voice platform. Superseded by the agent-invoked tool at
POST /api/v1/calls/complete (api/routes/calls.py), which is how the current
ElevenLabs agent reports call outcomes. Kept for platforms/setups that prefer
a post-call webhook instead of a tool call.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from api.auth import verify_api_key, verify_webhook_signature
from api.dependencies import get_app_settings, get_data_store, get_load_service
from api.store import DataStore
from config.settings import AppSettings
from core.domain.call import CallCompleteWebhook, CallRecord
from core.domain.enums import CallOutcome, CarrierSentiment
from services.loads.load_service import LoadService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/webhook", tags=["Webhooks"])

_BOOKED_OUTCOMES = (CallOutcome.LOAD_BOOKED, CallOutcome.PRICE_AGREED_TRANSFER)


@router.post("/call-complete")
async def webhook_call_complete(
    request: Request,
    settings: AppSettings = Depends(get_app_settings),
    store: DataStore = Depends(get_data_store),
    load_service: LoadService = Depends(get_load_service),
    _: bool = Depends(verify_api_key),
    x_webhook_signature: Optional[str] = Header(None, alias="X-Webhook-Signature"),
):
    """
    Legacy webhook endpoint to receive call completion data asynchronously.

    Reads the raw body first so the HMAC signature can be verified before
    parsing, then deserialises manually to avoid Starlette stream-caching
    assumptions.
    """
    body = await request.body()

    verify_webhook_signature(
        payload_body=body,
        signature_header=x_webhook_signature,
        secret=settings.elevenlabs.webhook_secret,
    )

    try:
        payload = CallCompleteWebhook.model_validate_json(body)
    except Exception as exc:
        logger.error(
            "WEBHOOK parse error: %s | body: %s",
            exc,
            body.decode("utf-8", errors="replace")[:500],
        )
        raise HTTPException(status_code=422, detail=f"Invalid webhook payload: {exc}")

    preview_len = settings.dashboard.transcript_preview_length

    # Look up load for canonical rate and route data
    load_id = payload.extracted_data.load_id_discussed if payload.extracted_data else None
    origin_city = origin_country = destination_city = destination_country = None
    canonical_loadboard_rate: Optional[float] = None
    if load_id:
        load = await load_service.get_load_by_id(load_id)
        if load:
            origin_city = load.origin.city
            origin_country = load.origin.country
            destination_city = load.destination.city
            destination_country = load.destination.country
            canonical_loadboard_rate = load.loadboard_rate

    outcome = payload.outcome or CallOutcome.CALL_DROPPED

    record = CallRecord(
        id=payload.run_id,
        timestamp=payload.timestamp,
        caller_number=payload.caller_number,
        carrier_vat_id=payload.extracted_data.vat_id if payload.extracted_data else None,
        carrier_name=payload.extracted_data.carrier_company_name if payload.extracted_data else None,
        load_id=load_id,
        outcome=outcome,
        sentiment=payload.sentiment or CarrierSentiment.NEUTRAL,
        duration_seconds=payload.call_duration_seconds,
        final_rate=payload.extracted_data.final_rate_agreed if payload.extracted_data else None,
        # Prefer the canonical server-side rate; fall back to what the AI extracted
        loadboard_rate=canonical_loadboard_rate or (
            payload.extracted_data.initial_rate_offered if payload.extracted_data else None
        ),
        # Guard against AI returning None for negotiation_rounds
        negotiation_rounds=(payload.extracted_data.negotiation_rounds or 0) if payload.extracted_data else 0,
        origin_city=origin_city,
        origin_country=origin_country,
        destination_city=destination_city,
        destination_country=destination_country,
        transcript_preview=payload.transcript[:preview_len] if payload.transcript else None,
        recording_url=payload.recording_url,
    )

    store.add_call(record)

    # Mark load unavailable so it can't be double-booked
    if outcome in _BOOKED_OUTCOMES and load_id:
        booked = await load_service.book_load(
            load_id,
            record.carrier_vat_id or "",
            record.final_rate or 0,
        )
        if booked:
            logger.info("Load %s marked unavailable after %s", load_id, outcome.value)

    logger.info("Webhook received: call %s outcome=%s", record.id, outcome.value)
    return {"status": "received", "call_id": record.id}
