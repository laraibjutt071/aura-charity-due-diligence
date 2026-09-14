"""AURA FastAPI application entrypoint.

Run locally with:
    uvicorn app.main:app --reload
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.charities import router as charities_router
from app.api.routes.evidence_assessment import router as evidence_assessment_router
from app.api.routes.filings import router as filings_router
from app.api.routes.final_assessment import router as final_assessment_router
from app.api.routes.health import router as health_router
from app.api.routes.investigate import router as investigate_router
from app.api.routes.mcp import router as mcp_router
from app.api.routes.metrics import router as metrics_router
from app.api.routes.news import router as news_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import (
    DEFAULT_MAX_BODY_BYTES,
    DEFAULT_RATE_LIMIT_REQUESTS,
    DEFAULT_RATE_LIMIT_WINDOW_SECONDS,
    RateLimitMiddleware,
    RequestLoggingMiddleware,
    RequestSizeLimitMiddleware,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        settings = get_settings()
        configure_logging(settings.log_level)
        logger = get_logger("main")
        logger.info("AURA API starting | env=%s | model=%s", settings.app_env, settings.aura_model)
        if not settings.is_known_model():
            logger.warning(
                "AURA_MODEL '%s' is not in the verified model list.", settings.aura_model
            )
    except RuntimeError as exc:
        configure_logging("INFO")
        logger = get_logger("main")
        logger.error("AURA API starting with invalid configuration: %s", exc)
    yield


app = FastAPI(
    title="AURA API",
    description="AURA - Charity Due Diligence Agent. Phase 8: final verdict & explainability.",
    version="0.8.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

# Phase 12 production hardening. Middleware is configured from Settings
# where available, but must never prevent the app from starting just
# because configuration is incomplete (e.g. ANTHROPIC_API_KEY unset in a
# throwaway/CI environment) - falls back to the same safe defaults
# app/core/middleware.py itself uses.
try:
    _mw_settings = get_settings()
    _max_body_bytes = _mw_settings.aura_max_request_body_bytes
    _rate_limit_requests = _mw_settings.aura_rate_limit_requests
    _rate_limit_window_seconds = _mw_settings.aura_rate_limit_window_seconds
except RuntimeError:
    _max_body_bytes = DEFAULT_MAX_BODY_BYTES
    _rate_limit_requests = DEFAULT_RATE_LIMIT_REQUESTS
    _rate_limit_window_seconds = DEFAULT_RATE_LIMIT_WINDOW_SECONDS

# Order matters: outermost middleware added last runs first. Logging
# wraps everything (including rejections below); size limiting happens
# before rate limiting so an oversized request never counts against a
# client's rate budget.
app.add_middleware(
    RateLimitMiddleware,
    max_requests=_rate_limit_requests,
    window_seconds=_rate_limit_window_seconds,
)
app.add_middleware(RequestSizeLimitMiddleware, max_body_bytes=_max_body_bytes)
app.add_middleware(RequestLoggingMiddleware)

app.include_router(health_router)
app.include_router(charities_router)
app.include_router(filings_router)
app.include_router(metrics_router)
app.include_router(news_router)
app.include_router(evidence_assessment_router)
app.include_router(investigate_router)
app.include_router(final_assessment_router)
app.include_router(mcp_router)
