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
app.include_router(health_router)
app.include_router(charities_router)
app.include_router(filings_router)
app.include_router(metrics_router)
app.include_router(news_router)
app.include_router(evidence_assessment_router)
app.include_router(investigate_router)
app.include_router(final_assessment_router)
app.include_router(mcp_router)
