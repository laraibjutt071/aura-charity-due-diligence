"""Tests for Phase 11 MCP configuration (RULE: MCP must be optional).

Mirrors tests/test_observability_config.py's pattern exactly - MCP
requires no credentials, and AURA's core Settings object is fully valid
whether or not MCP is configured at all.
"""
from app.core.config import Settings
from app.mcp.gateway import is_mcp_enabled


def _settings(**overrides) -> Settings:
    defaults = dict(ANTHROPIC_API_KEY="sk-ant-test-key")
    defaults.update(overrides)
    return Settings(**defaults)


def test_mcp_disabled_by_default():
    settings = _settings()
    assert is_mcp_enabled(settings) is False


def test_mcp_enabled_when_flag_set():
    settings = _settings(AURA_MCP_ENABLED=True)
    assert is_mcp_enabled(settings) is True


def test_mcp_default_timeout_is_reasonable():
    settings = _settings()
    assert 0 < settings.aura_mcp_timeout_seconds <= 60


def test_mcp_default_max_retries_is_bounded():
    settings = _settings()
    assert 0 <= settings.aura_mcp_max_retries <= 3


def test_mcp_timeout_rejects_zero_or_negative():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _settings(AURA_MCP_TIMEOUT_SECONDS=0)
    with pytest.raises(ValidationError):
        _settings(AURA_MCP_TIMEOUT_SECONDS=-5)


def test_mcp_timeout_rejects_unreasonably_long_value():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _settings(AURA_MCP_TIMEOUT_SECONDS=3600)


def test_mcp_max_retries_rejects_negative():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _settings(AURA_MCP_MAX_RETRIES=-1)


def test_mcp_max_retries_rejects_unbounded_value():
    """Retries must be bounded (RULE: never allow an infinite retry loop)."""
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _settings(AURA_MCP_MAX_RETRIES=100)


def test_settings_valid_with_no_mcp_configuration_at_all():
    """Confirms RULE: no MCP configuration is required for a normal,
    fully-functional Settings object - core AURA config is untouched."""
    settings = _settings()
    assert settings.anthropic_api_key.get_secret_value() == "sk-ant-test-key"
    assert settings.aura_mcp_enabled is False


def test_mcp_settings_carry_no_credential_field():
    """RULE: AURA's own MCP server needs no API key at all (it is
    launched directly by AURA, not a third-party service) - confirmed by
    there being no such field to even set."""
    settings = _settings()
    assert not hasattr(settings, "aura_mcp_api_key")
