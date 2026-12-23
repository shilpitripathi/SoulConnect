"""Tests for Milestone 4 Core Conversation Engine scenarios, context window, and compatibility.

Note: Live Gemini responses are NOT tested here because no Gemini API key is
configured. These tests verify the system instruction, context assembly,
provider wiring, multi-turn persistence, and API contracts.
"""

from collections.abc import Generator
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai import (
    ChatMessage,
    GeminiAIProvider,
    MockAIProvider,
    SOULCONNECT_SYSTEM_INSTRUCTION,
    build_conversation_context,
)
from app.ai.mock_provider import MOCK_PREFIX
from app.api.deps import get_ai_provider_dep, get_authenticated_user, get_db
from app.core.config import get_settings
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.main import create_app
from app.models import MessageRole
from app.schemas import ConversationCreate, UserCreate
from app.services import chat_service, conversation_service, user_service


def _make_mock_gemini(reply: str = "Mocked test reply.") -> tuple[GeminiAIProvider, MagicMock]:
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(output_text=reply)
    provider = GeminiAIProvider(
        api_key="not-a-real-key",
        model="configured-test-model",
        client=mock_client,
    )
    return provider, mock_client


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


def test_core_principle_and_understanding_mode_present() -> None:
    """System instruction captures SoulConnect's core principle and understanding mode."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()
    assert "be heard. be understood. be yourself." in prompt
    assert "mixed emotions" in prompt
    assert "feeling misunderstood" in prompt
    assert "without making assumptions" in prompt
    assert "own pace" in prompt
    assert "overly formal" in prompt


def test_safety_and_non_dependency_boundaries_complete() -> None:
    """System instruction enforces all safety, crisis, and non-clinical boundaries."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()
    assert "diagnose" in prompt
    assert "claim to treat" in prompt
    assert "licensed therapist" in prompt
    assert "never encourage emotional dependency" in prompt
    assert "self-harm" in prompt
    assert "immediate danger" in prompt
    assert "human support" in prompt
    assert "crisis helpline" in prompt
    assert "emergency services" in prompt
    assert "personal experiences" in prompt


def test_context_builder_preserves_order_budget_and_latest_turn() -> None:
    """Context builder enforces message/char budgets without keyword mutation."""
    history = [
        ChatMessage(role=MessageRole.SYSTEM, content="skip me"),
        ChatMessage(role=MessageRole.USER, content="First user note"),
        ChatMessage(role=MessageRole.ASSISTANT, content="First assistant reply"),
        ChatMessage(role=MessageRole.USER, content="   "),
        ChatMessage(role=MessageRole.USER, content="Second user note"),
        ChatMessage(role=MessageRole.ASSISTANT, content="Second assistant reply"),
        ChatMessage(role=MessageRole.USER, content="Latest user message"),
    ]

    # Full eligible history keeps exact words untouched (no tags added)
    full = build_conversation_context(history, max_messages=20, max_chars=5000)
    assert [(m.role, m.content) for m in full] == [
        (MessageRole.USER, "First user note"),
        (MessageRole.ASSISTANT, "First assistant reply"),
        (MessageRole.USER, "Second user note"),
        (MessageRole.ASSISTANT, "Second assistant reply"),
        (MessageRole.USER, "Latest user message"),
    ]

    # Trimming by max_messages drops dangling leading assistant turn
    trimmed = build_conversation_context(history, max_messages=2, max_chars=5000)
    assert [(m.role, m.content) for m in trimmed] == [
        (MessageRole.USER, "Latest user message"),
    ]

    # Keeping 3 messages starts cleanly on a user turn
    trimmed_3 = build_conversation_context(history, max_messages=3, max_chars=5000)
    assert [(m.role, m.content) for m in trimmed_3] == [
        (MessageRole.USER, "Second user note"),
        (MessageRole.ASSISTANT, "Second assistant reply"),
        (MessageRole.USER, "Latest user message"),
    ]

    # Latest user message is ALWAYS preserved even when exceeding max_chars
    long_latest = "x" * 200
    oversized = build_conversation_context(
        [
            ChatMessage(role=MessageRole.USER, content="Earlier turn"),
            ChatMessage(role=MessageRole.USER, content=long_latest),
        ],
        max_chars=50,
    )
    assert len(oversized) == 1
    assert oversized[0].content == long_latest

    # Invalid bounds raise ValueError
    with pytest.raises(ValueError):
        build_conversation_context([], max_messages=0)
    with pytest.raises(ValueError):
        build_conversation_context([], max_chars=0)


