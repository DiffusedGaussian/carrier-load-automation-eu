"""
Carrier Load Automation API - FastAPI Application

Thin orchestrator: creates the app, registers middleware and routers.
All endpoint logic lives in ``api/routes/``.
"""

import contextvars
import logging
import uuid
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware
import uvicorn

from config.settings import get_settings
from api.routes import health, carriers, loads, negotiation, voice, webhook, dashboard, analysis, calls
from api.routes.dashboard import seed_realistic_calls
from api.dependencies import get_data_store, get_carrier_verification_service
from api.telemetry import setup_telemetry

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DASHBOARD_PATH = _PROJECT_ROOT / "dashboard"


# ── Request ID middleware ───────────────────────────────────────────────────

class RequestIDMiddleware(BaseHTTPMiddleware):
    """Propagate or generate X-Request-ID for log correlation."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        logger.debug("REQUEST %s %s", request.method, request.url.path)
        with _request_id_ctx(request_id):
            response = await call_next(request)
        if response.status_code >= 400:
            logger.warning(
                "HTTP %d — %s %s",
                response.status_code, request.method, request.url.path,
            )
        response.headers["X-Request-ID"] = request_id
        return response


_request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)


def _request_id_ctx(request_id: str):
    """Context manager that sets the request ID for the current task."""
    import contextlib

    @contextlib.contextmanager
    def _ctx():
        token = _request_id_var.set(request_id)
        try:
            yield
        finally:
            _request_id_var.reset(token)

    return _ctx()


# ── Lifespan ───────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan management."""
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.monitoring.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("Carrier Load Automation API starting...")
    logger.info("Environment: %s", settings.environment.value)
    logger.info(
        "Carrier verification provider: %s",
        settings.carrier_verification.provider,
    )

    store = get_data_store()
    all_calls = store.get_all_calls()
    real_calls = [c for c in all_calls if c.caller_number is not None]
    if not real_calls:
        # No real calls yet — wipe any stale seed data and lay down fresh examples
        store.clear_all()
        n = seed_realistic_calls(store)
        logger.info("Auto-seeded %d placeholder calls (no real calls in store)", n)
    else:
        logger.info("Store has %d real calls — skipping seed", len(real_calls))

    yield

    await get_carrier_verification_service().close()
    logger.info("Shutting down...")


# ── App factory ────────────────────────────────────────────────────────────

settings = get_settings()

app = FastAPI(
    title="Carrier Load Automation API",
    description="API for AI voice agent carrier load sales automation",
    version=settings.version,
    lifespan=lifespan,
)

app.add_middleware(RequestIDMiddleware)

# OpenTelemetry — traces to OTLP, metrics to Prometheus (both opt-in via env)
setup_telemetry(app, settings)

if settings.monitoring.prometheus_enabled:
    from fastapi.responses import Response
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics():
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

# CORS — uses allowed_origins from settings
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.api.allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static / dashboard ────────────────────────────────────────────────────

app.mount("/static", StaticFiles(directory=str(_DASHBOARD_PATH)), name="static")


@app.get("/dashboard", include_in_schema=False)
async def serve_dashboard():
    return FileResponse(str(_DASHBOARD_PATH / "index.html"))


# ── Validation error logging ──────────────────────────────────────────────

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """Log 422 validation errors with the offending body so issues are diagnosable."""
    try:
        body = await request.body()
        body_text = body.decode("utf-8", errors="replace")
    except Exception:
        body_text = "<unreadable>"
    logger.warning(
        "422 VALIDATION ERROR — %s %s\nBody: %s\nErrors: %s",
        request.method,
        request.url.path,
        body_text,
        exc.errors(),
    )
    return JSONResponse(status_code=422, content={"detail": exc.errors()})


# ── Register routers ──────────────────────────────────────────────────────

app.include_router(health.router)
app.include_router(carriers.router)
app.include_router(loads.router)
app.include_router(negotiation.router)
app.include_router(voice.router)
app.include_router(webhook.router)
app.include_router(analysis.router)
app.include_router(calls.router)
app.include_router(dashboard.router)


# ── Entry point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "api.main:app",
        host=settings.api.host,
        port=settings.api.port,
        reload=settings.is_development,
    )
