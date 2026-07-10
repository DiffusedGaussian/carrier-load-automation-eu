"""
Load Service — manages the load inventory and search functionality.

Uses in-memory storage with sample data for the POC.
"""

import asyncio
from datetime import datetime, timedelta, UTC
from typing import Optional, List

from fastapi import HTTPException

from core.domain.load import Load, LoadSearchRequest, LoadSearchResponse
from core.domain.location import Location
from core.domain.enums import EquipmentType

# Country names (English, German, and native forms) → ISO 3166-1 alpha-2 codes
COUNTRY_NAMES = {
    "germany": "DE", "deutschland": "DE",
    "austria": "AT", "österreich": "AT", "oesterreich": "AT",
    "switzerland": "CH", "schweiz": "CH", "suisse": "CH", "svizzera": "CH",
    "netherlands": "NL", "niederlande": "NL", "nederland": "NL", "holland": "NL",
    "belgium": "BE", "belgien": "BE", "belgique": "BE", "belgië": "BE",
    "france": "FR", "frankreich": "FR",
    "italy": "IT", "italien": "IT", "italia": "IT",
    "poland": "PL", "polen": "PL", "polska": "PL",
    "czech republic": "CZ", "czechia": "CZ", "tschechien": "CZ", "česko": "CZ",
    "slovakia": "SK", "slowakei": "SK",
    "slovenia": "SI", "slowenien": "SI",
    "hungary": "HU", "ungarn": "HU",
    "denmark": "DK", "dänemark": "DK", "danmark": "DK",
    "spain": "ES", "spanien": "ES", "españa": "ES",
    "luxembourg": "LU", "luxemburg": "LU",
}


def _normalize_country(value: str) -> str:
    """Convert a country name or code to an uppercase ISO alpha-2 code."""
    v = value.strip().lower()
    return COUNTRY_NAMES.get(v, v.upper())


