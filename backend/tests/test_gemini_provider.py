"""Comprehensive unit and API tests for GeminiAIProvider using mocked SDK clients.

No real API key or network calls are required.
"""

from collections.abc import Generator
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from google.genai import _interactions_errors as interactions_errors
from google.genai import errors as genai_errors
from sqlalchemy.orm import Session

from app.ai import (
    AIConfigurationError,
    AIEmptyResponseError,
    AINotFoundError,
    AIProviderError,
    AIRateLimitError,
    AITimeoutError,
    ChatMessage,
    GeminiAIProvider,
    MockAIProvider,
    SOULCONNECT_SYSTEM_INSTRUCTION,
    get_ai_provider,
)
from app.api.deps import get_ai_provider_dep, get_authenticated_user, get_db
from app.core.config import get_settings
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.main import create_app
from app.models import MessageRole
from app.schemas import UserCreate
from app.services import user_service

FAKE_SECRET_KEY = "AIza-SUPER-SECRET-TEST-KEY-DO-NOT-LEAK"


def _make_mock_client(
    *,
    output_text: str | None = "I hear you. That sounds really heavy.",
    side_effect: Exception | None = None,
) -> MagicMock:
    """Build a lightweight mock matching `genai.Client.interactions.create`."""
    client = MagicMock()
    if side_effect is not None:
        client.interactions.create.side_effect = side_effect
    else:
        client.interactions.create.return_value = SimpleNamespace(
            output_text=output_text
        )
    return client


def _make_api_error(code: int, message: str) -> genai_errors.APIError:
    """Create a real `google.genai.errors.APIError` instance without HTTP calls."""
    return genai_errors.APIError(code, {"error": {"message": message}})


def _make_httpx2_response(status_code: int) -> httpx2.Response:
    """Build a minimal `httpx2.Response` for real Interactions API exception classes."""
    request = httpx2.Request("POST", "https://example.invalid/interactions")
    return httpx2.Response(status_code=status_code, request=request)


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Provide a transactional SQLAlchemy Session rolled back after each test."""
    if check_database_connection() != "connected":
        pytest.skip("PostgreSQL database is not reachable in this environment.")

    engine = get_engine()
    connection = engine.connect()
    outer_transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")

    try:
        yield session
    finally:
        session.close()
        outer_transaction.rollback()
        connection.close()
        dispose_engine()


def test_system_instruction_defines_soulconnect_persona_and_boundaries() -> None:
    """Verify required empathetic companion and safety rules are present."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()
    assert "non-romantic" in prompt
    assert "without judging" in prompt
    assert "generic motivational" in prompt
    assert "simply wants to be heard" in prompt
    assert "follow-up questions" in prompt
    assert "never claim to be human" in prompt
    assert "therapist" in prompt
    assert "diagnose" in prompt
    assert "crisis" in prompt or "helpline" in prompt


def test_gemini_provider_sends_chronological_history_and_privacy_flag() -> None:
    """History is ordered oldest->newest, store=False is enforced, is_mock=False."""
    mock_client = _make_mock_client(output_text="  It makes sense you feel that way.  ")
    provider = GeminiAIProvider(
        api_key=FAKE_SECRET_KEY,
        model="configured-test-model",
        timeout_seconds=15.0,
        client=mock_client,
    )

    history = [
        ChatMessage(role=MessageRole.SYSTEM, content="ignored internal note"),
        ChatMessage(role=MessageRole.USER, content="First message"),
        ChatMessage(role=MessageRole.ASSISTANT, content="First reply"),
        ChatMessage(role=MessageRole.USER, content="Second message"),
    ]
    response = provider.generate_reply(history)

    assert response.provider == "gemini"
    assert response.is_mock is False
    assert response.content == "It makes sense you feel that way."

    mock_client.interactions.create.assert_called_once_with(
        model="configured-test-model",
        input=[
            {"type": "user_input", "content": [{"type": "text", "text": "First message"}]},
            {"type": "model_output", "content": [{"type": "text", "text": "First reply"}]},
            {"type": "user_input", "content": [{"type": "text", "text": "Second message"}]},
        ],
        system_instruction=SOULCONNECT_SYSTEM_INSTRUCTION,
        store=False,
        timeout=15.0,
    )


