"""
Optional analysis endpoint — attaches a richer post-call AI assessment to an
already-stored call record, for platforms/workflows that produce analysis as
a separate step after POST /api/v1/calls/complete.

run_id is passed in the request body rather than the URL path so this works
the same way regardless of whether the calling platform supports templating
variables into webhook URL paths.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException

from api.auth import verify_api_key
from api.dependencies import get_data_store
from api.store import DataStore
from core.domain.call import CallAnalysis

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/calls", tags=["Analysis"])


class AnalysisPayload(CallAnalysis):
    """CallAnalysis fields plus the run_id that identifies which call to update."""
    run_id: str


@router.post("/analysis")
async def store_call_analysis(
    payload: AnalysisPayload,
    store: DataStore = Depends(get_data_store),
    _: bool = Depends(verify_api_key),
):
    """
    Attach an AI-generated analysis to an existing call record.

    Called by an optional post-call analysis step. run_id must match the id
    of a previously stored call record (set from the agent's run/conversation
    ID when POST /api/v1/calls/complete was called).
    """
    logger.info(
        "ANALYSIS IN — run_id=%s deal_quality=%s professionalism=%s",
        payload.run_id, payload.deal_quality, payload.professionalism_score,
    )

    record = store.get_call_by_id(payload.run_id)
    if not record:
        logger.warning("ANALYSIS MISS — run_id=%s not found in store (call-complete not yet received?)", payload.run_id)
        raise HTTPException(status_code=404, detail=f"Call {payload.run_id} not found")

    analysis = CallAnalysis(
        summary=payload.summary,
        professionalism_score=payload.professionalism_score,
        deal_quality=payload.deal_quality,
        key_moments=payload.key_moments,
        red_flags=payload.red_flags,
        recommendations=payload.recommendations,
    )
    updated = record.model_copy(update={"call_analysis": analysis})
    store.update_call(updated)

    logger.info("ANALYSIS STORED — run_id=%s deal_quality=%s", payload.run_id, payload.deal_quality)
    return {"status": "ok", "call_id": payload.run_id}
