"""
Domain model public API.

Re-exports every model so consumers can write::

    from core.domain import Load, CallOutcome, ...
"""

from core.domain.enums import (
    CallOutcome,
    CarrierAuthorityStatus,
    CarrierSentiment,
    EquipmentType,
    NegotiationStatus,
)
from core.domain.location import Location
from core.domain.load import Load, LoadSearchRequest, LoadSearchResponse
from core.domain.carrier import (
    CarrierInfo,
    CarrierVerificationRequest,
    CarrierVerificationResponse,
)
from core.domain.negotiation import EvaluateOfferRequest, EvaluateOfferResponse
from core.domain.call import (
    CallCompleteWebhook,
    CallMetrics,
    CallRecord,
    ExtractedCallData,
)
from core.domain.dashboard import DashboardData
from core.domain.voice import VoiceWidgetConfig

__all__ = [
    # Enums
    "CallOutcome",
    "CarrierAuthorityStatus",
    "CarrierSentiment",
    "EquipmentType",
    "NegotiationStatus",
    # Location / Load
    "Location",
    "Load",
    "LoadSearchRequest",
    "LoadSearchResponse",
    # Carrier verification
    "CarrierInfo",
    "CarrierVerificationRequest",
    "CarrierVerificationResponse",
    # Negotiation
    "EvaluateOfferRequest",
    "EvaluateOfferResponse",
    # Call
    "CallCompleteWebhook",
    "CallMetrics",
    "CallRecord",
    "ExtractedCallData",
    # Dashboard
    "DashboardData",
    # Voice
    "VoiceWidgetConfig",
]
