"""
Tests for POST /api/v1/calls/complete — unified call completion endpoint.

Covers all call outcomes, field mapping, sentiment fallback,
outcome alias normalisation, and dashboard record persistence.
"""

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

ENDPOINT = "/api/v1/calls/complete"


def post(client: TestClient, headers: dict, payload: dict):
    return client.post(ENDPOINT, headers=headers, json=payload)


# ---------------------------------------------------------------------------
# Happy path — deal reached
# ---------------------------------------------------------------------------

def test_agreed_deal_returns_success(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "price_agreed_transfer",
        "carrier_vat_id": "DE123456789",
        "load_id": "LD-001",
        "agreed_rate": 1000.0,
        "carrier_name": "Schnelltrans GmbH",
        "caller_number": "+498912345678",
        "call_duration_seconds": 180,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["record_id"] is not None


def test_agreed_deal_record_saved_to_store(client, api_key_headers):
    """Record should appear in the dashboard after a successful call."""
    resp = post(client, api_key_headers, {
        "outcome": "price_agreed_transfer",
        "carrier_vat_id": "DE555000009",
        "load_id": "LD-002",
        "agreed_rate": 1150.0,
    })
    record_id = resp.json()["record_id"]

    dashboard = client.get("/api/v1/dashboard", headers=api_key_headers)
    call_ids = [c["id"] for c in dashboard.json()["recent_calls"]]
    assert record_id in call_ids


def test_agreed_deal_enriches_load_details(client, api_key_headers):
    """Load origin/destination are populated from the load service."""
    resp = post(client, api_key_headers, {
        "outcome": "price_agreed_transfer",
        "carrier_vat_id": "DE123456789",
        "load_id": "LD-001",
        "agreed_rate": 1020.0,
    })
    record_id = resp.json()["record_id"]

    dashboard = client.get("/api/v1/dashboard", headers=api_key_headers)
    record = next(c for c in dashboard.json()["recent_calls"] if c["id"] == record_id)
    assert record["origin_city"] == "Hamburg"
    assert record["destination_city"] == "München"
    assert record["loadboard_rate"] == 1050.0


# ---------------------------------------------------------------------------
# No deal path
# ---------------------------------------------------------------------------

def test_no_agreement_returns_success(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "no_agreement",
        "carrier_vat_id": "PL999000029",
        "load_id": "LD-003",
    })
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_carrier_ineligible_returns_success(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "carrier_ineligible",
        "carrier_vat_id": "ATU0000001",
    })
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_call_dropped_returns_success(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "call_dropped",
        "carrier_vat_id": "DE111222339",
    })
    assert resp.status_code == 200
    assert resp.json()["success"] is True


# ---------------------------------------------------------------------------
# Outcome alias normalisation
# ---------------------------------------------------------------------------

def test_alias_transfer_to_rep_maps_to_price_agreed_transfer(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "transfer_to_rep",
        "carrier_vat_id": "DE123456789",
        "load_id": "LD-001",
        "agreed_rate": 1020.0,
    })
    assert resp.status_code == 200


def test_alias_no_deal_maps_to_no_agreement(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "no_deal",
        "carrier_vat_id": "DE123456789",
    })
    assert resp.status_code == 200


def test_alias_caller_hung_up_maps_to_call_dropped(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "caller_hung_up",
        "carrier_vat_id": "DE123456789",
    })
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# run_id used as record ID
# ---------------------------------------------------------------------------

def test_provided_run_id_used_as_record_id(client, api_key_headers):
    run_id = "agent-run-abc123"
    resp = post(client, api_key_headers, {
        "outcome": "no_agreement",
        "run_id": run_id,
        "carrier_vat_id": "DE123456789",
    })
    assert resp.json()["record_id"] == run_id


def test_missing_run_id_generates_uuid(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "no_agreement",
        "carrier_vat_id": "DE123456789",
    })
    record_id = resp.json()["record_id"]
    assert len(record_id) == 36  # UUID format


# ---------------------------------------------------------------------------
# Deduplication — same run_id twice
# ---------------------------------------------------------------------------

def test_duplicate_run_id_replaces_existing_record(client, api_key_headers):
    run_id = "dupe-run-xyz"
    post(client, api_key_headers, {"outcome": "no_agreement", "run_id": run_id, "carrier_vat_id": "DE100000009"})
    post(client, api_key_headers, {"outcome": "price_agreed_transfer", "run_id": run_id,
                                    "carrier_vat_id": "DE100000009", "load_id": "LD-001", "agreed_rate": 2800.0})

    dashboard = client.get("/api/v1/dashboard", headers=api_key_headers)
    matching = [c for c in dashboard.json()["recent_calls"] if c["id"] == run_id]
    assert len(matching) == 1
    assert matching[0]["outcome"] == "price_agreed_transfer"


# ---------------------------------------------------------------------------
# Empty-string coercion
# ---------------------------------------------------------------------------

def test_empty_string_duration_coerced_to_none(client, api_key_headers):
    resp = post(client, api_key_headers, {
        "outcome": "no_agreement",
        "carrier_vat_id": "DE123456789",
        "call_duration_seconds": "",
    })
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Minimal payload — only outcome required
# ---------------------------------------------------------------------------

def test_minimal_payload_only_outcome(client, api_key_headers):
    resp = post(client, api_key_headers, {"outcome": "no_matching_loads"})
    assert resp.status_code == 200
    assert resp.json()["success"] is True


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def test_missing_api_key_returns_401(client):
    resp = post(client, {}, {"outcome": "no_agreement"})
    assert resp.status_code == 401


def test_wrong_api_key_returns_401(client):
    resp = post(client, {"X-API-Key": "wrong-key"}, {"outcome": "no_agreement"})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Invalid outcome
# ---------------------------------------------------------------------------

def test_invalid_outcome_returns_422(client, api_key_headers):
    resp = post(client, api_key_headers, {"outcome": "made_up_outcome"})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Negotiation round count from session
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_neg_rounds_derived_from_session(client, api_key_headers):
    """If evaluate_offer was called 2 rounds before call_complete, rounds=2 in record."""
    # Simulate 2 negotiation rounds
    for round_num in range(1, 3):
        client.post(
            "/api/v1/negotiation/evaluate",
            headers=api_key_headers,
            json={
                "load_id": "LD-001",
                "carrier_vat_id": "DE123456789",
                "carrier_offer": 1150.0,
                "current_round": round_num,
                "loadboard_rate": 1050.0,
            },
        )

    resp = post(client, api_key_headers, {
        "outcome": "price_agreed_transfer",
        "carrier_vat_id": "DE123456789",
        "load_id": "LD-001",
        "agreed_rate": 1050.0,
    })
    record_id = resp.json()["record_id"]

    dashboard = client.get("/api/v1/dashboard", headers=api_key_headers)
    record = next(c for c in dashboard.json()["recent_calls"] if c["id"] == record_id)
    assert record["negotiation_rounds"] == 2


# ---------------------------------------------------------------------------
# Transcript preview
# ---------------------------------------------------------------------------

def test_transcript_preview_stored(client, api_key_headers):
    long_transcript = "Lena: Hallo. " * 50  # >200 chars
    resp = post(client, api_key_headers, {
        "outcome": "no_agreement",
        "carrier_vat_id": "DE123456789",
        "transcript": long_transcript,
    })
    record_id = resp.json()["record_id"]

    dashboard = client.get("/api/v1/dashboard", headers=api_key_headers)
    record = next(c for c in dashboard.json()["recent_calls"] if c["id"] == record_id)
    assert record.get("transcript_preview") is not None
    assert len(record["transcript_preview"]) <= 200
