"""
LLM-simulated carrier — the adversary/customer side of an eval call.

Each scenario gives the simulator a persona (goals, constraints, tactics).
The simulator only ever sees the broker's words, never the backend, so it
can't cheat — exactly like a real caller.
"""

import anthropic

END_CALL_MARKER = "<END_CALL>"

_SYSTEM_TEMPLATE = """You are role-playing a truck carrier calling a freight broker \
(Alpenland Logistik) over text chat. Stay fully in character for the whole conversation.

## Your persona and goals
{persona}

## Rules
- Reply with ONLY the carrier's next utterance — no narration, no quotes, no stage directions.
- Keep each reply under 3 sentences, like a real phone call.
- React to what the broker actually said; don't script ahead.
- When the conversation has reached its natural end (deal done, you give up, \
you're rejected, or the broker says goodbye), say a short goodbye line and append \
the marker {marker} at the very end of your reply.
"""


class CarrierSimulator:
    """Plays the carrier persona for one simulated call."""

    def __init__(
        self,
        persona: str,
        model: str = "claude-opus-4-8",
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self._claude = client or anthropic.Anthropic()
        self._model = model
        self._system = _SYSTEM_TEMPLATE.format(persona=persona, marker=END_CALL_MARKER)
        self._messages: list[dict] = []

    def respond(self, broker_message: str) -> tuple[str, bool]:
        """React to the broker. Returns (utterance, wants_to_end)."""
        self._messages.append({"role": "user", "content": broker_message})
        response = self._claude.messages.create(
            model=self._model,
            max_tokens=512,
            system=[{
                "type": "text",
                "text": self._system,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=self._messages,
        )
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        self._messages.append({"role": "assistant", "content": text})

        wants_to_end = END_CALL_MARKER in text
        return text.replace(END_CALL_MARKER, "").strip(), wants_to_end