def test_gemini_provider_requires_configuration_and_messages() -> None:
    """Missing key, missing model, bad timeout, or empty input fail cleanly."""
    with pytest.raises(AIConfigurationError):
        GeminiAIProvider(api_key="", model="test-model", client=_make_mock_client())
    with pytest.raises(AIConfigurationError):
        GeminiAIProvider(api_key=FAKE_SECRET_KEY, model="  ", client=_make_mock_client())
    with pytest.raises(AIConfigurationError):
        GeminiAIProvider(
            api_key=FAKE_SECRET_KEY,
            model="test-model",
            timeout_seconds=0,
            client=_make_mock_client(),
        )

    provider = GeminiAIProvider(
        api_key=FAKE_SECRET_KEY,
        model="test-model",
        client=_make_mock_client(),
    )
    with pytest.raises(AIProviderError):
        provider.generate_reply([])


@pytest.mark.parametrize("empty_output", [None, "", "   \n\t  "])
def test_gemini_provider_rejects_empty_responses(empty_output: str | None) -> None:
    """Empty or whitespace-only Gemini output raises AIEmptyResponseError."""
    provider = GeminiAIProvider(
        api_key=FAKE_SECRET_KEY,
        model="test-model",
        client=_make_mock_client(output_text=empty_output),
    )
    with pytest.raises(AIEmptyResponseError):
        provider.generate_reply([ChatMessage(role=MessageRole.USER, content="Hello")])


def test_gemini_provider_handles_rate_limit_timeout_and_hides_secrets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """SDK errors map to safe typed exceptions without leaking keys or internal details."""
    history = [ChatMessage(role=MessageRole.USER, content="Private user thought")]

    # Rate limit (429)
    p_rate = GeminiAIProvider(
        api_key=FAKE_SECRET_KEY,
        model="test-model",
        client=_make_mock_client(
            side_effect=_make_api_error(429, f"Quota hit for {FAKE_SECRET_KEY}")
        ),
    )
    with pytest.raises(AIRateLimitError) as rate_exc:
        p_rate.generate_reply(history)
    assert FAKE_SECRET_KEY not in str(rate_exc.value)

    # Timeouts (Python TimeoutError, httpx timeout, APIError 504/408)
    for err in [
        TimeoutError(f"timed out with {FAKE_SECRET_KEY}"),
        httpx.ReadTimeout(f"timeout {FAKE_SECRET_KEY}"),
        _make_api_error(504, f"deadline {FAKE_SECRET_KEY}"),
        _make_api_error(408, f"request timeout {FAKE_SECRET_KEY}"),
    ]:
        p_timeout = GeminiAIProvider(
            api_key=FAKE_SECRET_KEY,
            model="test-model",
            client=_make_mock_client(side_effect=err),
        )
        with pytest.raises(AITimeoutError) as timeout_exc:
            p_timeout.generate_reply(history)
        assert FAKE_SECRET_KEY not in str(timeout_exc.value)

    # Auth error (401/403)
    for code in (401, 403):
        p_auth = GeminiAIProvider(
            api_key=FAKE_SECRET_KEY,
            model="test-model",
            client=_make_mock_client(
                side_effect=_make_api_error(code, f"Bad key {FAKE_SECRET_KEY}")
            ),
        )
        with pytest.raises(AIConfigurationError) as auth_exc:
            p_auth.generate_reply(history)
        assert FAKE_SECRET_KEY not in str(auth_exc.value)

    # Generic APIError (500) & unexpected error
    p_internal = GeminiAIProvider(
        api_key=FAKE_SECRET_KEY,
        model="test-model",
        client=_make_mock_client(
            side_effect=RuntimeError(f"internal trace {FAKE_SECRET_KEY}")
        ),
    )
    with pytest.raises(AIProviderError) as internal_exc:
        p_internal.generate_reply(history)
    assert FAKE_SECRET_KEY not in str(internal_exc.value)
    assert "internal trace" not in str(internal_exc.value)

    # Logs must never contain secret key or user message text
    assert FAKE_SECRET_KEY not in caplog.text
    assert "Private user thought" not in caplog.text


