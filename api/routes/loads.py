"""Load search and retrieval endpoints (voice agent tool)."""

import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException

from api.auth import verify_api_key
from api.dependencies import get_load_service
from api.telemetry import set_span_attributes
from core.domain.load import Load, LoadSearchRequest, LoadSearchResponse
from services.loads.load_service import LoadService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/loads", tags=["Loads"])


@router.post("/search", response_model=LoadSearchResponse)
async def search_loads(
    request: LoadSearchRequest,
    service: LoadService = Depends(get_load_service),
    _: bool = Depends(verify_api_key),
):
    """Search for available loads matching carrier's criteria.

    Called by the voice agent as a tool. Requires X-API-Key header.
    """
    logger.info(
        "Load search — origin=%s/%s dest=%s/%s equipment=%s",
        request.origin_city, request.origin_country,
        request.destination_city, request.destination_country,
        request.equipment_type,
    )
    result = await service.search_loads(request)
    set_span_attributes({
        "loads.origin_country": request.origin_country,
        "loads.destination_country": request.destination_country,
        "loads.equipment_type": request.equipment_type,
        "loads.found": result.total_found,
    })
    logger.info("Load search — found %d loads", result.total_found)
    return result


@router.get("/{load_id}", response_model=Load)
async def get_load(
    load_id: str,
    service: LoadService = Depends(get_load_service),
    _: bool = Depends(verify_api_key),
):
    """Get a specific load by ID. Requires X-API-Key header."""
    load = await service.get_load_by_id(load_id)
    if not load:
        raise HTTPException(status_code=404, detail=f"Load {load_id} not found")
    return load


@router.get("", response_model=List[Load])
async def list_loads(
    service: LoadService = Depends(get_load_service),
    _: bool = Depends(verify_api_key),
):
    """List all available loads. Requires X-API-Key header."""
    loads = await service.get_all_loads()
    return [load for load in loads if load.is_available]
