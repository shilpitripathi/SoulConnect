"""Factory for obtaining the active AI provider instance from configuration."""

from app.ai.base import AIConfigurationError, AIProvider
from app.ai.gemini_provider import GEMINI_PROVIDER_NAME, GeminiAIProvider
from app.ai.mock_provider import MOCK_PROVIDER_NAME, MockAIProvider
from app.core.config import get_settings


def get_ai_provider() -> AIProvider:
    """Return the configured AI provider (`mock` or `gemini`).

    Defaults to `mock` for safe local development and testing. Set
    `AI_PROVIDER=gemini` along with `GEMINI_API_KEY` and `GEMINI_MODEL` in
    `backend/.env` to enable live Gemini responses.
    """
    settings = get_settings()
    provider_name = settings.ai_provider.strip().lower()

    if provider_name == MOCK_PROVIDER_NAME:
        return MockAIProvider()

    if provider_name == GEMINI_PROVIDER_NAME:
        return GeminiAIProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
        )

    raise AIConfigurationError(
        f"Unsupported AI_PROVIDER '{provider_name}'. Supported values: 'mock', 'gemini'."
    )