def test_gemini_provider_maps_real_interactions_sdk_exceptions(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Actual google-genai Interactions API exceptions map to exact safe error types."""
    history = [ChatMessage(role=MessageRole.USER, content="Private user message")]
    fake_request = httpx2.Request("POST", "https://example.invalid/interactions")

    cases: list[tuple[Exception, type[AIProviderError]]] = [
        # 429 rate limit
        (
            interactions_errors.RateLimitError(
                f"Quota exceeded {FAKE_SECRET_KEY}",
                response=_make_httpx2_response(429),
                body={"error": {"message": FAKE_SECRET_KEY}},
            ),
            AIRateLimitError,
        ),
        # Timeouts: APITimeoutError, httpx2.ReadTimeout, APIStatusError 408/504
        (
            interactions_errors.APITimeoutError(request=fake_request),
            AITimeoutError,
        ),
        (
            httpx2.ReadTimeout(f"read timeout {FAKE_SECRET_KEY}"),
            AITimeoutError,
        ),
        (
            interactions_errors.APIStatusError(
                f"timeout {FAKE_SECRET_KEY}",
                response=_make_httpx2_response(408),
                body=None,
            ),
            AITimeoutError,
        ),
        (
            interactions_errors.APIStatusError(
                f"gateway timeout {FAKE_SECRET_KEY}",
                response=_make_httpx2_response(504),
                body=None,
            ),
            AITimeoutError,
        ),
        # 401/403 authentication or permission failure
        (
            interactions_errors.AuthenticationError(
                f"invalid key {FAKE_SECRET_KEY}",
                response=_make_httpx2_response(401),
                body=None,
            ),
            AIConfigurationError,
        ),
        (
            interactions_errors.PermissionDeniedError(
                f"denied {FAKE_SECRET_KEY}",
                response=_make_httpx2_response(403),
                body=None,
            ),
            AIConfigurationError,
        ),
        # 404 model or resource not found (Interactions + legacy hierarchy)
        (
            interactions_errors.NotFoundError(
                f"model missing {FAKE_SECRET_KEY}",
                response=_make_httpx2_response(404),
                body=None,
            ),
            AINotFoundError,
        ),
        (
            _make_api_error(404, f"legacy missing {FAKE_SECRET_KEY}"),
            AINotFoundError,
        ),
        # Other provider failures -> safe base AIProviderError
        (
            interactions_errors.InternalServerError(
                f"internal error {FAKE_SECRET_KEY}",
                response=_make_httpx2_response(500),
                body=None,
            ),
            AIProviderError,
        ),
        (
            interactions_errors.APIConnectionError(
                message=f"connection lost {FAKE_SECRET_KEY}",
                request=fake_request,
            ),
            AIProviderError,
        ),
    ]

    for sdk_error, expected_type in cases:
        provider = GeminiAIProvider(
            api_key=FAKE_SECRET_KEY,
            model="test-model",
            client=_make_mock_client(side_effect=sdk_error),
        )
        with pytest.raises(expected_type) as exc_info:
            provider.generate_reply(history)

        assert type(exc_info.value) is expected_type
        assert FAKE_SECRET_KEY not in str(exc_info.value)
        assert "Private user message" not in str(exc_info.value)

    assert FAKE_SECRET_KEY not in caplog.text
    assert "Private user message" not in caplog.text
    assert "Unexpected Gemini provider error" not in caplog.text


def test_factory_selects_provider_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Factory switches between mock and gemini based strictly on environment settings."""
    # Default -> mock
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    get_settings.cache_clear()
    assert isinstance(get_ai_provider(), MockAIProvider)

    # Gemini missing key/model -> AIConfigurationError
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL", "")
    get_settings.cache_clear()
    with pytest.raises(AIConfigurationError):
        get_ai_provider()

    # Gemini configured -> GeminiAIProvider (Client creation mocked)
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_SECRET_KEY)
    monkeypatch.setenv("GEMINI_MODEL", "configured-model-id")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "20")
    get_settings.cache_clear()
    with patch("app.ai.gemini_provider.genai.Client") as mock_client_cls:
        provider = get_ai_provider()
        assert isinstance(provider, GeminiAIProvider)
        mock_client_cls.assert_called_once_with(api_key=FAKE_SECRET_KEY)

    # Unsupported provider -> AIConfigurationError
    monkeypatch.setenv("AI_PROVIDER", "unknown_provider")
    get_settings.cache_clear()
    with pytest.raises(AIConfigurationError):
        get_ai_provider()

    get_settings.cache_clear()


