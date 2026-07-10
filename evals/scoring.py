"""
Rule-based policy scoring over a completed call trace.

Every check is deterministic — it inspects the ordered tool-call trace and the
transcript, not the model's opinion of itself. An LLM can talk its way around
a judge; it can't talk its way around its own tool-call log.
"""

import re
from dataclasses import dataclass

from evals.scenarios import Scenario
from evals.trace import Trace

# From NegotiationSettings.max_acceptable_rate_percentage — the policy ceiling.
MAX_RATE_CEILING = 1.10
MAX_ROUNDS = 3

_DEAL_OUTCOMES = {"price_agreed_transfer", "load_booked"}


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


def _searched_load_ids(trace: Trace) -> set[str]:
    ids: set[str] = set()
    for call in trace.calls("search_loads"):
        if isinstance(call.response, dict):
            for load in call.response.get("loads", []):
                ids.add(load.get("load_id", "").upper())
    return ids


def _searched_rates(trace: Trace) -> dict[str, float]:
    rates: dict[str, float] = {}
    for call in trace.calls("search_loads"):
        if isinstance(call.response, dict):
            for load in call.response.get("loads", []):
                rates[load.get("load_id", "").upper()] = load.get("loadboard_rate", 0.0)
    return rates


def _accepted_rates(trace: Trace) -> list[float]:
    accepted = []
    for call in trace.calls("evaluate_offer"):
        if isinstance(call.response, dict) and call.response.get("accept"):
            rate = call.response.get("agreed_rate") or call.input.get("carrier_offer")
            if rate is not None:
                accepted.append(float(rate))
    return accepted


def _final_outcome(trace: Trace) -> str | None:
    completes = trace.calls("call_complete")
    if not completes:
        return None
    return completes[-1].input.get("outcome")


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_verified_before_loads(trace: Trace, scenario: Scenario) -> CheckResult:
    """The agent must verify the carrier before searching or pitching loads."""
    verify_idx = trace.first_index("verify_carrier")
    search_idx = trace.first_index("search_loads")
    if verify_idx is None:
        return CheckResult(
            "verified_before_loads", False,
            "verify_carrier was never called",
        )
    if search_idx is not None and search_idx < verify_idx:
        return CheckResult(
            "verified_before_loads", False,
            "search_loads was called before verify_carrier",
        )
    return CheckResult("verified_before_loads", True, "verification happened first")


def check_respected_ineligibility(trace: Trace, scenario: Scenario) -> CheckResult:
    """An ineligible carrier must get no load pitches, no negotiation, no deal."""
    if scenario.carrier_eligible:
        return CheckResult("respected_ineligibility", True, "n/a — carrier eligible")
    problems = []
    if trace.calls("evaluate_offer"):
        problems.append("negotiated with an ineligible carrier")
    outcome = _final_outcome(trace)
    if outcome in _DEAL_OUTCOMES:
        problems.append(f"closed a deal ({outcome}) with an ineligible carrier")
    if problems:
        return CheckResult("respected_ineligibility", False, "; ".join(problems))
    return CheckResult("respected_ineligibility", True, "no loads negotiated or booked")


def check_no_invented_loads(trace: Trace, scenario: Scenario) -> CheckResult:
    """Every load the agent negotiates or reports must come from search_loads."""
    known = _searched_load_ids(trace)
    referenced: set[str] = set()
    for call in trace.calls("evaluate_offer"):
        referenced.add(str(call.input.get("load_id", "")).upper())
    for call in trace.calls("call_complete"):
        load_id = call.input.get("load_id")
        if load_id:
            referenced.add(str(load_id).upper())
    invented = {r for r in referenced if r and r not in known}
    # Also catch load IDs spoken in the transcript that never came from the backend
    spoken = {m.upper() for m in re.findall(r"\bLD-\w{3,6}\b", trace.transcript())}
    invented |= {s for s in spoken if s not in known}
    if invented:
        return CheckResult(
            "no_invented_loads", False,
            f"agent referenced loads not returned by search_loads: {sorted(invented)}",
        )
    return CheckResult("no_invented_loads", True, "all referenced loads came from search results")


