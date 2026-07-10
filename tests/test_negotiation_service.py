"""
Tests for NegotiationService.

Alpenland is the BUYER. Carriers are SELLERS.
- Carrier offer <= loadboard → accept (good deal for Alpenland)
- Carrier offer > loadboard but <= max (110%) → counter DOWN toward loadboard
- Carrier offer > max → reject

Loadboard = €2,000, max_acceptable = €2,200 (110%), max_rounds = 3
"""

import pytest

from config.settings import NegotiationSettings
from core.domain.negotiation import EvaluateOfferRequest
from core.domain.enums import NegotiationStatus
from services.negotiation.negotiation_service import NegotiationService

LOADBOARD = 2000.0
MAX_ACCEPTABLE = LOADBOARD * 1.10  # €2,200


def make_request(
    offer: float,
    round_: int = 1,
    load_id: str = "LD-001",
    vat_id: str = "DE123456789",
) -> EvaluateOfferRequest:
    return EvaluateOfferRequest(
        load_id=load_id,
        carrier_vat_id=vat_id,
        carrier_offer=offer,
        current_round=round_,
        loadboard_rate=LOADBOARD,
    )


@pytest.fixture
def service():
    """Fresh NegotiationService per test so sessions don't bleed."""
    return NegotiationService(NegotiationSettings())


# ---------------------------------------------------------------------------
# Immediate accept — carrier at or below loadboard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_accept_at_loadboard_rate(service):
    resp = await service.evaluate_offer(make_request(offer=LOADBOARD))
    assert resp.accept is True
    assert resp.counter_offer is None
    assert resp.status == NegotiationStatus.ACCEPTED


@pytest.mark.asyncio
async def test_accept_below_loadboard_rate(service):
    """Carrier offers less than loadboard — great deal for Alpenland, accept."""
    resp = await service.evaluate_offer(make_request(offer=1800.0))
    assert resp.accept is True
    assert resp.status == NegotiationStatus.ACCEPTED


@pytest.mark.asyncio
async def test_accept_well_below_loadboard(service):
    resp = await service.evaluate_offer(make_request(offer=1500.0))
    assert resp.accept is True
    assert resp.status == NegotiationStatus.ACCEPTED


# ---------------------------------------------------------------------------
# Counter DOWN — carrier above loadboard but within max acceptable
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_counter_round1_above_loadboard(service):
    """Carrier asks €2,100 (above €2,000 loadboard) → counter between loadboard and carrier offer."""
    resp = await service.evaluate_offer(make_request(offer=2100.0, round_=1))
    assert resp.accept is False
    assert resp.counter_offer is not None
    assert LOADBOARD <= resp.counter_offer < 2100.0  # counter is above loadboard but below carrier ask
    assert resp.status == NegotiationStatus.COUNTER_OFFERED


@pytest.mark.asyncio
async def test_counter_round1_moves_toward_carrier(service):
    """Round 1 counter should be 1/3 of the way from loadboard toward carrier."""
    resp = await service.evaluate_offer(make_request(offer=2100.0, round_=1))
    # €2000 + (€2100 - €2000) / 3 = €2033.33 → floored to €25 = €2025
    assert resp.counter_offer == 2025.0


@pytest.mark.asyncio
async def test_counter_round2_moves_toward_carrier(service):
    """Round 2 counter is midpoint — slight concession toward carrier."""
    resp = await service.evaluate_offer(make_request(offer=2100.0, round_=2))
    assert resp.accept is False
    assert resp.counter_offer is not None
    assert LOADBOARD <= resp.counter_offer <= 2100.0


@pytest.mark.asyncio
async def test_counter_does_not_exceed_max_acceptable(service):
    resp = await service.evaluate_offer(make_request(offer=2150.0, round_=2))
    assert resp.counter_offer <= MAX_ACCEPTABLE


# ---------------------------------------------------------------------------
# Max rounds reached
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_max_rounds_above_loadboard_final_offer(service):
    """At max rounds, make final offer at loadboard rate."""
    resp = await service.evaluate_offer(make_request(offer=2100.0, round_=3))
    assert resp.accept is False
    assert resp.counter_offer == pytest.approx(LOADBOARD, abs=50.0)
    assert resp.final_round is True
    assert resp.status == NegotiationStatus.MAX_ROUNDS_REACHED


@pytest.mark.asyncio
async def test_max_rounds_within_range_accepts(service):
    """If carrier is already at/below loadboard on final round, accept."""
    resp = await service.evaluate_offer(make_request(offer=1950.0, round_=3))
    assert resp.accept is True
    assert resp.final_round is True
    assert resp.status == NegotiationStatus.ACCEPTED


# ---------------------------------------------------------------------------
# Reject — carrier way above max acceptable
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_reject_above_max_acceptable(service):
    """Carrier asks above 110% of loadboard → walk away."""
    resp = await service.evaluate_offer(make_request(offer=2500.0, round_=1))
    assert resp.accept is False
    assert resp.counter_offer is None
    assert resp.status == NegotiationStatus.REJECTED


# ---------------------------------------------------------------------------
# Session tracking
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_session_is_tracked(service):
    await service.evaluate_offer(
        make_request(offer=2100.0, round_=1, load_id="LD-TEST", vat_id="DE999999999")
    )
    session = service.get_session_summary("LD-TEST", "DE999999999")
    assert session is not None
    assert len(session["rounds"]) == 1
    assert session["rounds"][0]["carrier_offer"] == 2100.0


@pytest.mark.asyncio
async def test_separate_sessions_per_load_carrier(service):
    await service.evaluate_offer(
        make_request(offer=2100.0, round_=1, load_id="LD-A", vat_id="DE000000019")
    )
    await service.evaluate_offer(
        make_request(offer=2150.0, round_=1, load_id="LD-B", vat_id="DE000000019")
    )

    session_a = service.get_session_summary("LD-A", "DE000000019")
    session_b = service.get_session_summary("LD-B", "DE000000019")

    assert session_a["rounds"][0]["carrier_offer"] == 2100.0
    assert session_b["rounds"][0]["carrier_offer"] == 2150.0
