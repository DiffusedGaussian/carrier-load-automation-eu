"""
Tests for LoadService search and retrieval.
"""

import pytest

from core.domain.load import LoadSearchRequest
from services.loads.load_service import LoadService


@pytest.fixture
def service():
    return LoadService()


# ---------------------------------------------------------------------------
# Search — no filters returns all available
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_search_no_filters_returns_loads(service):
    resp = await service.search_loads(LoadSearchRequest())
    assert resp.success is True
    assert len(resp.loads) > 0
    assert resp.total_found == len(service._loads)


@pytest.mark.asyncio
async def test_all_returned_loads_are_available(service):
    resp = await service.search_loads(LoadSearchRequest())
    assert all(load.is_available for load in resp.loads)


# ---------------------------------------------------------------------------
# Search — by origin country
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_search_by_origin_country(service):
    resp = await service.search_loads(LoadSearchRequest(origin_country="DE"))
    assert resp.success is True
    assert resp.total_found > 0
    assert all(load.origin.country == "DE" for load in resp.loads)


@pytest.mark.asyncio
async def test_search_by_origin_country_case_insensitive(service):
    resp_upper = await service.search_loads(LoadSearchRequest(origin_country="DE"))
    resp_lower = await service.search_loads(LoadSearchRequest(origin_country="de"))
    assert resp_upper.total_found == resp_lower.total_found


@pytest.mark.asyncio
async def test_search_by_origin_country_full_name(service):
    """Country names in English or German resolve to the ISO code."""
    resp_en = await service.search_loads(LoadSearchRequest(origin_country="Germany"))
    resp_de = await service.search_loads(LoadSearchRequest(origin_country="Deutschland"))
    resp_code = await service.search_loads(LoadSearchRequest(origin_country="DE"))
    assert resp_en.total_found == resp_code.total_found
    assert resp_de.total_found == resp_code.total_found


# ---------------------------------------------------------------------------
# Search — by origin city
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_search_by_origin_city(service):
    resp = await service.search_loads(LoadSearchRequest(origin_city="Hamburg"))
    assert resp.success is True
    assert all("hamburg" in load.origin.city.lower() for load in resp.loads)


@pytest.mark.asyncio
async def test_search_by_origin_city_partial_match(service):
    resp = await service.search_loads(LoadSearchRequest(origin_city="ham"))
    assert resp.total_found > 0


# ---------------------------------------------------------------------------
# Search — by equipment type
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_search_by_equipment_curtainsider(service):
    resp = await service.search_loads(LoadSearchRequest(equipment_type="curtainsider"))
    assert resp.total_found > 0
    assert all(load.equipment_type.value == "curtainsider" for load in resp.loads)


@pytest.mark.asyncio
async def test_search_by_equipment_human_readable(service):
    resp = await service.search_loads(LoadSearchRequest(equipment_type="low loader"))
    assert resp.total_found > 0


@pytest.mark.asyncio
async def test_search_by_equipment_reefer(service):
    resp = await service.search_loads(LoadSearchRequest(equipment_type="reefer"))
    assert resp.total_found > 0
    assert all(load.equipment_type.value == "reefer" for load in resp.loads)


# ---------------------------------------------------------------------------
# Search — no results
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_search_no_results(service):
    resp = await service.search_loads(LoadSearchRequest(origin_country="ES"))
    assert resp.success is True
    assert resp.total_found == 0
    assert len(resp.loads) == 0
    assert resp.message is not None


# ---------------------------------------------------------------------------
# Search — max_results limit
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_max_results_respected(service):
    resp = await service.search_loads(LoadSearchRequest(max_results=2))
    assert len(resp.loads) <= 2


@pytest.mark.asyncio
async def test_total_found_reflects_untruncated_count(service):
    resp_limited = await service.search_loads(LoadSearchRequest(max_results=2))
    resp_all = await service.search_loads(LoadSearchRequest(max_results=10))
    assert resp_limited.total_found == resp_all.total_found


# ---------------------------------------------------------------------------
# Get by ID
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_load_by_id(service):
    load = await service.get_load_by_id("LD-001")
    assert load is not None
    assert load.load_id == "LD-001"


@pytest.mark.asyncio
async def test_get_load_by_id_case_insensitive(service):
    load = await service.get_load_by_id("ld-001")
    assert load is not None


@pytest.mark.asyncio
async def test_get_nonexistent_load(service):
    load = await service.get_load_by_id("LD-999")
    assert load is None


# ---------------------------------------------------------------------------
# Booking
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_book_load_marks_unavailable(service):
    success = await service.book_load("LD-001", "DE123456789", 1000.0)
    assert success is True
    load = await service.get_load_by_id("LD-001")
    assert load.is_available is False


@pytest.mark.asyncio
async def test_book_already_booked_load_fails(service):
    await service.book_load("LD-002", "DE111111119", 1100.0)
    success = await service.book_load("LD-002", "PL222222229", 1100.0)
    assert success is False


@pytest.mark.asyncio
async def test_booked_load_excluded_from_search(service):
    await service.book_load("LD-003", "ATU1111119", 980.0)
    resp = await service.search_loads(LoadSearchRequest(origin_country="AT"))
    load_ids = [load.load_id for load in resp.loads]
    assert "LD-003" not in load_ids
