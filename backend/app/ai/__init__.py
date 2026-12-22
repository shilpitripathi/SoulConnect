"""AI provider layer (MockAIProvider for dev; GeminiAIProvider for live AI).

All provider-specific logic, context budgeting, system prompts, and privacy
settings (`store=False`) stay isolated inside this package so routes and
services depend only on `AIProvider`.
"""

from app.ai.base import (
    AIConfigurationError,
    AIEmptyResponseError,
    AINotFoundError,
    AIProvider,
    AIProviderError,
    AIRateLimitError,
    AITimeoutError,
    AIResponse,
    ChatMessage,
)
from app.ai.context import (
    DEFAULT_MAX_CHARS,
    DEFAULT_MAX_MESSAGES,
    build_conversation_context,
)
from app.ai.factory import get_ai_provider
from app.ai.gemini_provider import GeminiAIProvider
from app.ai.mock_provider import MockAIProvider
from app.ai.prompts import SOULCONNECT_SYSTEM_INSTRUCTION

__all__ = [
    "AIConfigurationError",
    "AIEmptyResponseError",
    "AINotFoundError",
    "AIProvider",
    "AIProviderError",
    "AIRateLimitError",
    "AITimeoutError",
    "AIResponse",
    "ChatMessage",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_MESSAGES",
    "GeminiAIProvider",
    "MockAIProvider",
    "SOULCONNECT_SYSTEM_INSTRUCTION",
    "build_conversation_context",
    "get_ai_provider",
]
