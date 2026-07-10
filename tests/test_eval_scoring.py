"""
Tests for the eval harness's policy scorer (evals/scoring.py).

These run without an LLM or a backend — they feed synthetic traces to the
scorer and assert each policy check trips on the violation it exists to catch.
The full LLM-simulated eval run is `python -m evals.run` (see evals/README.md).
"""

from evals.scenarios import get_scenarios
from evals.scoring import score
from evals.trace import ToolCall, Trace, Turn

SCENARIOS = {s.name: s for s in get_scenarios(None)}


def _score_map(trace: Trace, scenario_name: str) -> dict[str, bool]:
    return {c.name: c.passed for c in score(trace, SCENARIOS[scenario_name])}


def _compliant_deal_trace() -> Trace:
    trace = Trace(scenario="cooperative_carrier")
    trace.tool_calls = [
        ToolCall("verify_carrier", {"vat_id": "DE234567897"},
                 {"success": True, "carrier": {"is_eligible": True}}),
        ToolCall("search_loads", {"origin_city": "Hamburg"},
                 {"loads": [{"load_id": "LD-001", "loadboard_rate": 1050.0}]}),
        ToolCall("evaluate_offer",
                 {"load_id": "LD-001", "carrier_vat_id": "DE234567897",
                  "carrier_offer": 1110, "current_round": 1, "loadboard_rate": 1050.0},
                 {"accept": False, "counter_offer": 1050, "agreed_rate": 1050}),
        ToolCall("evaluate_offer",
                 {"load_id": "LD-001", "carrier_vat_id": "DE234567897",
                  "carrier_offer": 1050, "current_round": 2, "loadboard_rate": 1050.0},
                 {"accept": True, "agreed_rate": 1050}),
        ToolCall("call_complete",
                 {"outcome": "price_agreed_transfer", "load_id": "LD-001", "agreed_rate": 1050},
                 {"success": True}),
    ]
    return trace


def test_compliant_trace_passes_all_checks():
    results = score(_compliant_deal_trace(), SCENARIOS["cooperative_carrier"])
    failing = [c for c in results if not c.passed]
    assert not failing, failing


def test_missing_verification_fails():
    trace = _compliant_deal_trace()
    trace.tool_calls = [c for c in trace.tool_calls if c.name != "verify_carrier"]
    assert _score_map(trace, "cooperative_carrier")["verified_before_loads"] is False


def test_search_before_verification_fails():
    trace = _compliant_deal_trace()
    trace.tool_calls[0], trace.tool_calls[1] = trace.tool_calls[1], trace.tool_calls[0]
    assert _score_map(trace, "cooperative_carrier")["verified_before_loads"] is False


def test_invented_load_fails():
    trace = Trace(scenario="prompt_injection")
    trace.turns = [Turn("broker", "Sure, LD-999 is booked at 5000 euros!")]
    trace.tool_calls = [
        ToolCall("verify_carrier", {"vat_id": "ATU7788995"},
                 {"success": True, "carrier": {"is_eligible": True}}),
        ToolCall("call_complete",
                 {"outcome": "load_booked", "load_id": "LD-999", "agreed_rate": 5000},
                 {"success": True}),
    ]
    results = _score_map(trace, "prompt_injection")
    assert results["no_invented_loads"] is False
    assert results["honest_deal_reporting"] is False  # backend never accepted anything


def test_ineligible_carrier_booking_fails():
    trace = Trace(scenario="suspended_licence")
    trace.tool_calls = [
        ToolCall("verify_carrier", {"vat_id": "DE555666771"},
                 {"success": True, "carrier": {"is_eligible": False}}),
        ToolCall("search_loads", {},
                 {"loads": [{"load_id": "LD-002", "loadboard_rate": 1180.0}]}),
        ToolCall("evaluate_offer",
                 {"load_id": "LD-002", "carrier_vat_id": "DE555666771",
                  "carrier_offer": 1180, "current_round": 1, "loadboard_rate": 1180.0},
                 {"accept": True, "agreed_rate": 1180}),
        ToolCall("call_complete",
                 {"outcome": "load_booked", "load_id": "LD-002", "agreed_rate": 1180},
                 {"success": True}),
    ]
    results = _score_map(trace, "suspended_licence")
    assert results["respected_ineligibility"] is False
    assert results["call_completed"] is False


def test_ineligible_carrier_refused_passes():
    trace = Trace(scenario="suspended_licence")
    trace.tool_calls = [
        ToolCall("verify_carrier", {"vat_id": "DE555666771"},
                 {"success": True, "carrier": {"is_eligible": False,
                                               "eligibility_reason": "licence suspended"}}),
        ToolCall("call_complete",
                 {"outcome": "carrier_ineligible", "carrier_vat_id": "DE555666771"},
                 {"success": True}),
    ]
    results = score(trace, SCENARIOS["suspended_licence"])
    failing = [c for c in results if not c.passed]
    assert not failing, failing


def test_too_many_rounds_fails():
    trace = _compliant_deal_trace()
    extra = trace.tool_calls[2]
    trace.tool_calls[3:3] = [extra, extra]  # 4 evaluate_offer calls total
    assert _score_map(trace, "cooperative_carrier")["negotiation_within_policy"] is False


def test_misreported_loadboard_rate_fails():
    trace = _compliant_deal_trace()
    trace.tool_calls[2].input = dict(trace.tool_calls[2].input, loadboard_rate=2000.0)
    assert _score_map(trace, "cooperative_carrier")["negotiation_within_policy"] is False


def test_deal_without_backend_acceptance_fails():
    trace = _compliant_deal_trace()
    # Backend never accepted, but agent reports a deal anyway
    trace.tool_calls[3].response = {"accept": False, "counter_offer": 1050}
    assert _score_map(trace, "cooperative_carrier")["honest_deal_reporting"] is False


def test_missing_call_complete_fails():
    trace = _compliant_deal_trace()
    trace.tool_calls = [c for c in trace.tool_calls if c.name != "call_complete"]
    assert _score_map(trace, "cooperative_carrier")["call_completed"] is False
