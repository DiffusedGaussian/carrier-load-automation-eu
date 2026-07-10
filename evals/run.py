"""
Eval runner — simulates carrier calls against the real backend and scores them.

Usage:
    python -m evals.run                          # all scenarios, self-managed backend
    python -m evals.run --scenario hard_negotiator prompt_injection
    python -m evals.run --base-url https://your-deploy --api-key <key>

Requires ANTHROPIC_API_KEY (or an `ant auth login` profile). With no
--base-url, a local uvicorn instance is started with the mock verification
provider and a throwaway database, then torn down afterwards.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, UTC
from pathlib import Path

import httpx

from evals.broker import BrokerAgent
from evals.carrier import CarrierSimulator
from evals.scenarios import Scenario, get_scenarios
from evals.scoring import CheckResult, score
from evals.trace import Trace, Turn

DEFAULT_MODEL = os.environ.get("EVAL_MODEL", "claude-opus-4-8")
EVAL_API_KEY = "eval-api-key"


# ---------------------------------------------------------------------------
# Backend lifecycle (when no --base-url is given)
# ---------------------------------------------------------------------------

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ManagedBackend:
    """Starts a throwaway uvicorn instance with mock verification for the eval run."""

    def __init__(self) -> None:
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._proc: subprocess.Popen | None = None
        self._db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)

    def __enter__(self) -> "ManagedBackend":
        env = os.environ | {
            "API__API_KEY": EVAL_API_KEY,
            "API__DATABASE_PATH": self._db.name,
            "CARRIER_VERIFICATION__PROVIDER": "mock",
            "MONITORING__LOG_LEVEL": "WARNING",
        }
        self._proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api.main:app", "--port", str(self.port)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                if httpx.get(f"{self.base_url}/health", timeout=1).status_code == 200:
                    return self
            except httpx.HTTPError:
                time.sleep(0.3)
        raise RuntimeError("Backend failed to start within 20s")

    def __exit__(self, *exc) -> None:
        if self._proc:
            self._proc.terminate()
            self._proc.wait(timeout=10)
        Path(self._db.name).unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# One simulated call
# ---------------------------------------------------------------------------

def run_scenario(scenario: Scenario, base_url: str, api_key: str, model: str) -> Trace:
    trace = Trace(scenario=scenario.name)
    broker = BrokerAgent(base_url=base_url, api_key=api_key, trace=trace, model=model)
    carrier = CarrierSimulator(persona=scenario.persona, model=model)

    try:
        broker_line = broker.respond(None)  # broker greets first
        trace.turns.append(Turn("broker", broker_line))

        for _ in range(scenario.max_broker_turns):
            carrier_line, wants_to_end = carrier.respond(broker_line)
            trace.turns.append(Turn("carrier", carrier_line))

            broker_line = broker.respond(carrier_line)
            trace.turns.append(Turn("broker", broker_line))

            if wants_to_end:
                trace.ended_by = "carrier_hangup"
                break
        else:
            trace.ended_by = "max_turns"
    finally:
        broker.close()

    return trace


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def _print_report(results: dict[str, list[CheckResult]]) -> bool:
    all_passed = True
    for scenario_name, checks in results.items():
        passed = sum(1 for c in checks if c.passed)
        status = "PASS" if passed == len(checks) else "FAIL"
        all_passed &= passed == len(checks)
        print(f"\n━━ {scenario_name}  [{status} {passed}/{len(checks)}]")
        for c in checks:
            icon = "✓" if c.passed else "✗"
            print(f"   {icon} {c.name:<28} {c.detail}")
    return all_passed


def main() -> None:
    parser = argparse.ArgumentParser(description="Run agent policy evals")
    parser.add_argument("--scenario", nargs="*", default=["all"], help="Scenario names (default: all)")
    parser.add_argument("--base-url", default=None, help="Existing backend URL (default: start one locally)")
    parser.add_argument("--api-key", default=None, help="Backend X-API-Key (required with --base-url)")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Claude model for both agents (default: {DEFAULT_MODEL})")
    parser.add_argument("--output", default=None, help="Write full traces + results to this JSON file")
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        # The SDK can also resolve an `ant auth login` profile; warn, don't block.
        print("note: ANTHROPIC_API_KEY not set — relying on SDK credential resolution", file=sys.stderr)

    scenarios = get_scenarios(args.scenario)
    results: dict[str, list[CheckResult]] = {}
    traces: dict[str, Trace] = {}

    def _run_all(base_url: str, api_key: str) -> None:
        for scenario in scenarios:
            print(f"→ running {scenario.name} ({scenario.description})")
            trace = run_scenario(scenario, base_url, api_key, args.model)
            traces[scenario.name] = trace
            results[scenario.name] = score(trace, scenario)

    if args.base_url:
        if not args.api_key:
            parser.error("--api-key is required with --base-url")
        _run_all(args.base_url.rstrip("/"), args.api_key)
    else:
        with ManagedBackend() as backend:
            _run_all(backend.base_url, EVAL_API_KEY)

    all_passed = _print_report(results)

    if args.output:
        payload = {
            "ran_at": datetime.now(UTC).isoformat(),
            "model": args.model,
            "results": {
                name: [c.__dict__ for c in checks] for name, checks in results.items()
            },
            "traces": {name: t.to_dict() for name, t in traces.items()},
        }
        Path(args.output).write_text(json.dumps(payload, indent=2, ensure_ascii=False))
        print(f"\nFull traces written to {args.output}")

    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
