"""
Authentication dependencies for FastAPI endpoints.
"""

import hashlib
import hmac
import logging
from typing import Optional

from fastapi import Header, HTTPException

from config.settings import get_settings

logger = logging.getLogger(__name__)


async def verify_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
) -> bool:
    """Verify API key for protected endpoints."""
    settings = get_settings()

    if not settings.api.api_key:
        # Production is guarded at startup by AppSettings validator.
        # In development/staging, warn loudly so it's never overlooked.
        logger.warning(
            "⚠️  API key authentication DISABLED — set API__API_KEY to enable"
        )
        return True

    if not x_api_key or not hmac.compare_digest(x_api_key, settings.api.api_key):
        logger.warning("AUTH FAIL 401 — missing or wrong X-API-Key (got: %s)", x_api_key or "<none>")
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return True


def verify_webhook_signature(
    payload_body: bytes,
    signature_header: Optional[str],
    secret: str,
) -> bool:
    """
    Verify an HMAC-SHA256 webhook signature.

    Args:
        payload_body: Raw request body bytes.
        signature_header: Value of the X-Webhook-Signature header.
        secret: The shared webhook secret.

    Returns:
        True if the signature is valid.

    Raises:
        HTTPException(403) on mismatch.
    """
    if not secret:
        # No secret configured — skip verification (dev only)
        return True

    if not signature_header:
        raise HTTPException(status_code=403, detail="Missing webhook signature")

    expected = hmac.new(
        secret.encode(), payload_body, hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected, signature_header):
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    return True
