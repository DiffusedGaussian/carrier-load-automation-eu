"""Dashboard endpoints."""

from datetime import datetime, timedelta, UTC
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import verify_api_key
from api.dependencies import get_app_settings, get_data_store
from api.store import DataStore
from config.settings import AppSettings
from core.domain.call import CallAnalysis, CallRecord, CallMetrics
from core.domain.dashboard import DashboardData
from core.domain.enums import CallOutcome, CarrierSentiment

router = APIRouter(prefix="/api/v1", tags=["Dashboard"])


@router.get("/dashboard", response_model=DashboardData)
async def get_dashboard_data(
    settings: AppSettings = Depends(get_app_settings),
    store: DataStore = Depends(get_data_store),
    _: bool = Depends(verify_api_key),
):
    """Get aggregated dashboard data including metrics and recent calls."""
    return DashboardData(
        metrics=store.get_metrics(),
        recent_calls=store.get_all_calls()[:settings.dashboard.recent_calls_limit],
        outcome_distribution=store.get_outcome_distribution(),
        sentiment_distribution=store.get_sentiment_distribution(),
        daily_call_volume=store.get_daily_volume(settings.dashboard.daily_volume_days),
    )


@router.get("/dashboard/calls", response_model=List[CallRecord])
async def get_call_history(
    store: DataStore = Depends(get_data_store),
    _: bool = Depends(verify_api_key),
    limit: int = Query(default=100, ge=1, le=1000),
    outcome: Optional[CallOutcome] = None,
):
    """Get call history with optional filtering."""
    calls = store.get_all_calls()
    if outcome:
        calls = [c for c in calls if c.outcome == outcome]
    return calls[:limit]


@router.get("/dashboard/metrics", response_model=CallMetrics)
async def get_metrics(
    store: DataStore = Depends(get_data_store),
    _: bool = Depends(verify_api_key),
):
    """Get current metrics."""
    return store.get_metrics()


@router.post("/demo/clear")
async def clear_demo_calls(
    store: DataStore = Depends(get_data_store),
    settings: AppSettings = Depends(get_app_settings),
    _: bool = Depends(verify_api_key),
):
    """Delete all call records from the store. Blocked in production."""
    if settings.is_production:
        raise HTTPException(status_code=403, detail="Disabled in production.")
    deleted = store.clear_all()
    return {"status": "success", "deleted": deleted}


# ── Seed data ──────────────────────────────────────────────────────────────

def seed_realistic_calls(store: DataStore) -> int:
    """
    Seed the store with 3 placeholder call records so the dashboard
    isn't empty on first boot. Uses load IDs that are NOT LD-001 or LD-002
    so real calls on those lanes never collide with seed records.
    """
    records = [
        CallRecord(
            id="seed-example-001",
            timestamp=datetime.now(UTC) - timedelta(hours=3),
            carrier_vat_id="DE000000019",
            carrier_name="Example Spedition A",
            load_id="LD-003",
            origin_city="Wien", origin_country="AT",
            destination_city="Frankfurt am Main", destination_country="DE",
            outcome=CallOutcome.PRICE_AGREED_TRANSFER,
            sentiment=CarrierSentiment.POSITIVE,
            final_rate=940.0,
            loadboard_rate=980.0,
            negotiation_rounds=2,
            duration_seconds=210,
            call_analysis=CallAnalysis(
                summary="Example Spedition A agreed to haul LD-003 at €940 after 2 negotiation rounds. Call transferred to sales rep.",
                professionalism_score=8,
                deal_quality="good",
                key_moments=["Agreed €940 vs loadboard €980 (saved 4.1%)", "Completed in 2 negotiation round(s)", "Transferred to sales rep"],
                red_flags=[],
                recommendations="Proceed with booking — confirm pickup details with carrier.",
            ),
        ),
        CallRecord(
            id="seed-example-002",
            timestamp=datetime.now(UTC) - timedelta(hours=2),
            carrier_vat_id="PL0000000029",
            carrier_name="Example Spedition B",
            load_id="LD-005",
            origin_city="Milano", origin_country="IT",
            destination_city="Hamburg", destination_country="DE",
            outcome=CallOutcome.NO_AGREEMENT,
            sentiment=CarrierSentiment.NEUTRAL,
            final_rate=None,
            loadboard_rate=1650.0,
            negotiation_rounds=3,
            duration_seconds=185,
            call_analysis=CallAnalysis(
                summary="Example Spedition B and Alpenland could not agree on a rate for LD-005 after 3 rounds.",
                professionalism_score=6,
                deal_quality="poor",
                key_moments=["Negotiation ended after 3 round(s) without agreement"],
                red_flags=["Rate gap too wide to close"],
                recommendations="Monitor lane rates. Re-engage carrier if loadboard rate increases.",
            ),
        ),
        CallRecord(
            id="seed-example-003",
            timestamp=datetime.now(UTC) - timedelta(hours=1),
            carrier_vat_id="ATU00000031",
            carrier_name="Example Spedition C",
            load_id="LD-010",
            origin_city="Bremerhaven", origin_country="DE",
            destination_city="Praha", destination_country="CZ",
            outcome=CallOutcome.CARRIER_INELIGIBLE,
            sentiment=CarrierSentiment.NEUTRAL,
            final_rate=None,
            loadboard_rate=980.0,
            negotiation_rounds=0,
            duration_seconds=45,
            call_analysis=CallAnalysis(
                summary="Example Spedition C was verified as ineligible — call ended before negotiation.",
                professionalism_score=None,
                deal_quality="n/a",
                key_moments=["Carrier failed VAT/licence eligibility check"],
                red_flags=["Carrier not eligible to haul"],
                recommendations="Do not book. Flag VAT ID for review.",
            ),
        ),
    ]

    for record in records:
        store.add_call(record)

    return len(records)
