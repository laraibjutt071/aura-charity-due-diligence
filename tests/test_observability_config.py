"""Tests for Phase 10 observability configuration.

RULE 1: LangSmith must be optional. These tests prove AURA's own
`is_tracing_enabled()`/`get_observability_status()` never require
LangSmith credentials to exist, and never leak the API key value.
"""
from app.core.config import Settings
from app.observability.config import get_observability_status, is_tracing_enabled


def _settings(**overrides) -> Settings:
    defaults = dict(ANTHROPIC_API_KEY="sk-ant-test-key")
    defaults.update(overrides)
    return Settings(**defaults)


def test_tracing_disabled_by_default():
    settings = _settings()
    assert is_tracing_enabled(settings) is False


def test_tracing_disabled_without_api_key_even_if_flag_true():
    settings = _settings(LANGCHAIN_TRACING_V2=True)
    assert is_tracing_enabled(settings) is False


def test_tracing_disabled_with_key_but_flag_false():
    settings = _settings(LANGCHAIN_TRACING_V2=False, LANGCHAIN_API_KEY="lsv2_pt_fake")
    assert is_tracing_enabled(settings) is False


def test_tracing_enabled_with_both_flag_and_key():
    settings = _settings(LANGCHAIN_TRACING_V2=True, LANGCHAIN_API_KEY="lsv2_pt_fake")
    assert is_tracing_enabled(settings) is True


def test_status_disabled_reports_tracing_disabled_reason():
    settings = _settings()
    status = get_observability_status(settings)
    assert status.enabled is False
    assert status.reason == "tracing_disabled"


def test_status_disabled_reports_missing_api_key_reason():
    settings = _settings(LANGCHAIN_TRACING_V2=True)
    status = get_observability_status(settings)
    assert status.enabled is False
    assert status.reason == "missing_api_key"


def test_status_enabled_has_no_reason():
    settings = _settings(LANGCHAIN_TRACING_V2=True, LANGCHAIN_API_KEY="lsv2_pt_fake")
    status = get_observability_status(settings)
    assert status.enabled is True
    assert status.reason is None


def test_status_reports_configured_project_name():
    settings = _settings(LANGCHAIN_TRACING_V2=True, LANGCHAIN_API_KEY="lsv2_pt_fake", LANGCHAIN_PROJECT="my-project")
    status = get_observability_status(settings)
    assert status.project == "my-project"


def test_status_default_project_name_is_aura():
    settings = _settings()
    status = get_observability_status(settings)
    assert status.project == "aura"


def test_status_never_exposes_the_api_key():
    settings = _settings(LANGCHAIN_TRACING_V2=True, LANGCHAIN_API_KEY="lsv2_pt_super_secret_value")
    status = get_observability_status(settings)
    serialized = status.model_dump_json()
    assert "lsv2_pt_super_secret_value" not in serialized


def test_empty_api_key_string_is_treated_as_unconfigured():
    settings = _settings(LANGCHAIN_TRACING_V2=True, LANGCHAIN_API_KEY="   ")
    assert is_tracing_enabled(settings) is False
    status = get_observability_status(settings)
    assert status.reason == "missing_api_key"


def test_settings_still_requires_only_anthropic_key_for_core_function():
    """Confirms RULE 1: no LangSmith configuration is required at all for
    a normal, fully-functional Settings object."""
    settings = _settings()
    assert settings.anthropic_api_key.get_secret_value() == "sk-ant-test-key"
    assert settings.langchain_api_key is None
