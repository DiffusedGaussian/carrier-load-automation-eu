"""
Negotiation Service — handles rate negotiation logic with carriers.

Alpenland Logistik is the BUYER (freight broker). Carriers are SELLERS.
- Carrier wants to be paid HIGH
- Alpenland wants to pay LOW
- Loadboard rate = the posted market rate (Alpenland's target/ceiling)
- Carrier offers above loadboard → negotiate down
- Carrier offers at or below loadboard → accept immediately
"""

from typing import Optional, Dict
from datetime import datetime, timedelta, UTC
import uuid

from core.domain.negotiation import EvaluateOfferRequest, EvaluateOfferResponse
from core.domain.enums import NegotiationStatus
from config.settings import NegotiationSettings


def _round_to_25(amount: float) -> float:
    """Floor to nearest €25 — buyer always rounds down."""
    import math
    return math.floor(amount / 25) * 25


class NegotiationService:
    """Service for handling rate negotiations with carriers."""

    _SESSION_TTL_HOURS = 24

    def __init__(self, negotiation_settings: NegotiationSettings) -> None:
        self._settings = negotiation_settings
        self._sessions: Dict[str, dict] = {}

    def _evict_stale_sessions(self) -> None:
        cutoff = datetime.now(UTC) - timedelta(hours=self._SESSION_TTL_HOURS)
        stale = [k for k, v in self._sessions.items() if v["created_at"] < cutoff]
        for k in stale:
            del self._sessions[k]

    @staticmethod
    def _get_session_key(load_id: str, carrier_vat_id: str) -> str:
        return f"{load_id}:{carrier_vat_id}"

    def _counter_down(
        self,
        loadboard_rate: float,
        carrier_offer: float,
        last_counter: Optional[float] = None,
    ) -> float:
        """
        Move 1/3 of the way from our last counter toward the carrier's offer.
        Uses loadboard rate as the starting point on the first round.

        Example: loadboard=€1050, carrier=€1200 → €1050 + €150/3 = €1100
        Next round: carrier=€1175 → €1100 + €75/3 = €1125
        """
        prev = last_counter if last_counter is not None else loadboard_rate
        max_acceptable = loadboard_rate * self._settings.max_acceptable_rate_percentage
        counter = prev + (carrier_offer - prev) / 3
        return _round_to_25(min(counter, max_acceptable))

    async def evaluate_offer(
        self, request: EvaluateOfferRequest
    ) -> EvaluateOfferResponse:
        """
        Evaluate a carrier's counter offer.

        Alpenland is the buyer — lower carrier offer = better deal for Alpenland.
        """
        self._evict_stale_sessions()

        session_key = self._get_session_key(request.load_id, request.carrier_vat_id)
        if session_key not in self._sessions:
            self._sessions[session_key] = {
                "id": str(uuid.uuid4()),
                "load_id": request.load_id,
                "carrier_vat_id": request.carrier_vat_id,
                "rounds": [],
                "created_at": datetime.now(UTC),
            }

        session = self._sessions[session_key]
        loadboard_rate = request.loadboard_rate
        carrier_offer = request.carrier_offer
        current_round = request.current_round
        max_rounds = self._settings.max_negotiation_rounds
        max_acceptable = loadboard_rate * self._settings.max_acceptable_rate_percentage

        last_counter = session.get("last_counter")

        session["rounds"].append({
            "round": current_round,
            "carrier_offer": carrier_offer,
            "timestamp": datetime.now(UTC).isoformat(),
        })

        # Case 1: Carrier at or below loadboard rate — great deal, accept immediately
        if carrier_offer <= loadboard_rate:
            return EvaluateOfferResponse(
                accept=True,
                agreed_rate=carrier_offer,
                message=(
                    f"That works for me — let's do €{carrier_offer:,.0f}. "
                    "Let me get you over to one of our reps to lock this in."
                ),
                final_round=True,
                status=NegotiationStatus.ACCEPTED,
            )

        # Case 2: Above loadboard but within max acceptable — negotiate down
        if carrier_offer <= max_acceptable:
            counter = self._counter_down(loadboard_rate, carrier_offer, last_counter)
            session["last_counter"] = counter

            if current_round >= max_rounds:
                return EvaluateOfferResponse(
                    accept=False,
                    counter_offer=counter,
                    agreed_rate=counter,
                    message=(
                        f"I hear you, but the best I can do on this lane is €{counter:,.0f}. "
                        "That's our final number — does that work for you?"
                    ),
                    final_round=True,
                    status=NegotiationStatus.MAX_ROUNDS_REACHED,
                )
            return EvaluateOfferResponse(
                accept=False,
                counter_offer=counter,
                agreed_rate=counter,
                message=(
                    f"I hear you, but I can't go that high on this lane. "
                    f"How about €{counter:,.0f}? That's a solid rate for this run."
                ),
                final_round=False,
                status=NegotiationStatus.COUNTER_OFFERED,
            )

        # Case 3: Way above max acceptable — walk away
        return EvaluateOfferResponse(
            accept=False,
            counter_offer=None,
            message=(
                f"I appreciate the call, but €{carrier_offer:,.0f} is above what "
                "we can do on this lane. I'm sorry I can't make it work this time — "
                "give us a call when you're in the area again."
            ),
            final_round=True,
            status=NegotiationStatus.REJECTED,
        )

    def get_session_summary(self, load_id: str, carrier_vat_id: str) -> Optional[dict]:
        session_key = self._get_session_key(load_id, carrier_vat_id)
        return self._sessions.get(session_key)

    def clear_session(self, load_id: str, carrier_vat_id: str) -> None:
        session_key = self._get_session_key(load_id, carrier_vat_id)
        self._sessions.pop(session_key, None)
