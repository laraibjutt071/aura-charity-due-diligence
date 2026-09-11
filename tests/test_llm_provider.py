"""Tests for the Anthropic LLM provider abstraction.

All tests here mock the Anthropic SDK client - no real API calls are made,
so this suite never consumes API credits.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock

import anthropic
import pytest

from app.core.config import Settings
from app.core.errors import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.llm.anthropic_provider import AnthropicProvider


def make_settings(**overrides) -> Settings:
    defaults = dict(ANTHROPIC_API_KEY="sk-ant-test-key", AURA_MODEL="claude-opus-5")
    defaults.update(overrides)
    return Settings(**defaults)


def fake_message_response(text="Hello from Claude", stop_reason="end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        model="claude-opus-5",
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
    )


def test_provider_initializes_with_configuration():
    provider = AnthropicProvider(make_settings())
    status = provider.check_configuration()
    assert status.configured is True
    assert status.model == "claude-opus-5"


def test_missing_key_fails_configuration():
    with pytest.raises(Exception):
        # SecretStr field is required; empty string is falsy but still a str,
        # so exercise the check_configuration path instead of construction.
        Settings(ANTHROPIC_API_KEY="", AURA_MODEL="claude-opus-5")


def test_invoke_returns_normalized_response(monkeypatch):
    provider = AnthropicProvider(make_settings())
    provider._client = MagicMock()
    provider._client.messages.create.return_value = fake_message_response()

    result = provider.invoke("Say hello")

    assert result.text == "Hello from Claude"
    assert result.model == "claude-opus-5"
    assert result.stop_reason == "end_turn"
    assert result.output_tokens == 5


def test_temperature_omitted_when_not_configured():
    provider = AnthropicProvider(make_settings())
    provider._client = MagicMock()
    provider._client.messages.create.return_value = fake_message_response()

    provider.invoke("Say hello")

    _, kwargs = provider._client.messages.create.call_args
    assert "temperature" not in kwargs


def test_temperature_included_when_configured():
    provider = AnthropicProvider(make_settings(AURA_TEMPERATURE="0.5"))
    provider._client = MagicMock()
    provider._client.messages.create.return_value = fake_message_response()

    provider.invoke("Say hello")

    _, kwargs = provider._client.messages.create.call_args
    assert kwargs["temperature"] == 0.5


@pytest.mark.parametrize(
    "sdk_exception_factory,expected_error",
    [
        (
            lambda: anthropic.AuthenticationError(
                message="bad key", response=MagicMock(status_code=401, headers={}), body=None
            ),
            LLMAuthenticationError,
        ),
        (
            lambda: anthropic.RateLimitError(
                message="rate limited", response=MagicMock(status_code=429, headers={}), body=None
            ),
            LLMRateLimitError,
        ),
    ],
)
def test_anthropic_errors_are_mapped_to_aura_errors(sdk_exception_factory, expected_error):
    provider = AnthropicProvider(make_settings())
    provider._client = MagicMock()
    provider._client.messages.create.side_effect = sdk_exception_factory()

    with pytest.raises(expected_error):
        provider.invoke("Say hello")


def test_connection_error_is_mapped():
    provider = AnthropicProvider(make_settings())
    provider._client = MagicMock()
    provider._client.messages.create.side_effect = anthropic.APIConnectionError(
        message="connection failed", request=MagicMock()
    )

    with pytest.raises(LLMConnectionError):
        provider.invoke("Say hello")


def test_timeout_error_is_mapped():
    provider = AnthropicProvider(make_settings())
    provider._client = MagicMock()
    provider._client.messages.create.side_effect = anthropic.APITimeoutError(
        request=MagicMock()
    )

    with pytest.raises(LLMTimeoutError):
        provider.invoke("Say hello")


def test_check_connection_reports_unreachable_on_error():
    provider = AnthropicProvider(make_settings())
    provider._client = MagicMock()
    provider._client.messages.create.side_effect = anthropic.APIConnectionError(
        message="connection failed", request=MagicMock()
    )

    status = provider.check_connection()

    assert status.reachable is False
