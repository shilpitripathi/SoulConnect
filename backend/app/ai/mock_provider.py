"""Development-only mock AI provider.

This provider intentionally returns clearly labeled placeholder responses so
local conversation flows can be tested before Gemini API integration. It does
NOT perform real AI inference and must not be represented as a real AI reply.
"""

from collections.abc import Sequence

from app.ai.base import AIResponse, ChatMessage
from app.models.message import MessageRole

MOCK_PROVIDER_NAME = "mock"
MOCK_PREFIX = "[MOCK AI - DEVELOPMENT ONLY]"


class MockAIProvider:
    """Safe placeholder AI provider returning deterministic dev responses."""

    def generate_reply(self, messages: Sequence[ChatMessage]) -> AIResponse:
        """Return a clearly marked development placeholder reply."""
        latest_user_message = ""
        for message in reversed(messages):
            if message.role == MessageRole.USER:
                latest_user_message = message.content
                break

        if latest_user_message:
            preview = (
                latest_user_message
                if len(latest_user_message) <= 120
                else f"{latest_user_message[:117]}..."
            )
            content = (
                f"{MOCK_PREFIX} Thanks for sharing. I received your message: "
                f"\"{preview}\". Real AI responses will be enabled once Gemini "
                "is integrated."
            )
        else:
            content = (
                f"{MOCK_PREFIX} Hello! This is a placeholder development "
                "response. Real AI responses will be enabled once Gemini is "
                "integrated."
            )

        return AIResponse(
            content=content,
            provider=MOCK_PROVIDER_NAME,
            is_mock=True,
        )
