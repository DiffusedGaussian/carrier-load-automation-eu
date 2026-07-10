"""Load models — freight loads and search request/response."""

from datetime import datetime
from typing import Optional, List
import uuid

from pydantic import BaseModel, Field

from core.domain.enums import EquipmentType
from core.domain.location import Location


class Load(BaseModel):
    """Freight load available for booking."""

    load_id: str = Field(default_factory=lambda: f"LD-{str(uuid.uuid4())[:6].upper()}")
    origin: Location
    destination: Location
    pickup_datetime: datetime
    delivery_datetime: datetime
    equipment_type: EquipmentType
    loadboard_rate: float = Field(ge=0, description="Listed rate in EUR")
    weight_kg: Optional[int] = Field(None, ge=0, description="Weight in kilograms")
    commodity_type: Optional[str] = None
    num_of_pieces: Optional[int] = Field(None, ge=0)
    distance_km: Optional[int] = Field(None, ge=0)
    dimensions: Optional[str] = None
    notes: Optional[str] = None
    is_available: bool = True

    @property
    def route_description(self) -> str:
        return f"{self.origin.display_name} → {self.destination.display_name}"

    @property
    def rate_per_km(self) -> Optional[float]:
        if self.distance_km and self.distance_km > 0:
            return round(self.loadboard_rate / self.distance_km, 2)
        return None

    def to_pitch_text(self) -> str:
        """Generate a pitch description for the AI agent to read."""
        lines = [
            f"Load ID {self.load_id}",
            f"Route from {self.origin.display_name} to {self.destination.display_name}",
            f"{self.distance_km} kilometers" if self.distance_km else None,
            f"Equipment needed: {self.equipment_type.value.replace('_', ' ')}",
            f"Pickup on {self.pickup_datetime.strftime('%B %d at %H:%M')}",
            f"Delivery by {self.delivery_datetime.strftime('%B %d at %H:%M')}",
            f"Rate is {self.loadboard_rate:,.0f} euros",
            f"Weight: {self.weight_kg:,} kilograms" if self.weight_kg else None,
            f"Commodity: {self.commodity_type}" if self.commodity_type else None,
            f"Note: {self.notes}" if self.notes else None,
        ]
        return ". ".join([part for part in lines if part])


class LoadSearchRequest(BaseModel):
    """Request to search for available loads."""

    origin_city: Optional[str] = None
    origin_country: Optional[str] = None
    destination_city: Optional[str] = None
    destination_country: Optional[str] = None
    equipment_type: Optional[str] = None
    pickup_date: Optional[str] = None
    max_results: int = Field(default=5, ge=1, le=10)


class LoadSearchResponse(BaseModel):
    """Response from load search."""

    success: bool
    loads: List[Load] = Field(default_factory=list)
    total_found: int = 0
    message: Optional[str] = None
