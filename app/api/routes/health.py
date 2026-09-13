"""Health check routes.

GET /health                - basic liveness check, no external calls.
GET /health/llm            - Claude configuration check by default; pass
                              ?live=true to perform a real (token-consuming)
                              API call that verifies actual connectivity.
GET /health/observability  - whether LangSmith tracing is configured
                              (Phase 10) - never exposes the API key.
GET /health/mcp            - whether MCP tool integration is enabled
                              (Phase 11), and which tools are approved -
                              never exposes any server/transport detail.
"""
from fastapi import APIRouter, Query

from app.core.config import get_settings
from app.core.logging import get_logger
from app.llm.anthropic_provider import AnthropicProvider
from app.mcp.gateway import is_mcp_enabled
from app.mcp.registry import list_public_tool_metadata
from app.mcp.schemas import MCPHealthStatus
from app.observability import ObservabilityStatus, get_observability_status
from app.schemas.common import HealthResponse, LLMHealthResponse

router = APIRouter(tags=["health"])
logger = get_logger("api.health")


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="aura-api")


@router.get("/health/observability", response_model=ObservabilityStatus)
async def health_observability() -> ObservabilityStatus:
    """Report whether LangSmith tracing is enabled - never the key itself.

    Never raises even if core configuration (ANTHROPIC_API_KEY) is
    missing - observability status is independent of that.
    """
    try:
        return get_observability_status()
    except RuntimeError:
        return ObservabilityStatus(enabled=False, project="aura", reason="configuration_unavailable")


@router.get("/health/mcp", response_model=MCPHealthStatus)
async def health_mcp() -> MCPHealthStatus:
    """Report whether MCP tool integration is enabled and which tools
    are approved - never a server URL, transport detail, or credential
    (there is none: the only MCP server AURA talks to is its own local,
    bundled server). Never raises even if core configuration is missing.
    """
    try:
        enabled = is_mcp_enabled()
    except RuntimeError:
        enabled = False
    return MCPHealthStatus(
        enabled=enabled,
        tools=[dict(t) for t in list_public_tool_metadata()],
    )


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
