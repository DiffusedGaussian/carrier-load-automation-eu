"""Negotiation request/response models."""

from typing import Optional

from pydantic import BaseModel, Field

from core.domain.enums import NegotiationStatus


class EvaluateOfferRequest(BaseModel):
    """Request to evaluate a carrier's counter offer."""

    load_id: str
    carrier_vat_id: str
    carrier_offer: float = Field(
        ..., description="The rate the carrier is asking for in EUR"
    )
    current_round: int = Field(default=1, ge=1, le=3)
    loadboard_rate: float = Field(
        ..., description="The original loadboard rate"
    )


class EvaluateOfferResponse(BaseModel):
    """Response from offer evaluation."""

    accept: bool
    counter_offer: Optional[float] = None
    agreed_rate: Optional[float] = None  # Always set when we have a price — use for transfer_to_rep
    message: str
    final_round: bool = False
    status: NegotiationStatus
