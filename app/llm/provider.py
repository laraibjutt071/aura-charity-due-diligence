"""LLM provider abstraction.

The rest of the application (agents, API routes) should depend on this
interface rather than on any specific vendor SDK, so the concrete provider
can evolve without touching call sites.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class LLMResponse:
    """Normalized result of an LLM invocation."""

    text: str
    model: str
    stop_reason: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None


@dataclass
class LLMConfigStatus:
    """Result of a configuration-only check (no network call)."""

    configured: bool
    model: str
    detail: str


@dataclass
class LLMConnectionStatus:
    """Result of a live connectivity check (makes a real API call)."""

    reachable: bool
    model: str
    detail: str


class LLMProvider(ABC):
    """Abstract interface every LLM backend must implement."""

    @abstractmethod
    def invoke(self, prompt: str, *, system: Optional[str] = None) -> LLMResponse:
        """Send a single prompt and return the model's text response."""
        raise NotImplementedError

    @abstractmethod
    def check_configuration(self) -> LLMConfigStatus:
        """Verify the provider is configured correctly. Makes no API call."""
        raise NotImplementedError

    @abstractmethod
    def check_connection(self) -> LLMConnectionStatus:
        """Verify the provider can actually reach the API. Makes a live, minimal-cost API call."""
        raise NotImplementedError
