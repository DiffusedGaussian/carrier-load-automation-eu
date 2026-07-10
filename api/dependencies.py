"""
Dependency-injection providers for FastAPI routes.

All service / store instances are created here and injected via ``Depends()``.
Use ``app.dependency_overrides`` in tests to swap implementations.
"""

from functools import lru_cache

from config.settings import get_settings, AppSettings
from api.store import DataStore
from services.carrier_verification.verification_service import CarrierVerificationService
from services.loads.load_service import LoadService
from services.negotiation.negotiation_service import NegotiationService


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def get_app_settings() -> AppSettings:
    """Return the cached application settings."""
    return get_settings()


# ---------------------------------------------------------------------------
# Stores / Services  (singletons, one per process)
# ---------------------------------------------------------------------------

@lru_cache()
def get_data_store() -> DataStore:
    """SQLite-backed call-record store."""
    settings = get_settings()
    return DataStore(db_path=settings.api.database_path)


@lru_cache()
def get_carrier_verification_service() -> CarrierVerificationService:
    """EU carrier-verification service (VIES VAT + licence check)."""
    settings = get_settings()
    return CarrierVerificationService(settings.carrier_verification)


@lru_cache()
def get_load_service() -> LoadService:
    """Load inventory service."""
    return LoadService()


@lru_cache()
def get_negotiation_service() -> NegotiationService:
    """Rate-negotiation service."""
    settings = get_settings()
    return NegotiationService(settings.negotiation)
