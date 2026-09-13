"""Phase 10 observability configuration and status.

Centralizes every read of the `LANGCHAIN_*` settings (see
`app/core/config.py`) so nothing else in the project has to know how
"is tracing enabled" is decided. Never exposes the actual API key value -
`ObservabilityStatus` is safe to log, return from an API endpoint, or
show in the Streamlit UI as-is.
"""
from typing import Optional

from pydantic import BaseModel

from app.core.config import Settings, get_settings


class ObservabilityStatus(BaseModel):
    """Safe-to-expose summary of the current observability configuration.

    Never includes the API key or endpoint credential - only whether
    tracing is enabled, the project name it would trace to, and (when
    disabled) a short, non-sensitive reason why.
    """

    enabled: bool
    project: str
    reason: Optional[str] = None


def is_tracing_enabled(settings: Optional[Settings] = None) -> bool:
    """Whether AURA should attempt to send traces to LangSmith.

    Requires BOTH an explicit opt-in (`LANGCHAIN_TRACING_V2=true`) and a
    configured API key - tracing is never attempted "by default" just
    because the langsmith package happens to be installed (it is, as a
    transitive dependency of langgraph).
    """
    settings = settings or get_settings()
    if not settings.langchain_tracing_v2 or not settings.langchain_api_key:
        return False
    return bool(settings.langchain_api_key.get_secret_value().strip())


def get_observability_status(settings: Optional[Settings] = None) -> ObservabilityStatus:
    """Build the safe, inspectable observability status for this process."""
    settings = settings or get_settings()

    if not settings.langchain_tracing_v2:
        return ObservabilityStatus(enabled=False, project=settings.langchain_project, reason="tracing_disabled")
    if not settings.langchain_api_key:
        return ObservabilityStatus(enabled=False, project=settings.langchain_project, reason="missing_api_key")
    if not settings.langchain_api_key.get_secret_value().strip():
        return ObservabilityStatus(enabled=False, project=settings.langchain_project, reason="missing_api_key")

    return ObservabilityStatus(enabled=True, project=settings.langchain_project, reason=None)
