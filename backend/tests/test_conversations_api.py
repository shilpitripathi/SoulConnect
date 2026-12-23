"""Comprehensive tests for conversation/chat API endpoints, chat service, and mock AI."""

from collections.abc import Generator, Sequence
from datetime import datetime
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai import AIProviderError, AIResponse, ChatMessage, MockAIProvider
from app.ai.mock_provider import MOCK_PREFIX, MOCK_PROVIDER_NAME
from app.api.deps import get_ai_provider_dep, get_authenticated_user, get_db
from app.core.config import get_settings
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.main import create_app
from app.models import Message, MessageRole
from app.schemas import ConversationCreate, UserCreate
from app.services import chat_service, conversation_service, user_service
from app.services.exceptions import NotFoundError, ValidationError


class _CustomFakeAIProvider:
    """Test double verifying AIProvider is cleanly replaceable."""

    def __init__(self) -> None:
        self.received_history: list[ChatMessage] = []

    def generate_reply(self, messages: Sequence[ChatMessage]) -> AIResponse:
        self.received_history = list(messages)
        return AIResponse(
            content="Custom provider reply.",
            provider="custom-test",
            is_mock=True,
        )


class _FailingAIProvider:
    """Test double raising an AIProviderError."""

    def generate_reply(self, messages: Sequence[ChatMessage]) -> AIResponse:
        raise AIProviderError("Simulated upstream failure.")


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


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a TestClient sharing the rolled-back DB session and mock AI provider."""
    get_settings.cache_clear()
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    guest_user = user_service.create_user(
        db_session, UserCreate(display_name="Guest Test")
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_authenticated_user] = lambda: guest_user
    app.dependency_overrides[get_ai_provider_dep] = lambda: MockAIProvider()
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_mock_ai_provider_returns_labeled_dev_response() -> None:
    """MockAIProvider must clearly mark output as a development placeholder."""
    provider = MockAIProvider()
    response = provider.generate_reply(
        [ChatMessage(role=MessageRole.USER, content="Feeling tired after work.")]
    )

    assert response.provider == MOCK_PROVIDER_NAME
    assert response.is_mock is True
    assert response.content.startswith(MOCK_PREFIX)
    assert "Feeling tired after work." in response.content


def test_create_list_get_and_delete_conversation_lifecycle(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Full HTTP lifecycle: create -> list -> send -> get detail -> delete."""
    baseline_total = api_client.get("/api/v1/conversations").json()["total"]

    # Create two conversations
    res_1 = api_client.post(
        "/api/v1/conversations",
        json={"title": "  First reflection  "},
    )
    assert res_1.status_code == 201
    conv_1 = res_1.json()
    assert conv_1["title"] == "First reflection"
    conv_1_id = conv_1["id"]
    initial_updated_at = datetime.fromisoformat(conv_1["updated_at"])

    res_2 = api_client.post("/api/v1/conversations", json={"title": "Second chat"})
    assert res_2.status_code == 201
    conv_2_id = res_2.json()["id"]

    # Send a message to conv_1 -> updates conv_1.updated_at and persists both turns
    msg_res = api_client.post(
        f"/api/v1/conversations/{conv_1_id}/messages",
        json={"content": "  I had a thoughtful day today.  "},
    )
    assert msg_res.status_code == 201
    turn = msg_res.json()
    assert turn["conversation_id"] == conv_1_id
    assert turn["ai_provider"] == MOCK_PROVIDER_NAME
    assert turn["is_mock_response"] is True
    assert turn["user_message"]["role"] == "user"
    assert turn["user_message"]["content"] == "I had a thoughtful day today."
    assert turn["assistant_message"]["role"] == "assistant"
    assert turn["assistant_message"]["content"].startswith(MOCK_PREFIX)

    # Second turn to verify chronological ordering
    msg_res_2 = api_client.post(
        f"/api/v1/conversations/{conv_1_id}/messages",
        json={"content": "Follow-up thought."},
    )
    assert msg_res_2.status_code == 201

    # Listing conversations orders conv_1 first (most recently updated) with pagination
    list_res = api_client.get("/api/v1/conversations?limit=1&offset=0")
    assert list_res.status_code == 200
    page = list_res.json()
    assert page["total"] == baseline_total + 2
    assert page["limit"] == 1
    assert page["offset"] == 0
    assert page["has_more"] is True
    assert page["items"][0]["id"] == conv_1_id
    assert datetime.fromisoformat(page["items"][0]["updated_at"]) >= initial_updated_at

    # Second page returns conv_2
    list_res_2 = api_client.get("/api/v1/conversations?limit=1&offset=1")
    assert list_res_2.status_code == 200
    assert list_res_2.json()["has_more"] is (baseline_total > 0)
    assert list_res_2.json()["items"][0]["id"] == conv_2_id

    # Get conversation detail with chronological messages & pagination
    detail_res = api_client.get(
        f"/api/v1/conversations/{conv_1_id}?limit=10&offset=0"
    )
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["id"] == conv_1_id
    assert detail["total_messages"] == 4
    assert detail["has_more"] is False
    assert [m["role"] for m in detail["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert detail["messages"][0]["content"] == "I had a thoughtful day today."
    assert detail["messages"][2]["content"] == "Follow-up thought."

    # Verify messages persisted directly in PostgreSQL
    persisted_user_msg_id = uuid.UUID(turn["user_message"]["id"])
    persisted_ai_msg_id = uuid.UUID(turn["assistant_message"]["id"])
    assert db_session.get(Message, persisted_user_msg_id) is not None
    assert db_session.get(Message, persisted_ai_msg_id) is not None

    # Delete conversation cascades messages
    del_res = api_client.delete(f"/api/v1/conversations/{conv_1_id}")
    assert del_res.status_code == 204
    assert db_session.get(Message, persisted_user_msg_id) is None
    assert db_session.get(Message, persisted_ai_msg_id) is None

    # Deleted conversation returns 404
    assert api_client.get(f"/api/v1/conversations/{conv_1_id}").status_code == 404


def test_validation_and_error_handling(api_client: TestClient) -> None:
    """Empty messages, invalid UUIDs, invalid pagination, and missing IDs return proper codes."""
    unknown_id = str(uuid.uuid4())

    # Invalid UUID format -> 422
    assert api_client.get("/api/v1/conversations/not-a-uuid").status_code == 422
    assert (
        api_client.post(
            "/api/v1/conversations/not-a-uuid/messages",
            json={"content": "hello"},
        ).status_code
        == 422
    )
    assert api_client.delete("/api/v1/conversations/not-a-uuid").status_code == 422

    # Unknown UUID -> 404
    assert api_client.get(f"/api/v1/conversations/{unknown_id}").status_code == 404
    assert (
        api_client.post(
            f"/api/v1/conversations/{unknown_id}/messages",
            json={"content": "hello"},
        ).status_code
        == 404
    )
    assert api_client.delete(f"/api/v1/conversations/{unknown_id}").status_code == 404

    # Invalid pagination bounds -> 422
    assert api_client.get("/api/v1/conversations?limit=0").status_code == 422
    assert api_client.get("/api/v1/conversations?limit=101").status_code == 422
    assert api_client.get("/api/v1/conversations?offset=-1").status_code == 422

    # Empty/whitespace-only message -> 422
    conv_id = api_client.post("/api/v1/conversations", json={}).json()["id"]
    assert (
        api_client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": ""},
        ).status_code
        == 422
    )
    assert (
        api_client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "   \n\t  "},
        ).status_code
        == 422
    )


