"""Carrier verification models (EU VAT / Community Licence)."""

from typing import Optional

from pydantic import BaseModel, Field

from core.domain.enums import CarrierAuthorityStatus


class CarrierInfo(BaseModel):
    """Carrier information from VAT + transport-licence verification."""

    vat_id: str = Field(..., description="EU VAT identification number, e.g. DE143454214")
    country_code: Optional[str] = Field(None, description="ISO country code derived from the VAT ID")
    company_name: Optional[str] = None
    trade_name: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    authority_status: CarrierAuthorityStatus = CarrierAuthorityStatus.NOT_AUTHORIZED
    vat_valid: bool = False
    community_licence_active: bool = False
    licence_suspended_since: Optional[str] = None
    fleet_size: Optional[int] = Field(None, description="Number of vehicles on the licence")
    is_eligible: bool = False
    eligibility_reason: Optional[str] = None


class CarrierVerificationRequest(BaseModel):
    """Request to verify a carrier by VAT ID."""

    vat_id: str = Field(
        ..., description="EU VAT ID with country prefix (e.g., DE143454214 or ATU12345678)"
    )


class CarrierVerificationResponse(BaseModel):
    """Response from carrier verification."""

    success: bool
    carrier: Optional[CarrierInfo] = None
    error: Optional[str] = None
