"""Gemini AI provider using the official Google Gen AI Python SDK (`google-genai`)."""

from collections.abc import Sequence
from typing import Any

import httpx
import httpx2
from google import genai
from google.genai import _interactions_errors as interactions_errors
from google.genai import errors as genai_errors

from app.ai.base import (
    AIConfigurationError,
    AIEmptyResponseError,
    AINotFoundError,
    AIProviderError,
    AIRateLimitError,
    AITimeoutError,
    AIResponse,
    ChatMessage,
)
from app.ai.prompts import SOULCONNECT_SYSTEM_INSTRUCTION
from app.core.logging import get_logger
from app.models.message import MessageRole

logger = get_logger(__name__)

GEMINI_PROVIDER_NAME = "gemini"


def _map_status_error(status_code: int | None) -> AIProviderError:
    """Map an HTTP status code from either SDK error hierarchy to a safe error."""
    if status_code == 429:
        return AIRateLimitError("Gemini API rate limit exceeded.")
    if status_code in (408, 504):
        return AITimeoutError("Gemini API request timed out.")
    if status_code in (401, 403):
        return AIConfigurationError(
            "Gemini API authentication or permission failed. Check server configuration."
        )
    if status_code == 404:
        return AINotFoundError(
            "Configured Gemini model or resource was not found. Check server configuration."
        )
    return AIProviderError("Gemini API failed to generate a response.")


def _build_interaction_steps(
    messages: Sequence[ChatMessage],
) -> list[dict[str, Any]]:
    """Convert chronological ChatMessage items into Interactions API step dicts."""
    steps: list[dict[str, Any]] = []
    for message in messages:
        if message.role == MessageRole.USER:
            step_type = "user_input"
        elif message.role == MessageRole.ASSISTANT:
            step_type = "model_output"
        else:
            # System-level guidance is passed separately via `system_instruction`.
            continue

        steps.append(
            {
                "type": step_type,
                "content": [{"type": "text", "text": message.content}],
            }
        )
    return steps


class GeminiAIProvider:
    """AIProvider implementation backed by the Gemini Interactions API.

    Privacy note: every call sets `store=False` so Gemini does not persist
    emotional conversations server-side by default. SoulConnect's PostgreSQL
    database remains the single source of truth for conversation history.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = 30.0,
        system_instruction: str = SOULCONNECT_SYSTEM_INSTRUCTION,
        client: Any | None = None,
    ) -> None:
        cleaned_key = api_key.strip()
        cleaned_model = model.strip()
        if not cleaned_key:
            raise AIConfigurationError("GEMINI_API_KEY is not configured.")
        if not cleaned_model:
            raise AIConfigurationError("GEMINI_MODEL is not configured.")
        if timeout_seconds <= 0:
            raise AIConfigurationError("GEMINI_TIMEOUT_SECONDS must be positive.")

        self._model = cleaned_model
        self._timeout_seconds = timeout_seconds
        self._system_instruction = system_instruction
        self._client = client if client is not None else genai.Client(api_key=cleaned_key)

    def generate_reply(
        self,
        messages: Sequence[ChatMessage],
        *,
        knowledge_context: str | None = None,
    ) -> AIResponse:
        """Send chronological history to Gemini and return a safe AIResponse."""
        steps = _build_interaction_steps(messages)
        if not steps:
            raise AIProviderError("No conversation messages provided to AI provider.")

        effective_instruction = self._system_instruction
        if knowledge_context and knowledge_context.strip():
            effective_instruction = (
                f"{self._system_instruction.rstrip()}\n\n{knowledge_context.strip()}"
            )

        try:
            interaction = self._client.interactions.create(
                model=self._model,
                input=steps,
                system_instruction=effective_instruction,
                store=False,
                timeout=self._timeout_seconds,
            )
        except (
            TimeoutError,
            httpx.TimeoutException,
            httpx2.TimeoutException,
            interactions_errors.APITimeoutError,
        ) as exc:
            logger.warning("Gemini API request timed out.")
            raise AITimeoutError("Gemini API request timed out.") from exc
        except interactions_errors.RateLimitError as exc:
            logger.warning("Gemini API returned error status=429.")
            raise AIRateLimitError("Gemini API rate limit exceeded.") from exc
        except (
            interactions_errors.AuthenticationError,
            interactions_errors.PermissionDeniedError,
        ) as exc:
            logger.warning("Gemini API returned error status=%s.", exc.status_code)
            raise AIConfigurationError(
                "Gemini API authentication or permission failed. Check server configuration."
            ) from exc
        except interactions_errors.NotFoundError as exc:
            logger.warning("Gemini API returned error status=404.")
            raise AINotFoundError(
                "Configured Gemini model or resource was not found. Check server configuration."
            ) from exc
        except interactions_errors.APIStatusError as exc:
            status_code = getattr(exc, "status_code", None)
            logger.warning("Gemini API returned error status=%s.", status_code)
            raise _map_status_error(status_code) from exc
        except interactions_errors.APIError as exc:
            logger.warning(
                "Gemini API connection or client error (%s).", type(exc).__name__
            )
            raise AIProviderError("Gemini API failed to generate a response.") from exc
        except genai_errors.APIError as exc:
            status_code = getattr(exc, "code", None)
            logger.warning("Gemini API returned error status=%s.", status_code)
            raise _map_status_error(status_code) from exc
        except Exception as exc:
            # Never log raw exception strings that might contain request/secret metadata.
            logger.warning("Unexpected Gemini provider error (%s).", type(exc).__name__)
            raise AIProviderError("Gemini API failed to generate a response.") from exc

        output_text = getattr(interaction, "output_text", None)
        if not isinstance(output_text, str) or not output_text.strip():
            logger.warning("Gemini API returned an empty response.")
            raise AIEmptyResponseError("Gemini API returned an empty response.")

        return AIResponse(
            content=output_text.strip(),
            provider=GEMINI_PROVIDER_NAME,
            is_mock=False,
        )
