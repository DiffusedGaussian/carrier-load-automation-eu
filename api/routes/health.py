"""Health check and root info endpoints."""

from datetime import datetime, UTC

from fastapi import APIRouter, Depends

from config.settings import AppSettings
from api.dependencies import get_app_settings

router = APIRouter()


@router.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "timestamp": datetime.now(UTC).isoformat()}


@router.get("/")
async def root(settings: AppSettings = Depends(get_app_settings)):
    """Root endpoint with API info."""
    return {
        "name": "Carrier Load Automation API",
        "version": settings.version,
        "docs": "/docs",
        "health": "/health",
    }
