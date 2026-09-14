"""Anthropic Claude implementation of the LLMProvider interface."""
from typing import Optional

import anthropic

from app.core.config import Settings
from app.core.errors import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.core.logging import get_logger
from app.llm.provider import (
    LLMConfigStatus,
    LLMConnectionStatus,
    LLMProvider,
    LLMResponse,
)

logger = get_logger("llm.anthropic")


class AnthropicProvider(LLMProvider):
    """Talks to Claude via the official Anthropic Python SDK.

    Credentials are read once from Settings (never hardcoded, never logged).
    """

    def __init__(self, settings: Settings):
        self._settings = settings
        self._model = settings.aura_model
        self._max_tokens = settings.aura_max_tokens
        self._temperature = settings.aura_temperature
        self._client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value(),
            timeout=settings.aura_llm_timeout_seconds,
        )

    def invoke(self, prompt: str, *, system: Optional[str] = None) -> LLMResponse:
        request_kwargs: dict = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            request_kwargs["system"] = system
        # Current-generation models (e.g. claude-opus-5) run adaptive extended
        # thinking by default, which rejects custom sampling temperature.
        # Only send it if the operator explicitly configured one.
        if self._temperature is not None:
            request_kwargs["temperature"] = self._temperature

        logger.info("Invoking Claude model=%s max_tokens=%s", self._model, self._max_tokens)
        try:
            response = self._client.messages.create(**request_kwargs)
        except anthropic.AuthenticationError as exc:
            logger.error("Anthropic authentication failed")
            raise LLMAuthenticationError(log_detail=str(exc)) from exc
        except anthropic.RateLimitError as exc:
            logger.error("Anthropic rate limit exceeded")
            raise LLMRateLimitError(log_detail=str(exc)) from exc
        except anthropic.APITimeoutError as exc:
            logger.error("Anthropic request timed out")
            raise LLMTimeoutError(log_detail=str(exc)) from exc
        except anthropic.APIConnectionError as exc:
            logger.error("Anthropic connection error")
            raise LLMConnectionError(log_detail=str(exc)) from exc
        except anthropic.APIStatusError as exc:
            logger.error("Anthropic API error status=%s", exc.status_code)
            raise LLMProviderError(
                user_message=f"Claude API error (status {exc.status_code}).",
                log_detail=str(exc),
            ) from exc

        text = "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
        )
        return LLMResponse(
            text=text,
            model=response.model,
            stop_reason=response.stop_reason,
            input_tokens=response.usage.input_tokens if response.usage else None,
            output_tokens=response.usage.output_tokens if response.usage else None,
        )

    def check_configuration(self) -> LLMConfigStatus:
        """Cheap, no-network check that credentials and model are set."""
        has_key = bool(self._settings.anthropic_api_key.get_secret_value())
        if not has_key:
            return LLMConfigStatus(
                configured=False, model=self._model, detail="ANTHROPIC_API_KEY is not set."
            )
        detail = f"Configured with model '{self._model}'."
        if not self._settings.is_known_model():
            detail += " Warning: model is not in the list of verified known models."
        return LLMConfigStatus(configured=True, model=self._model, detail=detail)

    def check_connection(self) -> LLMConnectionStatus:
        """Live check: makes a minimal real API call. Costs a small number of tokens."""
        try:
            self._client.messages.create(
                model=self._model,
                max_tokens=8,
                messages=[{"role": "user", "content": "Reply with OK."}],
            )
        except anthropic.AuthenticationError:
            return LLMConnectionStatus(
                reachable=False, model=self._model, detail="Authentication failed."
            )
        except anthropic.APIConnectionError:
            return LLMConnectionStatus(
                reachable=False, model=self._model, detail="Connection error."
            )
        except anthropic.APIStatusError as exc:
            return LLMConnectionStatus(
                reachable=False,
                model=self._model,
                detail=f"API error (status {exc.status_code}).",
            )
        return LLMConnectionStatus(
            reachable=True, model=self._model, detail="Claude API reachable."
        )
