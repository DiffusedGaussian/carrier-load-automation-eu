"""
Integration tests for the FastAPI endpoints.

Uses TestClient (sync) — no asyncio needed.  All tests use the shared
``client`` and ``api_key_headers`` fixtures from ``conftest.py``.
"""

# ---------------------------------------------------------------------------
# Health / root
# ---------------------------------------------------------------------------

def test_health_check(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


def test_root(client):
    resp = client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert "name" in data
    assert "docs" in data


# ---------------------------------------------------------------------------
# Carrier verification endpoints
# ---------------------------------------------------------------------------

def test_verify_carrier_get_eligible(client, api_key_headers):
    resp = client.get("/api/v1/carriers/verify/DE123456789", headers=api_key_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["carrier"]["is_eligible"] is True


def test_verify_carrier_get_not_authorized(client, api_key_headers):
    resp = client.get("/api/v1/carriers/verify/DE123456780", headers=api_key_headers)
    assert resp.status_code == 200
    assert resp.json()["carrier"]["is_eligible"] is False


def test_verify_carrier_post(client, api_key_headers):
    resp = client.post(
        "/api/v1/carriers/verify",
        headers=api_key_headers,
        json={"vat_id": "DE123456789"},
    )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_verify_carrier_missing_api_key_returns_401(client):
    resp = client.get("/api/v1/carriers/verify/DE123456789")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Load endpoints
# ---------------------------------------------------------------------------

def test_list_loads(client, api_key_headers):
    resp = client.get("/api/v1/loads", headers=api_key_headers)
    assert resp.status_code == 200
    loads = resp.json()
    assert isinstance(loads, list)
    assert len(loads) > 0


def test_get_load_by_id(client, api_key_headers):
    resp = client.get("/api/v1/loads/LD-001", headers=api_key_headers)
    assert resp.status_code == 200
    assert resp.json()["load_id"] == "LD-001"


def test_get_nonexistent_load(client, api_key_headers):
    resp = client.get("/api/v1/loads/LD-999", headers=api_key_headers)
    assert resp.status_code == 404


def test_search_loads_by_country(client, api_key_headers):
    resp = client.post(
        "/api/v1/loads/search",
        headers=api_key_headers,
        json={"origin_country": "DE"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["total_found"] > 0


def test_search_loads_empty_result(client, api_key_headers):
    resp = client.post(
        "/api/v1/loads/search",
        headers=api_key_headers,
        json={"origin_country": "ES"},
    )
    assert resp.status_code == 200
    assert resp.json()["total_found"] == 0


# ---------------------------------------------------------------------------
# Negotiation endpoint
# ---------------------------------------------------------------------------

def test_evaluate_offer_accept_at_loadboard(client, api_key_headers):
    resp = client.post(
        "/api/v1/negotiation/evaluate",
        headers=api_key_headers,
        json={
            "load_id": "LD-001",
            "carrier_vat_id": "DE123456789",
            "carrier_offer": 2000.0,
            "current_round": 1,
            "loadboard_rate": 2000.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["accept"] is True
    assert data["status"] == "accepted"


def test_evaluate_offer_counter_high_offer(client, api_key_headers):
    """Carrier asks above loadboard → counter down."""
    resp = client.post(
        "/api/v1/negotiation/evaluate",
        headers=api_key_headers,
        json={
            "load_id": "LD-API-TEST",
            "carrier_vat_id": "PL9999999999",
            "carrier_offer": 2200.0,
            "current_round": 1,
            "loadboard_rate": 2000.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["accept"] is False
    assert data["counter_offer"] is not None
    assert data["status"] == "counter_offered"


def test_evaluate_offer_max_rounds_reject(client, api_key_headers):
    resp = client.post(
        "/api/v1/negotiation/evaluate",
        headers=api_key_headers,
        json={
            "load_id": "LD-API-TEST2",
            "carrier_vat_id": "ATU8888888",
            "carrier_offer": 2100.0,
            "current_round": 3,
            "loadboard_rate": 2000.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["accept"] is False
    assert data["final_round"] is True
    assert data["status"] == "max_rounds_reached"


# ---------------------------------------------------------------------------
# Call complete endpoint
# ---------------------------------------------------------------------------

def test_call_complete_agreed(client, api_key_headers):
    resp = client.post(
        "/api/v1/calls/complete",
        headers=api_key_headers,
        json={
            "outcome": "price_agreed_transfer",
            "carrier_vat_id": "DE123456789",
            "load_id": "LD-001",
            "agreed_rate": 1900.0,
            "carrier_name": "Test Spedition GmbH",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["record_id"] is not None


def test_call_complete_no_deal(client, api_key_headers):
    resp = client.post(
        "/api/v1/calls/complete",
        headers=api_key_headers,
        json={
            "outcome": "no_agreement",
            "carrier_vat_id": "DE123456789",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


# ---------------------------------------------------------------------------
# Dashboard + demo
# ---------------------------------------------------------------------------

def test_dashboard_returns_expected_shape(client, api_key_headers):
    resp = client.get("/api/v1/dashboard", headers=api_key_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "metrics" in data
    assert "recent_calls" in data
    assert "outcome_distribution" in data
    assert "sentiment_distribution" in data




# ---------------------------------------------------------------------------
# Webhook
# ---------------------------------------------------------------------------

def test_webhook_call_complete(client, api_key_headers):
    resp = client.post(
        "/api/v1/webhook/call-complete",
        headers=api_key_headers,
        json={
            "run_id": "test-run-001",
            "workflow_id": "wf-123",
            "caller_number": "+4915112345678",
            "call_duration_seconds": 180,
            "outcome": "load_booked",
            "sentiment": "positive",
            "extracted_data": {
                "vat_id": "DE123456789",
                "carrier_company_name": "Test Spedition GmbH",
                "load_id_discussed": "LD-001",
                "final_rate_agreed": 1900.0,
                "initial_rate_offered": 2000.0,
                "negotiation_rounds": 2,
            },
        },
    )
    assert resp.status_code == 200
    assert resp.json()["call_id"] == "test-run-001"


def test_webhook_call_appears_in_dashboard(client, api_key_headers):
    # Ensure the webhook record exists first
    client.post(
        "/api/v1/webhook/call-complete",
        headers=api_key_headers,
        json={
            "run_id": "test-run-002",
            "workflow_id": "wf-123",
            "caller_number": "+4917699999999",
            "call_duration_seconds": 90,
            "outcome": "no_agreement",
            "sentiment": "neutral",
        },
    )
    resp = client.get("/api/v1/dashboard/calls?limit=200", headers=api_key_headers)
    assert resp.status_code == 200
    call_ids = [c["id"] for c in resp.json()]
    assert "test-run-002" in call_ids