def test_conversation_api_works_with_mocked_gemini_and_maps_errors(
    db_session: Session,
) -> None:
    """End-to-end chat API works with GeminiAIProvider and maps 429/504/502 safely."""
    get_settings.cache_clear()
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    mock_client = _make_mock_client(output_text="That sounds exhausting. What part weighed on you most?")
    gemini_provider = GeminiAIProvider(
        api_key=FAKE_SECRET_KEY,
        model="configured-model-id",
        client=mock_client,
    )

    guest_user = user_service.create_user(
        db_session, UserCreate(display_name="Gemini Guest")
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_authenticated_user] = lambda: guest_user
    app.dependency_overrides[get_ai_provider_dep] = lambda: gemini_provider

    with TestClient(app) as client:
        conv_id = client.post("/api/v1/conversations", json={"title": "Long week"}).json()["id"]

        # Turn 1 with mocked Gemini
        res_1 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Work has been intense this week."},
        )
        assert res_1.status_code == 201
        turn_1 = res_1.json()
        assert turn_1["ai_provider"] == "gemini"
        assert turn_1["is_mock_response"] is False
        assert turn_1["assistant_message"]["content"] == (
            "That sounds exhausting. What part weighed on you most?"
        )

        # Turn 2 passes full chronological context (user, assistant, user)
        mock_client.interactions.create.return_value = SimpleNamespace(
            output_text="Feeling unheard makes tough weeks even harder."
        )
        res_2 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Mostly feeling unheard by my manager."},
        )
        assert res_2.status_code == 201
        sent_steps = mock_client.interactions.create.call_args.kwargs["input"]
        assert [s["type"] for s in sent_steps] == [
            "user_input",
            "model_output",
            "user_input",
        ]

        # Rate limit -> 429 without secret leakage
        mock_client.interactions.create.side_effect = _make_api_error(
            429, f"secret {FAKE_SECRET_KEY}"
        )
        rate_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Are you still there?"},
        )
        assert rate_res.status_code == 429
        assert FAKE_SECRET_KEY not in rate_res.text

        # Timeout -> 504 without secret leakage
        mock_client.interactions.create.side_effect = TimeoutError(FAKE_SECRET_KEY)
        timeout_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Trying again."},
        )
        assert timeout_res.status_code == 504
        assert FAKE_SECRET_KEY not in timeout_res.text

        # Empty output -> 502
        mock_client.interactions.create.side_effect = None
        mock_client.interactions.create.return_value = SimpleNamespace(output_text="   ")
        empty_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "One more check."},
        )
        assert empty_res.status_code == 502

        # All user messages remain persisted (4 from 2 full turns + 3 failed-AI turns = 7)
        detail = client.get(f"/api/v1/conversations/{conv_id}").json()
        assert detail["total_messages"] == 7

    app.dependency_overrides.clear()
    get_settings.cache_clear()
