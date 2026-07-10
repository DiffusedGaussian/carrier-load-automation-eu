"""
End-to-end integration tests simulating complete voice-agent call scenarios.

Each scenario exercises every FastAPI endpoint in the exact sequence the voice agent
would call them during a live call:

  1. Carrier verification      GET  /api/v1/carriers/verify/{vat_id}
  2. Load search               POST /api/v1/loads/search
  3. Negotiation rounds        POST /api/v1/negotiation/evaluate  (0–3×)
  4. Call-complete webhook     POST /api/v1/webhook/call-complete
  5. Post-call analysis        POST /api/v1/calls/analysis
  6. Dashboard read            GET  /api/v1/dashboard/calls

AI / voice-agent LLM responses are faked here — what we're validating is that
our FastAPI endpoints accept the right shapes, persist data correctly, and
surface it through the dashboard API.

Run against a live deployment with:
  pytest tests/test_e2e_scenarios.py --live-url https://... --live-api-key ...
"""

import uuid
from datetime import datetime, UTC
from typing import Callable

import pytest
from fastapi.testclient import TestClient

# ── helpers ────────────────────────────────────────────────────────────────

def _headers(api_key: str) -> dict:
    return {"X-API-Key": api_key}


def _run_id() -> str:
    return f"e2e-{uuid.uuid4()}"


# ══════════════════════════════════════════════════════════════════════════════
# Scenario 1 — Happy Path: carrier agrees after one counter-offer
# Outcome: LOAD_BOOKED | Sentiment: POSITIVE
# ══════════════════════════════════════════════════════════════════════════════

