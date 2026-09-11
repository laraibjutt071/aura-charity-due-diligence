"""Health check routes.

GET /health       - basic liveness check, no external calls.
GET /health/llm    - Claude configuration check by default; pass
                     ?live=true to perform a real (token-consuming) API
                     call that verifies actual connectivity.
"""
from fastapi import APIRouter, Query

from app.core.config import get_settings
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.schemas.common import HealthResponse, LLMHealthResponse

router = APIRouter(tags=["health"])
logger = get_logger("api.health")


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="aura-api")


@router.get("/health/llm", response_model=LLMHealthResponse)
async def health_llm(
    live: bool = Query(
        default=False,
        description="If true, makes a real (token-consuming) call to verify live connectivity.",
    ),
) -> LLMHealthResponse:
    try:
        settings = get_settings()
    except RuntimeError as exc:
        logger.warning("LLM health check: configuration unavailable")
        return LLMHealthResponse(
            configured=False,
            model="unknown",
            detail="AURA configuration is missing or invalid (ANTHROPIC_API_KEY not set).",
        )

    provider = AnthropicProvider(settings)
    config_status = provider.check_configuration()

    live_check: bool | None = None
    live_detail: str | None = None
    if live:
        connection_status = provider.check_connection()
        live_check = connection_status.reachable
        live_detail = connection_status.detail

    return LLMHealthResponse(
        configured=config_status.configured,
        model=config_status.model,
        detail=config_status.detail,
        live_check=live_check,
        live_detail=live_detail,
    )
