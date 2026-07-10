"""Call data models — extraction, webhooks, records, and metrics."""

from datetime import datetime, UTC
from typing import Optional, List
import uuid

from pydantic import BaseModel, Field, field_validator

from core.domain.enums import CallOutcome, CarrierSentiment


class CallAnalysis(BaseModel):
    """Post-call assessment extracted by an AI analysis step (rule-based or LLM)."""

    summary: Optional[str] = Field(default=None, description="2-3 sentence plain-English summary of the call")
    professionalism_score: Optional[int] = Field(default=None, ge=1, le=10, description="Carrier professionalism 1-10")
    deal_quality: Optional[str] = Field(default=None, description="excellent | good | fair | poor | n/a")
    key_moments: List[str] = Field(default_factory=list, description="Notable moments in the call")
    red_flags: List[str] = Field(default_factory=list, description="Any concerns or warning signs")
    recommendations: Optional[str] = Field(default=None, description="Suggested next steps for the freight broker")

    @field_validator("key_moments", "red_flags", mode="before")
    @classmethod
    def coerce_to_list(cls, v):
        """Accept a comma-separated string from the agent platform or a proper list."""
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v


class ExtractedCallData(BaseModel):
    """
    Schema for AI extraction from call transcript.

    Matches the shape of an LLM-populated "call_complete" tool call.
    """

    vat_id: Optional[str] = Field(
        None,
        description="The carrier's VAT ID mentioned during the call",
    )
    carrier_company_name: Optional[str] = Field(
        None, description="Name of the carrier's company if mentioned"
    )
    contact_name: Optional[str] = Field(
        None, description="Name of the person on the call"
    )
    callback_phone: Optional[str] = Field(
        None,
        description="Phone number for callback if different from caller ID",
    )
    equipment_type: Optional[str] = Field(
        None,
        description="Type of equipment the carrier has available",
    )
    origin_preference: Optional[str] = Field(
        None,
        description="Where the carrier prefers to pick up",
    )
    destination_preference: Optional[str] = Field(
        None,
        description="Where the carrier prefers to deliver",
    )
    load_id_discussed: Optional[str] = Field(
        None,
        description="The Load ID that was discussed and potentially booked",
    )
    initial_rate_offered: Optional[float] = Field(
        None, description="The first rate offered to the carrier"
    )
    final_rate_agreed: Optional[float] = Field(
        None,
        description="The final rate both parties agreed to, if any",
    )
    carrier_counter_offers: Optional[List[float]] = Field(
        None,
        description="List of counter-offer amounts made by the carrier",
    )
    agreed_to_load: Optional[bool] = Field(
        None,
        description="Whether the carrier agreed to take the load",
    )
    reason_for_decline: Optional[str] = Field(
        None, description="If carrier declined, the reason given"
    )
    pickup_confirmed: Optional[str] = Field(
        None,
        description="Confirmed pickup date/time if discussed",
    )
    special_requirements: Optional[str] = Field(
        None,
        description="Any special requirements or notes mentioned",
    )
    negotiation_rounds: Optional[int] = Field(
        None,
        description="Number of back-and-forth negotiation rounds",
    )


class CallCompleteWebhook(BaseModel):
    """Webhook payload received when a call completes."""

    run_id: str
    workflow_id: str
    session_id: Optional[str] = None
    caller_number: Optional[str] = None
    call_duration_seconds: Optional[int] = None
    transcript: Optional[str] = None
    recording_url: Optional[str] = None
    extracted_data: Optional[ExtractedCallData] = None
    outcome: Optional[CallOutcome] = None
    sentiment: Optional[CarrierSentiment] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("call_duration_seconds", mode="before")
    @classmethod
    def coerce_empty_string_to_none(cls, v):
        """Some agent platforms send '' instead of null when duration is unavailable."""
        if v == "":
            return None
        return v

    @field_validator("outcome", mode="before")
    @classmethod
    def normalise_outcome(cls, v):
        """Map agent-reported outcome aliases to our enum values."""
        _ALIASES = {
            "transfer_to_rep": "price_agreed_transfer",
            "transferred": "price_agreed_transfer",
        }
        if isinstance(v, str):
            return _ALIASES.get(v, v)
        return v


class CallRecord(BaseModel):
    """Individual call record for dashboard list view."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime
    caller_number: Optional[str] = None
    carrier_vat_id: Optional[str] = None
    carrier_name: Optional[str] = None
    load_id: Optional[str] = None
    outcome: CallOutcome
    sentiment: CarrierSentiment
    duration_seconds: Optional[int] = None
    final_rate: Optional[float] = None
    loadboard_rate: Optional[float] = None
    negotiation_rounds: int = 0
    origin_city: Optional[str] = None
    origin_country: Optional[str] = None
    destination_city: Optional[str] = None
    destination_country: Optional[str] = None
    transcript_preview: Optional[str] = None
    recording_url: Optional[str] = None
    call_analysis: Optional[CallAnalysis] = None


class CallMetrics(BaseModel):
    """Aggregated call metrics for dashboard."""

    total_calls: int = 0
    successful_bookings: int = 0
    transfers_to_rep: int = 0
    no_agreement: int = 0
    carrier_ineligible: int = 0
    avg_call_duration_seconds: float = 0.0
    avg_negotiation_rounds: float = 0.0
    total_revenue_booked: float = 0.0
    avg_discount_from_loadboard: float = 0.0
    conversion_rate: float = 0.0
    sentiment_positive: int = 0
    sentiment_neutral: int = 0
    sentiment_negative: int = 0