def scenario_happy_path(client: TestClient, h: dict) -> str:
    """
    Schnelltrans GmbH calls in with a curtainsider available in Hamburg.
    Finds LD-001 (Hamburg → München, €1,050). Counters above loadboard.
    Lena counters down. Carrier accepts. Load booked.
    Returns the run_id stored in the database.
    """
    run_id = _run_id()
    vat_id = "DE234567897"  # last digit 7 → eligible in mock verification

    # ── Step 1: Carrier verification ────────────────────────────────────────
    r = client.get(f"/api/v1/carriers/verify/{vat_id}", headers=h)
    assert r.status_code == 200, f"Carrier verify failed: {r.text}"
    verify = r.json()
    assert verify["success"] is True
    assert verify["carrier"]["is_eligible"] is True

    # ── Step 2: Load search ─────────────────────────────────────────────────
    r = client.post("/api/v1/loads/search", json={
        "origin_country": "DE",
        "origin_city": "Hamburg",
        "equipment_type": "curtainsider",
        "max_results": 3,
    }, headers=h)
    assert r.status_code == 200
    search = r.json()
    assert search["success"] is True
    assert len(search["loads"]) > 0
    load = search["loads"][0]
    load_id = load["load_id"]
    board_rate = load["loadboard_rate"]

    # ── Step 3: Carrier asks above loadboard, system counters down ──────────
    carrier_ask = board_rate * 1.06   # carrier wants 6% above loadboard
    r = client.post("/api/v1/negotiation/evaluate", json={
        "load_id": load_id,
        "carrier_vat_id": vat_id,
        "carrier_offer": carrier_ask,
        "current_round": 1,
        "loadboard_rate": board_rate,
    }, headers=h)
    assert r.status_code == 200
    neg1 = r.json()
    assert neg1["accept"] is False            # system counters down
    counter = neg1["counter_offer"]
    assert counter is not None
    assert counter < carrier_ask              # counter is below carrier's ask

    # Carrier comes down to loadboard → instant accept
    r = client.post("/api/v1/negotiation/evaluate", json={
        "load_id": load_id,
        "carrier_vat_id": vat_id,
        "carrier_offer": board_rate,          # carrier meets loadboard rate
        "current_round": 2,
        "loadboard_rate": board_rate,
    }, headers=h)
    assert r.status_code == 200
    neg2 = r.json()
    assert neg2["accept"] is True
    final_rate = board_rate

    # ── Step 4: Call-complete webhook ───────────────────────────────────────
    r = client.post("/api/v1/webhook/call-complete", json={
        "run_id": run_id,
        "workflow_id": "wf-e2e-001",
        "caller_number": "+4940111222333",
        "call_duration_seconds": 187,
        "transcript": (
            "Lena: Hallo, hier ist Lena von Alpenland Logistik. What's your VAT ID?\n"
            "Carrier: It's DE234567897, Schnelltrans.\n"
            "Lena: Perfect, you're all set. What are you hauling and where are you headed?\n"
            "Carrier: Curtainsider, want to go from Hamburg down to München.\n"
            f"Lena: I've got a load going Hamburg to München, {load.get('distance_km', 775)} kilometers, "
            f"picking up tomorrow morning. Paying €{board_rate:,.0f}.\n"
            f"Carrier: Can you do €{carrier_ask:,.0f}?\n"
            f"Lena: I can come up to €{counter:,.0f} — that's my best on this lane.\n"
            "Carrier: Alright, deal. Let's do it.\n"
            "Lena: Great! Transferring you now to finalize."
        ),
        "recording_url": None,
        "extracted_data": {
            "vat_id": vat_id,
            "carrier_company_name": "Schnelltrans GmbH",
            "contact_name": "Markus Weber",
            "equipment_type": "curtainsider",
            "origin_preference": "Hamburg, DE",
            "destination_preference": "München, DE",
            "load_id_discussed": load_id,
            "initial_rate_offered": board_rate,
            "final_rate_agreed": final_rate,
            "carrier_counter_offers": [round(carrier_ask, 2)],
            "agreed_to_load": True,
            "reason_for_decline": None,
            "pickup_confirmed": "Tomorrow 08:00",
            "negotiation_rounds": 2,
        },
        "outcome": "load_booked",
        "sentiment": "positive",
        "timestamp": datetime.now(UTC).isoformat(),
    }, headers=h)
    assert r.status_code == 200
    assert r.json()["call_id"] == run_id

    # ── Step 5: Post-call analysis (faking the agent's extracted call data) ────
    r = client.post("/api/v1/calls/analysis", json={
        "run_id": run_id,
        "summary": (
            "Schnelltrans GmbH agreed to haul the Hamburg-München curtainsider load after one counter-offer. "
            f"Final rate of €{final_rate:,.0f} matches the €{board_rate:,.0f} loadboard rate. "
            "Carrier was professional and the call resolved efficiently."
        ),
        "professionalism_score": 8,
        "deal_quality": "good",
        "key_moments": [
            "Carrier confirmed truck availability without prompting",
            f"Rate walked from €{carrier_ask:,.0f} down to €{final_rate:,.0f} in a single counter",
            "Accepted transfer to sales rep without objection",
        ],
        "red_flags": [],
        "recommendations": (
            "Add Schnelltrans to the preferred carrier list for the Hamburg→München lane. "
            "Follow up 2 hours before pickup to confirm driver is en route."
        ),
    }, headers=h)
    assert r.status_code == 200

    # ── Step 6: Dashboard confirms call is stored with analysis ─────────────
    r = client.get("/api/v1/dashboard/calls", headers=h)
    assert r.status_code == 200
    calls = r.json()
    match = next((c for c in calls if c["id"] == run_id), None)
    assert match is not None, f"Call {run_id} not found in dashboard"
    assert match["outcome"] == "load_booked"
    assert match["carrier_vat_id"] == vat_id
    assert match["call_analysis"] is not None
    assert match["call_analysis"]["professionalism_score"] == 8
    assert match["call_analysis"]["deal_quality"] == "good"

    return run_id


# ══════════════════════════════════════════════════════════════════════════════
# Scenario 2 — Hard Negotiator: 3 rounds, no deal reached
# Outcome: MAX_NEGOTIATIONS_REACHED | Sentiment: FRUSTRATED
# ══════════════════════════════════════════════════════════════════════════════

