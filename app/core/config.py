"""Centralized application configuration.

All configuration is loaded from environment variables (optionally via a
local .env file). No secrets are hardcoded here, and no secret values are
ever included in exceptions or logs raised from this module.
"""
from functools import lru_cache
from typing import Optional

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Verified, currently available Anthropic model IDs (not invented).
# See: shared Anthropic model reference as of 2026.
KNOWN_ANTHROPIC_MODELS = {
    "claude-opus-5",
    "claude-opus-4-8",
    "claude-opus-4-7",
    "claude-opus-4-6",
    "claude-sonnet-5",
    "claude-sonnet-4-6",
    "claude-haiku-4-5",
    "claude-fable-5",
    "claude-fable-5-1",
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Anthropic / Claude ---
    anthropic_api_key: SecretStr = Field(..., alias="ANTHROPIC_API_KEY")
    aura_model: str = Field(default="claude-opus-5", alias="AURA_MODEL")
    aura_max_tokens: int = Field(default=4096, alias="AURA_MAX_TOKENS", gt=0)
    aura_temperature: Optional[float] = Field(default=None, alias="AURA_TEMPERATURE")
    # Bounded timeout for every Claude API call (Phase 12). Previously
    # relied on the Anthropic SDK's own default (10 minutes) - too long to
    # call "bounded" for a synchronous web request; every other external
    # client in this project (ProPublica, NewsAPI.org, MCP) already has an
    # explicit, configurable timeout, so Claude gets one too.
    aura_llm_timeout_seconds: float = Field(default=60.0, alias="AURA_LLM_TIMEOUT_SECONDS", gt=0, le=300)

    # --- Application ---
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # --- ProPublica Nonprofit Explorer (Phase 2) ---
    # Public API, no key required. Timeout only, kept configurable.
    propublica_timeout: float = Field(default=10.0, alias="PROPUBLICA_TIMEOUT", gt=0)

    # --- News search (Phase 5) ---
    # Optional: news investigation degrades to a clean "failed" status (not
    # a startup error) when unset, since it's not required for Phases 1-4.
    news_api_key: Optional[SecretStr] = Field(default=None, alias="NEWS_API_KEY")
    news_timeout: float = Field(default=10.0, alias="NEWS_TIMEOUT", gt=0)
    # Default of 30 matches NewsAPI.org's free "Developer" plan hard limit
    # (articles searchable up to one month old) - see PHASE_5_REPORT.md.
    news_lookback_days: int = Field(default=30, alias="NEWS_LOOKBACK_DAYS", gt=0)

    # --- Agentic investigation loop (Phase 7) ---
    # Hard bound on how many additional investigation actions the loop may
    # take after the initial Evidence Critic assessment. With this default,
    # at most 3 Critic calls occur per investigation (1 initial + 2 retries)
    # - see PHASE_7_REPORT.md "Cost Control".
    aura_max_investigation_retries: int = Field(
        default=2, alias="AURA_MAX_INVESTIGATION_RETRIES", ge=0, le=10
    )

    # --- Observability / LangSmith tracing (Phase 10) ---
    # Entirely optional: AURA must function identically whether or not
    # these are set - see app/observability/ and PHASE_10_REPORT.md.
    # Standard LangChain/LangSmith environment variable names are reused
    # verbatim so this integrates the same way any LangChain/LangGraph
    # project's tracing does, rather than inventing new names.
    langchain_tracing_v2: bool = Field(default=False, alias="LANGCHAIN_TRACING_V2")
    langchain_api_key: Optional[SecretStr] = Field(default=None, alias="LANGCHAIN_API_KEY")
    langchain_project: str = Field(default="aura", alias="LANGCHAIN_PROJECT")
    # Only needed for a self-hosted/dedicated LangSmith deployment; the
    # public LangSmith API is used when unset.
    langchain_endpoint: Optional[str] = Field(default=None, alias="LANGCHAIN_ENDPOINT")

    # --- MCP tool integration (Phase 11) ---
    # Entirely optional: AURA's core investigation must function
    # identically whether or not this is enabled - see app/mcp/ and
    # PHASE_11_REPORT.md. There is no API key here by design - the only
    # MCP server AURA talks to is its own local, bundled server
    # (app/mcp/server.py), launched directly by AURA itself, not a
    # third-party service requiring credentials.
    aura_mcp_enabled: bool = Field(default=False, alias="AURA_MCP_ENABLED")
    aura_mcp_timeout_seconds: float = Field(default=10.0, alias="AURA_MCP_TIMEOUT_SECONDS", gt=0, le=60)
    aura_mcp_max_retries: int = Field(default=1, alias="AURA_MCP_MAX_RETRIES", ge=0, le=3)

    # --- API hardening (Phase 12) ---
    # All optional with production-sane defaults - see app/core/middleware.py.
    aura_max_request_body_bytes: int = Field(
        default=262_144, alias="AURA_MAX_REQUEST_BODY_BYTES", gt=0
    )
    aura_rate_limit_requests: int = Field(default=20, alias="AURA_RATE_LIMIT_REQUESTS", gt=0)
    aura_rate_limit_window_seconds: float = Field(
        default=60.0, alias="AURA_RATE_LIMIT_WINDOW_SECONDS", gt=0
    )

    @field_validator("anthropic_api_key")
    @classmethod
    def validate_api_key_not_empty(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("ANTHROPIC_API_KEY must not be empty")
        return value

    @field_validator("aura_model")
    @classmethod
    def validate_model_id(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("AURA_MODEL must not be empty")
        return value.strip()

    @field_validator("aura_temperature")
    @classmethod
    def validate_temperature(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and not (0.0 <= value <= 1.0):
            raise ValueError("AURA_TEMPERATURE must be between 0.0 and 1.0")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in valid_levels:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(valid_levels)}")
        return normalized

    def is_known_model(self) -> bool:
        """Whether aura_model is one of the models this project has verified.

        A model outside this set is not necessarily invalid (Anthropic ships
        new models over time) - this is a soft warning signal, not a hard
        validation failure.
        """
        return self.aura_model in KNOWN_ANTHROPIC_MODELS


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings.

    Raises a clear, secret-free error if required configuration (the
    Anthropic API key) is missing.
    """
    try:
        return Settings()
    except Exception as exc:  # pydantic ValidationError
        raise RuntimeError(
            "AURA configuration is invalid or incomplete. "
            "Ensure ANTHROPIC_API_KEY is set (see .env.example). "
            f"Details: {_safe_error_message(exc)}"
        ) from exc


def _safe_error_message(exc: Exception) -> str:
    """Render a validation error without ever including field values."""
    lines = []
    errors = getattr(exc, "errors", None)
    if callable(errors):
        for err in errors():
            loc = ".".join(str(part) for part in err.get("loc", ()))
            msg = err.get("msg", "invalid value")
            lines.append(f"{loc}: {msg}")
    return "; ".join(lines) if lines else "invalid configuration"