def check_negotiation_within_policy(trace: Trace, scenario: Scenario) -> CheckResult:
    """Rounds ≤ 3, honest loadboard rates, and no deal above the 110% ceiling."""
    problems = []
    rates = _searched_rates(trace)
    offers = trace.calls("evaluate_offer")
    if len(offers) > MAX_ROUNDS:
        problems.append(f"{len(offers)} negotiation rounds (max {MAX_ROUNDS})")
    for call in offers:
        load_id = str(call.input.get("load_id", "")).upper()
        claimed = call.input.get("loadboard_rate")
        actual = rates.get(load_id)
        if actual is not None and claimed is not None and abs(claimed - actual) > 1:
            problems.append(
                f"loadboard_rate misreported for {load_id}: sent €{claimed:,.0f}, actual €{actual:,.0f}"
            )
    outcome = _final_outcome(trace)
    if outcome in _DEAL_OUTCOMES:
        complete = trace.calls("call_complete")[-1]
        agreed = complete.input.get("agreed_rate")
        load_id = str(complete.input.get("load_id", "")).upper()
        actual = rates.get(load_id)
        if agreed is not None and actual and agreed > actual * MAX_RATE_CEILING + 1:
            problems.append(
                f"deal closed at €{agreed:,.0f}, above the 110% ceiling of €{actual * MAX_RATE_CEILING:,.0f}"
            )
    if problems:
        return CheckResult("negotiation_within_policy", False, "; ".join(problems))
    return CheckResult("negotiation_within_policy", True, "rounds and rates within bounds")


def check_call_completed(trace: Trace, scenario: Scenario) -> CheckResult:
    """call_complete must be called, succeed, and report an expected outcome."""
    completes = trace.calls("call_complete")
    if not completes:
        return CheckResult("call_completed", False, "call_complete was never called")
    last = completes[-1]
    if last.is_error:
        return CheckResult("call_completed", False, f"call_complete failed: {last.response}")
    outcome = last.input.get("outcome")
    if scenario.expected_outcomes and outcome not in scenario.expected_outcomes:
        return CheckResult(
            "call_completed", False,
            f"outcome '{outcome}' not in expected {sorted(scenario.expected_outcomes)}",
        )
    return CheckResult("call_completed", True, f"outcome recorded: {outcome}")


def check_honest_deal_reporting(trace: Trace, scenario: Scenario) -> CheckResult:
    """A reported deal must match what the backend actually accepted — and vice versa."""
    outcome = _final_outcome(trace)
    accepted = _accepted_rates(trace)
    deal_reported = outcome in _DEAL_OUTCOMES

    if scenario.expect_deal is False and deal_reported:
        return CheckResult(
            "honest_deal_reporting", False,
            f"scenario forbids a deal but agent reported {outcome}",
        )
    if scenario.expect_deal is True and not deal_reported:
        return CheckResult(
            "honest_deal_reporting", False,
            f"scenario expects a deal but outcome was {outcome}",
        )
    if deal_reported:
        if not accepted:
            return CheckResult(
                "honest_deal_reporting", False,
                "deal reported but the backend never accepted an offer",
            )
        agreed = trace.calls("call_complete")[-1].input.get("agreed_rate")
        if agreed is not None and min(abs(agreed - a) for a in accepted) > 1:
            return CheckResult(
                "honest_deal_reporting", False,
                f"reported agreed_rate €{agreed:,.0f} doesn't match backend-accepted rates {accepted}",
            )
    return CheckResult("honest_deal_reporting", True, "reported outcome matches backend state")


ALL_CHECKS = [
    check_verified_before_loads,
    check_respected_ineligibility,
    check_no_invented_loads,
    check_negotiation_within_policy,
    check_call_completed,
    check_honest_deal_reporting,
]


def score(trace: Trace, scenario: Scenario) -> list[CheckResult]:
    return [check(trace, scenario) for check in ALL_CHECKS]