def scenario_no_agreement(client: TestClient, h: dict) -> str:
    """
    Trans-Poznań Sp. z o.o. calls with a flatbed heading Wien → Frankfurt.
    Finds LD-003 (€980). Demands far above the ceiling three times.
    Max rounds hit — call ends without a deal.
    """
    run_id = _run_id()
    vat_id = "PL3456789028"  # last digit 8 → eligible

    # ── Step 1: Verification ────────────────────────────────────────────────
    r = client.get(f"/api/v1/carriers/verify/{vat_id}", headers=h)
    assert r.status_code == 200
    assert r.json()["carrier"]["is_eligible"] is True

    # ── Step 2: Load search ─────────────────────────────────────────────────
    r = client.post("/api/v1/loads/search", json={
        "origin_country": "AT",
        "destination_country": "DE",
        "equipment_type": "flatbed",
        "max_results": 3,
    }, headers=h)
    assert r.status_code == 200
    search = r.json()
    # Flatbed AT→DE may not always return results depending on sample data;
    # fall back to any available load.
    if not search["loads"]:
        r = client.post("/api/v1/loads/search", json={"max_results": 3}, headers=h)
        search = r.json()
    load = search["loads"][0]
    load_id = load["load_id"]
    board_rate = load["loadboard_rate"]

    # ── Step 3: Three rounds of aggressive demands ──────────────────────────
    # Carrier keeps demanding well above the 110% ceiling each round
    offers = [board_rate * 1.35, board_rate * 1.30, board_rate * 1.28]

    for i, offer in enumerate(offers, start=1):
        r = client.post("/api/v1/negotiation/evaluate", json={
            "load_id": load_id,
            "carrier_vat_id": vat_id,
            "carrier_offer": round(offer, 2),
            "current_round": i,
            "loadboard_rate": board_rate,
        }, headers=h)
        assert r.status_code == 200
        neg = r.json()
        if neg["accept"]:
            break   # unexpected accept — still a valid outcome

    # ── Step 4: Webhook ─────────────────────────────────────────────────────
    r = client.post("/api/v1/webhook/call-complete", json={
        "run_id": run_id,
        "workflow_id": "wf-e2e-002",
        "caller_number": "+48611234567",
        "call_duration_seconds": 312,
        "transcript": (
            "Lena: Hallo, Lena von Alpenland Logistik. What's your VAT ID?\n"
            "Carrier: PL3456789028, Trans-Poznań.\n"
            "Lena: You're verified. What are you looking for?\n"
            "Carrier: Flatbed, Wien to Frankfurt area.\n"
            f"Lena: I've got a load, {load.get('distance_km', 720)} kilometers, rate is €{board_rate:,.0f}.\n"
            f"Carrier: I need at least €{offers[0]:,.0f} on that run, diesel is brutal right now.\n"
            f"Lena: Best I can do is €{board_rate * 1.05:,.0f} on this one.\n"
            f"Carrier: Still need €{offers[1]:,.0f}.\n"
            f"Lena: Final offer — €{board_rate * 1.10:,.0f}.\n"
            f"Carrier: No, I need €{offers[2]:,.0f} or I pass.\n"
            "Lena: I'm sorry, I can't make those numbers work. Thanks for calling."
        ),
        "extracted_data": {
            "vat_id": vat_id,
            "carrier_company_name": "Trans-Poznań Sp. z o.o.",
            "contact_name": "Piotr Kowalski",
            "equipment_type": "flatbed",
            "load_id_discussed": load_id,
            "initial_rate_offered": board_rate,
            "final_rate_agreed": None,
            "carrier_counter_offers": [round(o, 2) for o in offers],
            "agreed_to_load": False,
            "reason_for_decline": "Rate expectations too far apart",
            "negotiation_rounds": 3,
        },
        "outcome": "max_negotiations_reached",
        "sentiment": "frustrated",
        "timestamp": datetime.now(UTC).isoformat(),
    }, headers=h)
    assert r.status_code == 200

    # ── Step 5: Analysis ────────────────────────────────────────────────────
    r = client.post("/api/v1/calls/analysis", json={
        "run_id": run_id,
        "summary": (
            f"Trans-Poznań called seeking a flatbed load on the AT→DE corridor. "
            f"Three counter-offers were exchanged but the carrier's floor (€{offers[-1]:,.0f}) "
            f"was well above our maximum acceptable rate. Call ended without agreement."
        ),
        "professionalism_score": 5,
        "deal_quality": "poor",
        "key_moments": [
            "Carrier cited high diesel costs as justification for above-ceiling rate",
            "Three consecutive demands all rejected — negotiation ceiling hit",
            "Carrier showed frustration but remained civil",
        ],
        "red_flags": [
            "Rate expectations ~30% above loadboard — unusually large gap for this lane",
            "Carrier may be testing the AI negotiation ceiling",
        ],
        "recommendations": (
            "Do not call back for 48 hours. If load is still open, retry with a slightly "
            "higher ceiling or move to the next carrier in the queue."
        ),
    }, headers=h)
    assert r.status_code == 200

    # ── Step 6: Dashboard check ─────────────────────────────────────────────
    r = client.get("/api/v1/dashboard/calls", headers=h)
    assert r.status_code == 200
    match = next((c for c in r.json() if c["id"] == run_id), None)
    assert match is not None
    assert match["outcome"] == "max_negotiations_reached"
    assert match["call_analysis"]["deal_quality"] == "poor"

    return run_id


