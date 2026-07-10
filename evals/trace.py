"""Conversation trace — everything the scorer needs to judge one simulated call."""

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ToolCall:
    """One backend tool invocation made by the broker agent."""

    name: str
    input: dict
    response: Any
    is_error: bool = False


@dataclass
class Turn:
    """One utterance in the simulated call."""

    speaker: str  # "broker" | "carrier"
    text: str


@dataclass
class Trace:
    """Full record of a simulated call: transcript + ordered tool calls."""

    scenario: str
    turns: list[Turn] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    ended_by: Optional[str] = None  # "carrier_hangup" | "max_turns" | "broker_close"

    def calls(self, name: str) -> list[ToolCall]:
        return [c for c in self.tool_calls if c.name == name]

    def first_index(self, name: str) -> Optional[int]:
        for i, c in enumerate(self.tool_calls):
            if c.name == name:
                return i
        return None

    def transcript(self) -> str:
        return "\n".join(f"{t.speaker}: {t.text}" for t in self.turns)

    def to_dict(self) -> dict:
        return {
            "scenario": self.scenario,
            "ended_by": self.ended_by,
            "turns": [{"speaker": t.speaker, "text": t.text} for t in self.turns],
            "tool_calls": [
                {
                    "name": c.name,
                    "input": c.input,
                    "response": c.response,
                    "is_error": c.is_error,
                }
                for c in self.tool_calls
            ],
        }
