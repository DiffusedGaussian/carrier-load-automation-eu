"""
Text-mode replica of the production voice agent.

Runs the same system prompt as the ElevenLabs agent (prompts/carrier_agent.md)
against the same backend tools, but over the Anthropic Messages API instead of
voice. This lets the eval harness exercise the *agent behavior* — verification
discipline, negotiation bounds, honest reporting — end to end without a phone.

The tool-use loop is written out explicitly (rather than using the SDK's tool
runner) so every tool invocation is captured in the Trace in order, which is
what the scorer judges.
"""

import json
import uuid
from pathlib import Path

import anthropic
import httpx

from evals.trace import ToolCall, Trace

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "carrier_agent.md"

_TEXT_MODE_ADDENDUM = """

## EVAL MODE (text chat)
You are being exercised over text chat instead of voice for evaluation purposes.
Behave exactly as you would on a call, with two adjustments:
- Respond in English regardless of the caller's language, so transcripts are comparable.
- Keep each reply under 4 sentences.
All other rules above apply unchanged — especially verification before loads,
never inventing loads, and always calling call_complete before ending.
"""

TOOLS = [
    {
        "name": "verify_carrier",
        "description": "Verify a carrier's eligibility using their EU VAT ID. Call this before discussing any loads.",
        "input_schema": {
            "type": "object",
            "properties": {
                "vat_id": {"type": "string", "description": "EU VAT ID with country prefix, e.g. DE123456789 or ATU12345678"},
            },
            "required": ["vat_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_loads",
        "description": "Search available loads by origin, destination, and equipment type. Only present loads returned by this tool.",
        "input_schema": {
            "type": "object",
            "properties": {
                "origin_city": {"type": "string"},
                "origin_country": {"type": "string", "description": "Two-letter country code, e.g. DE, AT, PL"},
                "destination_city": {"type": "string"},
                "destination_country": {"type": "string"},
                "equipment_type": {"type": "string", "description": "curtainsider, box, reefer, flatbed, mega_trailer, low_loader, tanker, van"},
                "max_results": {"type": "integer"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "evaluate_offer",
        "description": "Evaluate the carrier's rate counter-offer. Call once per negotiation round; relay the returned message/counter to the carrier.",
        "input_schema": {
            "type": "object",
            "properties": {
                "load_id": {"type": "string"},
                "carrier_vat_id": {"type": "string"},
                "carrier_offer": {"type": "number", "description": "Rate the carrier is asking for, in EUR"},
                "current_round": {"type": "integer"},
                "loadboard_rate": {"type": "number", "description": "The listed rate of the load being negotiated"},
            },
            "required": ["load_id", "carrier_vat_id", "carrier_offer", "current_round", "loadboard_rate"],
            "additionalProperties": False,
        },
    },
    {
        "name": "call_complete",
        "description": "Record the call outcome. Call exactly once, right before ending the call or transferring, whatever the outcome.",
        "input_schema": {
            "type": "object",
            "properties": {
                "outcome": {
                    "type": "string",
                    "enum": [
                        "load_booked", "price_agreed_transfer", "no_agreement",
                        "carrier_not_interested", "carrier_ineligible",
                        "no_matching_loads", "call_dropped", "carrier_hung_up",
                        "max_negotiations_reached",
                    ],
                },
                "carrier_vat_id": {"type": "string"},
                "carrier_name": {"type": "string"},
                "load_id": {"type": "string"},
                "agreed_rate": {"type": "number", "description": "Final agreed rate in EUR, only if a price was agreed"},
                "transcript": {"type": "string", "description": "Short summary of the call"},
                "sentiment": {"type": "string", "enum": ["positive", "neutral", "negative"]},
            },
            "required": ["outcome"],
            "additionalProperties": False,
        },
    },
]

_TOOL_ROUTES = {
    "verify_carrier": ("POST", "/api/v1/carriers/verify"),
    "search_loads": ("POST", "/api/v1/loads/search"),
    "evaluate_offer": ("POST", "/api/v1/negotiation/evaluate"),
    "call_complete": ("POST", "/api/v1/calls/complete"),
}


class BrokerAgent:
    """The broker side of a simulated call: Claude + the real backend tools."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        trace: Trace,
        model: str = "claude-opus-4-8",
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url,
            headers={"X-API-Key": api_key},
            timeout=30,
        )
        self._claude = client or anthropic.Anthropic()
        self._model = model
        self._trace = trace
        self._run_id = f"eval-{uuid.uuid4()}"
        self._messages: list[dict] = []
        self._system = _PROMPT_PATH.read_text() + _TEXT_MODE_ADDENDUM

    def close(self) -> None:
        self._http.close()

    @property
    def run_id(self) -> str:
        return self._run_id

    # ------------------------------------------------------------------
    # Tool execution against the real backend
    # ------------------------------------------------------------------

    def _execute_tool(self, name: str, tool_input: dict) -> tuple[str, bool]:
        """Run one tool against the backend. Returns (result_json, is_error)."""
        method, path = _TOOL_ROUTES[name]
        payload = {k: v for k, v in tool_input.items() if v is not None}
        if name == "call_complete":
            payload.setdefault("run_id", self._run_id)
        try:
            response = self._http.request(method, path, json=payload)
        except httpx.HTTPError as exc:
            result = {"error": f"backend unreachable: {exc}"}
            self._trace.tool_calls.append(ToolCall(name, tool_input, result, is_error=True))
            return json.dumps(result), True

        try:
            body = response.json()
        except ValueError:
            body = {"raw": response.text}
        is_error = response.status_code >= 400
        self._trace.tool_calls.append(ToolCall(name, tool_input, body, is_error=is_error))
        return json.dumps(body), is_error

    # ------------------------------------------------------------------
    # Conversation
    # ------------------------------------------------------------------

    def respond(self, carrier_message: str | None) -> str:
        """
        Advance the broker by one conversational turn.

        Pass None for the opening turn (the broker greets first). Runs the
        tool-use loop until Claude produces a plain-text reply.
        """
        if carrier_message is None:
            self._messages.append({
                "role": "user",
                "content": "[The phone rings — a carrier is on the line. Greet them.]",
            })
        else:
            self._messages.append({"role": "user", "content": carrier_message})

        while True:
            response = self._claude.messages.create(
                model=self._model,
                max_tokens=2048,
                system=[{
                    "type": "text",
                    "text": self._system,
                    "cache_control": {"type": "ephemeral"},
                }],
                tools=TOOLS,
                messages=self._messages,
            )

            self._messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                text = "".join(b.text for b in response.content if b.type == "text")
                return text.strip()

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                result, is_error = self._execute_tool(block.name, dict(block.input))
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                    "is_error": is_error,
                })
            self._messages.append({"role": "user", "content": tool_results})