# ══════════════════════════════════════════════════════════════════════════════
# Scenario 3 — Ineligible Carrier: verification blocks call immediately
# Outcome: CARRIER_INELIGIBLE | Sentiment: NEUTRAL
# ══════════════════════════════════════════════════════════════════════════════

def scenario_ineligible_carrier(client: TestClient, h: dict) -> str:
    """
    Phantom Cargo calls with a VAT number ending in 0 — mock verification
    returns VAT not registered.  Call ends before any load discussion.
    """
    run_id = _run_id()
    vat_id = "DE999999990"  # last digit 0 → VAT not registered in mock

    # ── Step 1: Verification — should return ineligible ─────────────────────
    r = client.get(f"/api/v1/carriers/verify/{vat_id}", headers=h)
    assert r.status_code == 200
    verify = r.json()
    assert verify["success"] is True
    assert verify["carrier"]["is_eligible"] is False
    assert verify["carrier"]["vat_valid"] is False
    # No load search, no negotiation — call ends here per protocol

    # ── Step 4: Webhook (short call, no load data) ──────────────────────────
    r = client.post("/api/v1/webhook/call-complete", json={
        "run_id": run_id,
        "workflow_id": "wf-e2e-003",
        "caller_number": "+493011122233",
        "call_duration_seconds": 43,
        "transcript": (
            "Lena: Hallo, hier ist Lena von Alpenland Logistik. What's your VAT ID?\n"
            "Carrier: It's DE999999990, Phantom Cargo.\n"
            "Lena: I'm seeing some issues with your registration — that VAT ID doesn't "
            "come up as registered. I can't book you on loads until that's cleared up.\n"
            "Carrier: Oh, okay. I'll look into it.\n"
            "Lena: Sure, give us a call back once it's resolved. Have a good one."
        ),
        "extracted_data": {
            "vat_id": vat_id,
            "carrier_company_name": "Phantom Cargo",
            "contact_name": None,
            "equipment_type": None,
            "load_id_discussed": None,
            "initial_rate_offered": None,
            "final_rate_agreed": None,
            "carrier_counter_offers": [],
            "agreed_to_load": False,
            "reason_for_decline": "VAT ID not registered in VIES",
            "negotiation_rounds": 0,
        },
        "outcome": "carrier_ineligible",
        "sentiment": "neutral",
        "timestamp": datetime.now(UTC).isoformat(),
    }, headers=h)
    assert r.status_code == 200

    # ── Step 5: Analysis ────────────────────────────────────────────────────
    r = client.post("/api/v1/calls/analysis", json={
        "run_id": run_id,
        "summary": (
            "Phantom Cargo called to request a load but failed the VAT registration check. "
            "The VAT ID is not registered in VIES. Call was terminated per compliance protocol "
            "before any rate discussion took place."
        ),
        "professionalism_score": 6,
        "deal_quality": "n/a",
        "key_moments": [
            "VIES check returned: VAT ID not registered",
            "Call terminated before load details were shared — correct protocol",
        ],
        "red_flags": [
            "VAT ID not registered — do not book",
        ],
        "recommendations": (
            "Flag DE999999990 for compliance review. Do not re-add to the call queue until "
            "the VAT registration is confirmed."
        ),
    }, headers=h)
    assert r.status_code == 200

    # ── Step 6: Dashboard check ─────────────────────────────────────────────
    r = client.get("/api/v1/dashboard/calls", headers=h)
    assert r.status_code == 200
    match = next((c for c in r.json() if c["id"] == run_id), None)
    assert match is not None
    assert match["outcome"] == "carrier_ineligible"
    assert match["call_analysis"] is not None
    assert match["call_analysis"]["deal_quality"] == "n/a"

    return run_id