def test_ownership_isolation_from_other_users(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """Dev user cannot view, message, or delete another user's conversation."""
    other_user = user_service.create_user(
        db_session, UserCreate(display_name="Private User")
    )
    private_conv = conversation_service.create_conversation(
        db_session, other_user.id, ConversationCreate(title="Private thread")
    )

    assert api_client.get(f"/api/v1/conversations/{private_conv.id}").status_code == 404
    assert (
        api_client.post(
            f"/api/v1/conversations/{private_conv.id}/messages",
            json={"content": "Should be blocked"},
        ).status_code
        == 404
    )
    assert (
        api_client.delete(f"/api/v1/conversations/{private_conv.id}").status_code == 404
    )


def test_ai_provider_is_replaceable_and_handles_failures(
    db_session: Session,
) -> None:
    """Custom providers plug in seamlessly; failing providers return 502 while saving user text."""
    get_settings.cache_clear()
    app = create_app()
    fake_provider = _CustomFakeAIProvider()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    guest_user = user_service.create_user(
        db_session, UserCreate(display_name="Swap Guest")
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_authenticated_user] = lambda: guest_user
    app.dependency_overrides[get_ai_provider_dep] = lambda: fake_provider

    with TestClient(app) as client:
        conv_id = client.post("/api/v1/conversations", json={"title": "Swap test"}).json()["id"]
        res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Testing provider swap"},
        )
        assert res.status_code == 201
        payload = res.json()
        assert payload["ai_provider"] == "custom-test"
        assert payload["assistant_message"]["content"] == "Custom provider reply."
        assert len(fake_provider.received_history) == 1
        assert fake_provider.received_history[0].content == "Testing provider swap"

        # Swap to a failing provider -> 502 Bad Gateway, user message still persisted
        app.dependency_overrides[get_ai_provider_dep] = lambda: _FailingAIProvider()
        fail_res = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Keep my message safe"},
        )
        assert fail_res.status_code == 502

        detail = client.get(f"/api/v1/conversations/{conv_id}").json()
        assert detail["total_messages"] == 3
        assert detail["messages"][-1]["role"] == "user"
        assert detail["messages"][-1]["content"] == "Keep my message safe"

    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_chat_service_rejects_blank_and_unowned_conversation(
    db_session: Session,
) -> None:
    """Direct chat_service calls enforce non-empty input and ownership."""
    owner = user_service.create_user(db_session, UserCreate(display_name="Owner"))
    stranger = user_service.create_user(db_session, UserCreate(display_name="Stranger"))
    conv = conversation_service.create_conversation(
        db_session, owner.id, ConversationCreate(title="Owner thread")
    )

    with pytest.raises(ValidationError):
        chat_service.send_message_and_reply(
            db_session, owner.id, conv.id, "   ", MockAIProvider()
        )

    with pytest.raises(NotFoundError):
        chat_service.send_message_and_reply(
            db_session, stranger.id, conv.id, "Hi", MockAIProvider()
        )


def test_dev_user_blocked_outside_local_dev(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-guest dev-user routes (/memories) must fail closed with 403 in production."""
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    try:
        res = api_client.get("/api/v1/memories")
        assert res.status_code == 403
    finally:
        get_settings.cache_clear()
