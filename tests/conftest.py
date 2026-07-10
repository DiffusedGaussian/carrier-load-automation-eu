"""
Shared pytest fixtures for all test modules.
"""

import os
import tempfile

# Test API key – matches docker-compose dev default; never use in production.
# Must be set before importing api.main, which calls get_settings() at module level.
TEST_API_KEY = os.environ.get("TEST_API_KEY", "dev-api-key-12345")
os.environ["API__API_KEY"] = TEST_API_KEY

# Use a writable temp file for SQLite during tests (avoids permission errors in CI).
os.environ["API__DATABASE_PATH"] = os.path.join(tempfile.gettempdir(), "test_calls.db")

# Force mock carrier verification in tests — prevents live HTTP calls to VIES.
os.environ["CARRIER_VERIFICATION__PROVIDER"] = "mock"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from config.settings import get_settings  # noqa: E402

# Clear any previously cached settings/stores so the env vars above take effect.
get_settings.cache_clear()

from api.dependencies import get_data_store, get_load_service, get_negotiation_service  # noqa: E402
get_data_store.cache_clear()

from api.main import app  # noqa: E402


@pytest.fixture
def client():
    """FastAPI TestClient — store and services are reset before each test for isolation."""
    # Clear call records
    get_data_store().clear_all()
    # Reset load inventory (clears any loads marked unavailable by book_load)
    get_load_service.cache_clear()
    # Reset negotiation sessions
    get_negotiation_service.cache_clear()
    return TestClient(app)


@pytest.fixture
def api_key_headers():
    """Standard auth headers for protected endpoints."""
    return {"X-API-Key": TEST_API_KEY}
