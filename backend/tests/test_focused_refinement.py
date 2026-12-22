"""Focused tests for conversational rhythm decoupling and anti-repetition refinement.

Verifies that question-streak prevention, anti-metaphor resets, and tentative
assumption-checking guidance work even when wisdom retrieval returns no results
or is disabled, while preserving Listen First, safety purity, and store=False.
"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.ai import ChatMessage, GeminiAIProvider, SOULCONNECT_SYSTEM_INSTRUCTION
from app.knowledge import (
    CommunicationNeed,
    assess_communication_context,
    format_communication_guidance,
    format_knowledge_context,
)
from app.models import MessageRole
from app.services import chat_service


def _make_mock_gemini() -> tuple[GeminiAIProvider, MagicMock]:
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text="Grounded test reply."
    )
    provider = GeminiAIProvider(
        api_key="test-key-not-real",
        model="configured-test-model",
        client=mock_client,
    )
    return provider, mock_client


class _EmptyRetriever:
    """Stub retriever that always returns no entries."""

    def retrieve(self, _query: str, **_kwargs):
        return []


def _run_chat_in_memory(
    monkeypatch,
    history_store: list[ChatMessage],
    user_text: str,
    provider: GeminiAIProvider,
    retriever=None,
):
    conv_id = uuid.uuid4()
    user_id = uuid.uuid4()

    monkeypatch.setattr(
        chat_service,
        "get_conversation_for_user",
        lambda _db, _uid, _cid: SimpleNamespace(id=_cid, user_id=_uid),
    )

    def _fake_create_msg(_db, _uid, _cid, payload):
        history_store.append(ChatMessage(role=payload.role, content=payload.content))
        return SimpleNamespace(
            id=uuid.uuid4(),
            conversation_id=_cid,
            role=payload.role,
            content=payload.content,
            created_at=datetime.now(timezone.utc),
        )

    monkeypatch.setattr(chat_service.message_service, "create_message", _fake_create_msg)
    monkeypatch.setattr(
        chat_service,
        "_get_recent_history",
        lambda _db, _cid, limit=20, max_chars=12_000: list(history_store[-limit:]),
    )

    return chat_service.send_message_and_reply(
        db=object(),  # type: ignore[arg-type]
        user_id=user_id,
        conversation_id=conv_id,
        content=user_text,
        ai_provider=provider,
        knowledge_retriever=retriever,
    )


def test_consecutive_question_prevention_catches_soft_closer_after_question() -> None:
    """Closing question followed by a short soft closer still triggers firm question stop."""
    history = [
        ChatMessage(
            role=MessageRole.USER,
            content="I have been feeling disconnected from people around me all week.",
        ),
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="That sounds lonely. What feels hardest about opening up? Take your time.",
        ),
        ChatMessage(
            role=MessageRole.USER,
            content="I mostly just stay quiet because I do not know what they would think.",
        ),
    ]
    posture = assess_communication_context(history)
    assert posture.previous_reply_ended_with_question is True
    assert posture.recent_question_streak == 1
    assert posture.allow_reflective_question is False
    assert posture.avoid_question_this_turn is True

    guidance = format_communication_guidance(posture)
    assert "do NOT end this response with a question" in guidance
    assert "Develop what the user has already shared" in guidance


def test_rhythm_guidance_applies_when_retrieval_returns_empty_or_is_none(
    monkeypatch,
) -> None:
    """Question-streak and anti-metaphor guidance must NOT depend on wisdom retrieval."""
    provider, mock_client = _make_mock_gemini()
    history = [
        ChatMessage(
            role=MessageRole.USER,
            content="Everything felt flat and distant at dinner with my friends.",
        ),
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="It sounds like you built a quiet wall around yourself. What were you hoping for?",
        ),
    ]

    # Case A: empty retriever -> guidance still sent (without wisdom block!), store=False
    _run_chat_in_memory(
        monkeypatch,
        history,
        "I just sat there listening to everyone talk and left early tonight.",
        provider,
        retriever=_EmptyRetriever(),
    )
    k_empty = mock_client.interactions.create.call_args.kwargs
    assert k_empty["store"] is False
    assert "Optional internal wisdom perspectives" not in k_empty["system_instruction"]
    assert "Turn-specific communication rhythm guidance" in k_empty["system_instruction"]
    assert "do NOT end this response with a question" in k_empty["system_instruction"]
    assert "NO decorative metaphors" in k_empty["system_instruction"]

    # Case B: knowledge_retriever=None -> posture STILL runs and sends rhythm guidance
    history_no_retriever = [
        ChatMessage(
            role=MessageRole.USER,
            content="I stayed home again instead of replying to my friend's message.",
        ),
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="That sounds exhausting. What stopped you from replying?",
        ),
    ]
    _run_chat_in_memory(
        monkeypatch,
        history_no_retriever,
        "I felt tired and decided to stay quiet for the rest of the evening.",
        provider,
        retriever=None,
    )
    k_none = mock_client.interactions.create.call_args.kwargs
    assert k_none["store"] is False
    assert "Turn-specific communication rhythm guidance" in k_none["system_instruction"]
    assert "do NOT end this response with a question" in k_none["system_instruction"]


def test_avoiding_repetitive_metaphors_resets_analogy_permission() -> None:
    """Decorative imagery in the prior assistant reply blocks metaphors on the next turn."""
    history = [
        ChatMessage(
            role=MessageRole.USER,
            content="I am torn between staying silent and telling my sister how I feel.",
        ),
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="It sounds like you are keeping a protective shell around yourself, behind glass.",
        ),
        ChatMessage(
            role=MessageRole.USER,
            content="I am torn between family responsibilities and my own career path.",
        ),
    ]
    posture = assess_communication_context(history)
    assert posture.previous_reply_used_metaphor is True
    assert posture.allow_analogy is False

    guidance = format_communication_guidance(posture)
    assert "NO decorative metaphors" in guidance

    # Also applies when format_knowledge_context receives empty results
    assert format_knowledge_context([], posture=posture) == guidance


def test_unsupported_assumptions_and_gentle_challenging_without_retrieval() -> None:
    """When retrieval finds nothing, visible assumptions still trigger grounded guidance."""
    history = [
        ChatMessage(
            role=MessageRole.USER,
            content="Nobody understands me anyway, so there is no point opening up to anyone.",
        )
    ]
    posture = assess_communication_context(history)
    assert posture.has_visible_assumption is True
    assert posture.allow_gentle_challenge is True

    guidance = format_communication_guidance(posture)
    assert "do not invent hidden feelings, motives, or past experiences" in guidance
    assert "distinguish facts from assumptions or fears" in guidance
    assert "without dismissing the emotion underneath" in guidance
    assert "tentative language" in guidance
    assert "freedom to disagree" in guidance
    assert "Optional internal wisdom perspectives" not in guidance


def test_meaningful_reflection_without_closing_question_after_question_streak() -> None:
    """After consecutive questions, posture stops questioning and requests reflective space."""
    history = [
        ChatMessage(role=MessageRole.USER, content="I keep feeling disconnected."),
        ChatMessage(role=MessageRole.ASSISTANT, content="When did that start?"),
        ChatMessage(role=MessageRole.USER, content="Since moving to a new city."),
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="Moving takes energy. What do you miss most?",
        ),
        ChatMessage(
            role=MessageRole.USER,
            content="I miss having people who already know me without me having to explain.",
        ),
    ]
    posture = assess_communication_context(history)
    assert posture.recent_question_streak == 2
    assert posture.allow_reflective_question is False
    guidance = format_communication_guidance(posture)
    assert "End on a grounded observation or reflection and leave space" in guidance


def test_listen_first_and_safety_remain_pure_without_rhythm_injection(monkeypatch) -> None:
    """Plain first-turn Listen First, crisis, and abuse keep pure SOULCONNECT_SYSTEM_INSTRUCTION."""
    provider, mock_client = _make_mock_gemini()

    # Plain emotional disclosure without prior question/metaphor -> pure base prompt
    history_plain: list[ChatMessage] = []
    _run_chat_in_memory(
        monkeypatch,
        history_plain,
        "I had a really lonely evening sitting quietly in my apartment tonight.",
        provider,
        retriever=_EmptyRetriever(),
    )
    assert (
        mock_client.interactions.create.call_args.kwargs["system_instruction"]
        == SOULCONNECT_SYSTEM_INSTRUCTION
    )

    # Crisis turn even right after a metaphorical question -> STILL pure base prompt!
    history_crisis = [
        ChatMessage(role=MessageRole.USER, content="Everything feels heavy lately."),
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="It sounds like carrying a heavy weight in a dark tunnel. What feels hardest?",
        ),
    ]
    _run_chat_in_memory(
        monkeypatch,
        history_crisis,
        "I feel like hurting myself tonight and cannot keep going.",
        provider,
        retriever=_EmptyRetriever(),
    )
    crisis_posture = assess_communication_context(history_crisis)
    assert crisis_posture.need == CommunicationNeed.CRISIS_SAFETY
    assert format_communication_guidance(crisis_posture) == ""
    assert (
        mock_client.interactions.create.call_args.kwargs["system_instruction"]
        == SOULCONNECT_SYSTEM_INSTRUCTION
    )
    assert mock_client.interactions.create.call_args.kwargs["store"] is False

    # Abuse turn even right after a question -> STILL pure base prompt!
    history_abuse = [
        ChatMessage(role=MessageRole.USER, content="Things are tense at home."),
        ChatMessage(role=MessageRole.ASSISTANT, content="What happened tonight?"),
    ]
    _run_chat_in_memory(
        monkeypatch,
        history_abuse,
        "My partner hits me and threatens me when angry.",
        provider,
        retriever=_EmptyRetriever(),
    )
    assert (
        mock_client.interactions.create.call_args.kwargs["system_instruction"]
        == SOULCONNECT_SYSTEM_INSTRUCTION
    )