class LoadService:
    """Service for managing and searching loads."""

    def __init__(self) -> None:
        self._loads: dict[str, Load] = {}
        self._book_lock: Optional[asyncio.Lock] = None
        self._initialize_sample_loads()

    # ------------------------------------------------------------------
    # Sample data
    # ------------------------------------------------------------------

    def _initialize_sample_loads(self) -> None:
        """Create sample loads for demonstration — European FTL lanes."""
        sample_loads = [
            Load(
                load_id="LD-001",
                origin=Location(city="Hamburg", country="DE", postal_code="20095"),
                destination=Location(city="München", country="DE", postal_code="80331"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=1, hours=8),
                delivery_datetime=datetime.now(UTC) + timedelta(days=2, hours=14),
                equipment_type=EquipmentType.CURTAINSIDER,
                loadboard_rate=1050.00,
                weight_kg=21000,
                commodity_type="Electronics",
                distance_km=775,
                notes="Dock appointment required",
            ),
            Load(
                load_id="LD-002",
                origin=Location(city="Rotterdam", country="NL", postal_code="3011"),
                destination=Location(city="Berlin", country="DE", postal_code="10115"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=1, hours=6),
                delivery_datetime=datetime.now(UTC) + timedelta(days=2, hours=18),
                equipment_type=EquipmentType.REEFER,
                loadboard_rate=1180.00,
                weight_kg=19500,
                commodity_type="Frozen Foods",
                distance_km=700,
                notes="Temperature: -18°C",
            ),
            Load(
                load_id="LD-003",
                origin=Location(city="Wien", country="AT", postal_code="1010"),
                destination=Location(city="Frankfurt am Main", country="DE", postal_code="60311"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=2, hours=10),
                delivery_datetime=datetime.now(UTC) + timedelta(days=3, hours=16),
                equipment_type=EquipmentType.FLATBED,
                loadboard_rate=980.00,
                weight_kg=23000,
                commodity_type="Steel Beams",
                distance_km=720,
                notes="Tarps required",
            ),
            Load(
                load_id="LD-004",
                origin=Location(city="Warszawa", country="PL", postal_code="00-001"),
                destination=Location(city="Duisburg", country="DE", postal_code="47051"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=1, hours=14),
                delivery_datetime=datetime.now(UTC) + timedelta(days=2, hours=20),
                equipment_type=EquipmentType.CURTAINSIDER,
                loadboard_rate=1250.00,
                weight_kg=14000,
                commodity_type="Consumer Goods",
                distance_km=1100,
                notes="No touch freight",
            ),
            Load(
                load_id="LD-005",
                origin=Location(city="Milano", country="IT", postal_code="20121"),
                destination=Location(city="Hamburg", country="DE", postal_code="20095"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=1, hours=7),
                delivery_datetime=datetime.now(UTC) + timedelta(days=3, hours=12),
                equipment_type=EquipmentType.REEFER,
                loadboard_rate=1650.00,
                weight_kg=20000,
                commodity_type="Produce",
                distance_km=1190,
                notes="Temperature: +2°C, FCFS",
            ),
            Load(
                load_id="LD-006",
                origin=Location(city="München", country="DE", postal_code="80331"),
                destination=Location(city="Wien", country="AT", postal_code="1010"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=2, hours=9),
                delivery_datetime=datetime.now(UTC) + timedelta(days=3, hours=15),
                equipment_type=EquipmentType.CURTAINSIDER,
                loadboard_rate=580.00,
                weight_kg=16000,
                commodity_type="Paper Products",
                distance_km=435,
                notes="Driver assist unload",
            ),
            Load(
                load_id="LD-007",
                origin=Location(city="Zürich", country="CH", postal_code="8001"),
                destination=Location(city="Stuttgart", country="DE", postal_code="70173"),
                pickup_datetime=datetime.now(UTC) + timedelta(hours=12),
                delivery_datetime=datetime.now(UTC) + timedelta(days=1, hours=6),
                equipment_type=EquipmentType.VAN,
                loadboard_rate=420.00,
                weight_kg=2800,
                commodity_type="Event Equipment",
                distance_km=220,
                notes="Urgent - same day pickup bonus. Customs clearance arranged (T1).",
            ),
            Load(
                load_id="LD-008",
                origin=Location(city="Köln", country="DE", postal_code="50667"),
                destination=Location(city="Antwerpen", country="BE", postal_code="2000"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=1, hours=5),
                delivery_datetime=datetime.now(UTC) + timedelta(days=1, hours=12),
                equipment_type=EquipmentType.CURTAINSIDER,
                loadboard_rate=380.00,
                weight_kg=12500,
                commodity_type="Auto Parts",
                distance_km=200,
                notes="Live load/unload",
            ),
            Load(
                load_id="LD-009",
                origin=Location(city="Praha", country="CZ", postal_code="110 00"),
                destination=Location(city="Nürnberg", country="DE", postal_code="90402"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=2, hours=8),
                delivery_datetime=datetime.now(UTC) + timedelta(days=3, hours=10),
                equipment_type=EquipmentType.REEFER,
                loadboard_rate=450.00,
                weight_kg=18000,
                commodity_type="Beverages",
                distance_km=300,
                notes="Temperature: +12°C",
            ),
            Load(
                load_id="LD-010",
                origin=Location(city="Bremerhaven", country="DE", postal_code="27568"),
                destination=Location(city="Praha", country="CZ", postal_code="110 00"),
                pickup_datetime=datetime.now(UTC) + timedelta(days=1, hours=10),
                delivery_datetime=datetime.now(UTC) + timedelta(days=2, hours=8),
                equipment_type=EquipmentType.LOW_LOADER,
                loadboard_rate=980.00,
                weight_kg=24000,
                commodity_type="Machinery",
                distance_km=560,
                notes="Straps and permits arranged",
            ),
        ]

        for load in sample_loads:
            self._loads[load.load_id] = load

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def search_loads(self, request: LoadSearchRequest) -> LoadSearchResponse:
        """Search for available loads matching criteria."""
        matching_loads: list[Load] = []

        for load in self._loads.values():
            if not load.is_available:
                continue

            if request.origin_city:
                if request.origin_city.lower() not in load.origin.city.lower():
                    continue

            if request.origin_country:
                normalized = _normalize_country(request.origin_country)
                if normalized != load.origin.country.upper():
                    continue

            if request.destination_city:
                if request.destination_city.lower() not in load.destination.city.lower():
                    continue

            if request.destination_country:
                normalized = _normalize_country(request.destination_country)
                if normalized != load.destination.country.upper():
                    continue

            if request.equipment_type:
                equip_search = (
                    request.equipment_type.lower()
                    .replace(" ", "_")
                    .replace("-", "_")
                )
                if equip_search not in load.equipment_type.value.lower():
                    continue

            if request.pickup_date:
                try:
                    search_date = datetime.strptime(
                        request.pickup_date, "%Y-%m-%d"
                    ).date()
                    if load.pickup_datetime.date() != search_date:
                        continue
                except ValueError:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Invalid pickup_date format '{request.pickup_date}'. Use YYYY-MM-DD.",
                    )

            matching_loads.append(load)

        matching_loads.sort(key=lambda x: x.pickup_datetime)
        limited_loads = matching_loads[: request.max_results]

        message = None
        if not limited_loads:
            message = "No loads found matching your criteria. Try broadening your search."
        elif len(matching_loads) > request.max_results:
            message = f"Showing {len(limited_loads)} of {len(matching_loads)} matching loads."

        return LoadSearchResponse(
            success=True,
            loads=limited_loads,
            total_found=len(matching_loads),
            message=message,
        )

    async def get_load_by_id(self, load_id: str) -> Optional[Load]:
        """Get a specific load by ID."""
        return self._loads.get(load_id.upper())

    async def book_load(self, load_id: str, carrier_vat_id: str, rate: float) -> bool:
        """Mark a load as booked. Thread-safe: only the first concurrent caller wins."""
        if self._book_lock is None:
            self._book_lock = asyncio.Lock()
        async with self._book_lock:
            load = self._loads.get(load_id.upper())
            if load and load.is_available:
                load.is_available = False
                return True
            return False

    async def get_all_loads(self) -> List[Load]:
        """Get all loads (for dashboard)."""
        return list(self._loads.values())

    async def add_load(self, load: Load) -> Load:
        """Add a new load."""
        self._loads[load.load_id] = load
        return load
