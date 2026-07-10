"""Geographic location model."""

from typing import Optional

from pydantic import BaseModel


class Location(BaseModel):
    """Geographic location for pickup/delivery."""

    city: str
    country: str  # ISO 3166-1 alpha-2 code, e.g. "DE", "AT", "CH"
    postal_code: Optional[str] = None

    @property
    def display_name(self) -> str:
        return f"{self.city} ({self.country})"

    def __str__(self) -> str:
        return self.display_name
