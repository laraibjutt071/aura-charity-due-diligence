"""Tests for centralized configuration loading."""
import pytest

from app.core.config import Settings, get_settings


def test_valid_configuration_loads(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("AURA_MODEL", "claude-opus-5")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.anthropic_api_key.get_secret_value() == "sk-ant-test-key"
    assert settings.aura_model == "claude-opus-5"
    assert settings.is_known_model() is True
    get_settings.cache_clear()


def test_missing_api_key_raises_clear_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()

    with pytest.raises(RuntimeError) as exc_info:
        get_settings()

    message = str(exc_info.value)
    assert "ANTHROPIC_API_KEY" in message
    # Never leak a key value into the error, even if one somehow existed.
    assert "sk-ant" not in message
    get_settings.cache_clear()


def test_invalid_temperature_rejected(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("AURA_TEMPERATURE", "5.0")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError):
        get_settings()

    get_settings.cache_clear()


def test_unknown_model_is_soft_warning_not_failure(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("AURA_MODEL", "some-future-claude-model")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.aura_model == "some-future-claude-model"
    assert settings.is_known_model() is False
    get_settings.cache_clear()