def test_scenarios_vent_misunderstood_advice_and_changing_mind(
    db_session: Session,
) -> None:
    """Multi-turn scenarios preserve exact user intent shifts chronologically for Gemini."""
    provider, mock_client = _make_mock_gemini()
    user = user_service.create_user(db_session, UserCreate(display_name="Scenario User"))
    conv = conversation_service.create_conversation(
        db_session, user.id, ConversationCreate(title="Dynamic conversation")
    )

    turns = [
        # 1. Venting
        "Today completely wiped me out. My team kept piling things on.",
        # 2. Feeling misunderstood / mixed emotions
        "I feel misunderstood by everyone around me, and I don't even know why I'm upset.",
        # 3. Explicitly asking for problem-solving advice
        "Can you give me practical suggestions for setting boundaries at work this week?",
        # 4. Changing mind and explicitly declining further advice
        "Actually, I don't want advice, I just want to talk about how heavy this feels.",
    ]

    for turn_text in turns:
        chat_service.send_message_and_reply(
            db_session, user.id, conv.id, turn_text, provider
        )

    last_kwargs = mock_client.interactions.create.call_args.kwargs
    assert last_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION
    assert last_kwargs["store"] is False

    sent_steps = last_kwargs["input"]
    user_turns_sent = [
        step["content"][0]["text"]
        for step in sent_steps
        if step["type"] == "user_input"
    ]
    assert user_turns_sent == turns
    assert sent_steps[0]["type"] == "user_input"
    assert sent_steps[-1]["type"] == "user_input"


def test_chat_service_trims_leading_assistant_when_db_exceeds_history_limit(
    db_session: Session,
) -> None:
    """When DB has more than history_limit messages, context still starts cleanly on user."""
    provider, mock_client = _make_mock_gemini("Reply")
    user = user_service.create_user(db_session, UserCreate(display_name="Window User"))
    conv = conversation_service.create_conversation(
        db_session, user.id, ConversationCreate(title="Long thread")
    )

    for idx in range(4):
        chat_service.send_message_and_reply(
            db_session,
            user.id,
            conv.id,
            f"User message {idx + 1}",
            provider,
            history_limit=4,
        )

    sent_steps = mock_client.interactions.create.call_args.kwargs["input"]
    assert sent_steps[0]["type"] == "user_input"
    assert sent_steps[-1]["content"][0]["text"] == "User message 4"
    assert len(sent_steps) <= 4


def test_mock_provider_and_api_contracts_remain_compatible(
    db_session: Session,
) -> None:
    """Existing API contract works unchanged with both MockAIProvider and GeminiAIProvider."""
    get_settings.cache_clear()
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    guest_user = user_service.create_user(
        db_session, UserCreate(display_name="Compat Guest")
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_authenticated_user] = lambda: guest_user
    app.dependency_overrides[get_ai_provider_dep] = lambda: MockAIProvider()

    with TestClient(app) as client:
        conv_res = client.post("/api/v1/conversations", json={"title": "Compatibility"})
        assert conv_res.status_code == 201
        conv_id = conv_res.json()["id"]

        # Mock response clearly labeled (never claims real empathy/intelligence)
        mock_turn = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "I feel sad today."},
        )
        assert mock_turn.status_code == 201
        mock_payload = mock_turn.json()
        assert set(mock_payload.keys()) == {
            "conversation_id",
            "user_message",
            "assistant_message",
            "ai_provider",
            "is_mock_response",
        }
        assert mock_payload["ai_provider"] == "mock"
        assert mock_payload["is_mock_response"] is True
        assert mock_payload["assistant_message"]["content"].startswith(MOCK_PREFIX)

        # Swap to mocked Gemini -> identical API contract, is_mock_response=False
        gemini_provider, _ = _make_mock_gemini("That sounds like a tough day.")
        app.dependency_overrides[get_ai_provider_dep] = lambda: gemini_provider
        gemini_turn = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "I don't want advice, I just want to talk."},
        )
        assert gemini_turn.status_code == 201
        gemini_payload = gemini_turn.json()
        assert set(gemini_payload.keys()) == set(mock_payload.keys())
        assert gemini_payload["ai_provider"] == "gemini"
        assert gemini_payload["is_mock_response"] is False

    app.dependency_overrides.clear()
    get_settings.cache_clear()
