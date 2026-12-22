"""Replaceable AI provider interface, data contracts, and safe error types."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.models.message import MessageRole


class AIProviderError(RuntimeError):
    """Base error raised when an AI provider fails to generate a response.

    Error messages on this hierarchy must stay safe for API boundaries and logs:
    never include API keys, raw SDK response payloads, or user message text.
    """


class AIConfigurationError(AIProviderError):
    """Raised when the selected AI provider is missing required configuration."""


class AIRateLimitError(AIProviderError):
    """Raised when the upstream AI provider rejects a request due to rate limits."""


class AITimeoutError(AIProviderError):
    """Raised when an upstream AI provider request exceeds its timeout."""


class AIEmptyResponseError(AIProviderError):
    """Raised when the AI provider returns no usable text content."""


class AINotFoundError(AIProviderError):
    """Raised when the configured AI model or upstream resource is not found."""


@dataclass(frozen=True)
class ChatMessage:
    """Minimal provider-agnostic message passed to an AI provider."""

    role: MessageRole
    content: str


@dataclass(frozen=True)
class AIResponse:
    """Response returned by any SoulConnect AI provider."""

    content: str
    provider: str
    is_mock: bool = False


class AIProvider(Protocol):
    """Protocol implemented by all AI chat providers (mock or Gemini)."""

    def generate_reply(self, messages: Sequence[ChatMessage]) -> AIResponse:
        """Generate an assistant reply from chronological conversation messages."""
        ...
