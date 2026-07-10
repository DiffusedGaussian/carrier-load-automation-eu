"""Domain enumerations for the Carrier Load Automation system."""

from enum import Enum


class EquipmentType(str, Enum):
    """European road-freight equipment types."""

    CURTAINSIDER = "curtainsider"       # Tautliner / Planensattel — EU standard trailer
    BOX = "box"                         # Kofferauflieger
    REEFER = "reefer"                   # Kühlkoffer
    FLATBED = "flatbed"                 # Plateau
    MEGA_TRAILER = "mega_trailer"       # 3m inner height, automotive/volume freight
    LOW_LOADER = "low_loader"           # Tieflader — machinery, oversized
    TANKER = "tanker"
    CONTAINER_CHASSIS = "container_chassis"
    VAN = "van"                         # Sprinter / 7.5t


class CallOutcome(str, Enum):
    LOAD_BOOKED = "load_booked"
    PRICE_AGREED_TRANSFER = "price_agreed_transfer"
    NO_AGREEMENT = "no_agreement"
    CARRIER_NOT_INTERESTED = "carrier_not_interested"
    CARRIER_INELIGIBLE = "carrier_ineligible"
    NO_MATCHING_LOADS = "no_matching_loads"
    CALL_DROPPED = "call_dropped"
    CARRIER_HUNG_UP = "carrier_hung_up"
    MAX_NEGOTIATIONS_REACHED = "max_negotiations_reached"


class CarrierSentiment(str, Enum):
    VERY_POSITIVE = "very_positive"
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    VERY_NEGATIVE = "very_negative"
    FRUSTRATED = "frustrated"
    EAGER = "eager"


class NegotiationStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    COUNTER_OFFERED = "counter_offered"
    MAX_ROUNDS_REACHED = "max_rounds_reached"


class CarrierAuthorityStatus(str, Enum):
    """Operating-authority status of a carrier.

    ACTIVE          — valid VAT registration and active EU Community Licence
    NOT_AUTHORIZED  — VAT ID invalid/unregistered, or no transport licence
    SUSPENDED       — Community Licence suspended or revoked
    INACTIVE        — company registration inactive
    """

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    NOT_AUTHORIZED = "NOT AUTHORIZED"
    SUSPENDED = "SUSPENDED"