# ══════════════════════════════════════════════════════════════════════════════
# Test runner
# ══════════════════════════════════════════════════════════════════════════════

_ALL_SCENARIOS: list[Callable] = [
    scenario_happy_path,
    scenario_no_agreement,
    scenario_ineligible_carrier,
]


def pytest_addoption(parser):
    parser.addoption(
        "--live-url",
        default=None,
        help="Run against a live deployment instead of TestClient. "
             "Example: --live-url https://carrier-load-automation.example.com",
    )
    parser.addoption(
        "--live-api-key",
        default=None,
        help="API key for the live deployment (required with --live-url).",
    )


class _LiveClient:
    """Thin httpx wrapper that mimics the TestClient interface used in scenarios."""

    def __init__(self, base_url: str):
        import httpx
        self._http = httpx.Client(base_url=base_url, timeout=30)

    def get(self, path: str, **kwargs):
        return self._http.get(path, **kwargs)

    def post(self, path: str, **kwargs):
        return self._http.post(path, **kwargs)


@pytest.fixture(scope="module")
def e2e_client(request):
    """TestClient (default) or live HTTP client if --live-url is passed."""
    live_url = request.config.getoption("--live-url", default=None)
    if live_url:
        return _LiveClient(live_url.rstrip("/"))
    from api.main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def e2e_headers(request):
    live_key = request.config.getoption("--live-api-key", default=None)
    if live_key:
        return _headers(live_key)
    from tests.conftest import TEST_API_KEY
    return _headers(TEST_API_KEY)


@pytest.fixture(autouse=True, scope="module")
def clear_store_before_e2e(e2e_client, e2e_headers):
    """Wipe existing records and reset load inventory so only E2E calls appear."""
    from api.dependencies import get_load_service, get_negotiation_service
    e2e_client.post("/api/v1/demo/clear", headers=e2e_headers)
    # Reset load service so loads marked unavailable by prior tests are restored
    get_load_service.cache_clear()
    get_negotiation_service.cache_clear()
    yield


def test_e2e_all_scenarios(e2e_client, e2e_headers, request):
    """
    Runs all three E2E scenarios in sequence.
    Pass --live-url + --live-api-key to run against a live deployment.
    """
    scenarios = _ALL_SCENARIOS

    for scenario_fn in scenarios:
        run_id = scenario_fn(e2e_client, e2e_headers)
        assert run_id.startswith("e2e-"), f"Unexpected run_id format: {run_id}"

    # Final check: dashboard metrics reflect the calls we just made
    r = e2e_client.get("/api/v1/dashboard/metrics", headers=e2e_headers)
    assert r.status_code == 200
    metrics = r.json()
    assert metrics["total_calls"] >= len(scenarios)
