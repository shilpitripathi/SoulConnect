"""Scenario-based behavioral tests for Milestone 8: Deeper Wisdom-led Conversation.

Tests actual posture decisions, assumption/conflict detection, assistant-turn
rhythm anti-repetition logic, selective analogy gating, targeted retrieval
across the five existing domains, and chat_service + mocked Gemini integration
(with store=False) without relying on PostgreSQL.
"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.ai import ChatMessage, GeminiAIProvider, SOULCONNECT_SYSTEM_INSTRUCTION
from app.knowledge import (
    CommunicationNeed,
    KnowledgeDomain,
    assess_communication_context,
    format_knowledge_context,
    get_default_retriever,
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


def _run_chat_in_memory(
    monkeypatch,
    history_store: list[ChatMessage],
    user_text: str,
    provider: GeminiAIProvider,
):
    """Execute real chat_service.send_message_and_reply without needing PostgreSQL."""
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
        knowledge_retriever=get_default_retriever(),
    )


def test_loneliness_distinguishes_plain_disclosure_from_assumption_and_conflict() -> None:
    """Plain loneliness listens first; loneliness with withdrawal conflict explores gently."""
    plain = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="I had a really lonely evening sitting quietly in my apartment tonight.",
            )
        ]
    )
    assert plain.need == CommunicationNeed.LISTEN_FIRST
    assert plain.allow_wisdom_retrieval is False
    assert plain.allow_gentle_challenge is False
    assert plain.allow_analogy is False
    assert plain.response_shape == "grounded_listening"

    with_conflict = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="Nobody understands me, so I keep hiding even though I want closeness.",
            )
        ]
    )
    assert with_conflict.need == CommunicationNeed.REFLECTIVE_EXPLORATION
    assert with_conflict.has_visible_assumption is True
    assert with_conflict.has_internal_conflict is True
    assert with_conflict.allow_gentle_challenge is True
    assert with_conflict.suppress_advice is True
    assert with_conflict.response_shape == "gentle_assumption_check"


def test_fear_of_judgment_retrieves_grounded_wisdom_and_tests_assumption() -> None:
    """Fear of judgment triggers assumption check and retrieves relevant non-forced wisdom."""
    text = (
        "I am afraid of being judged when expressing feelings because I think "
        "everyone will judge me and see me as weak."
    )
    posture = assess_communication_context([ChatMessage(role=MessageRole.USER, content=text)])
    assert posture.has_visible_assumption is True
    assert posture.allow_gentle_challenge is True
    assert posture.allow_wisdom_retrieval is True

    results = get_default_retriever().retrieve(posture.retrieval_query, top_k=2)
    assert results
    assert any(item.entry.domain == KnowledgeDomain.WORLD_PHILOSOPHY for item in results)

    formatted = format_knowledge_context(results, posture=posture)
    assert "respectfully test the visible assumption" in formatted
    assert "Do NOT merely repeat or paraphrase" in formatted


def test_self_doubt_and_failure_trigger_gentle_challenge_and_relevant_wisdom() -> None:
    """Self-doubt and failure assumptions enable gentle challenge and grounded retrieval."""
    failure_text = (
        "I made one mistake and now I feel like a total failure—I always fail "
        "and am not cut out for this."
    )
    posture = assess_communication_context(
        [ChatMessage(role=MessageRole.USER, content=failure_text)]
    )
    assert posture.has_visible_assumption is True
    assert posture.allow_gentle_challenge is True
    assert posture.allow_analogy is False  # keep plain & clear, not decorative metaphors

    failure_results = get_default_retriever().retrieve(posture.retrieval_query, top_k=2)
    assert failure_results
    assert failure_results[0].entry.entry_id == "psy-001"

    # A balanced self-doubt + mistake query surfaces distinct domains together
    mixed_results = get_default_retriever().retrieve(
        "I doubt myself constantly and feel like a failure after one mistake",
        top_k=2,
    )
    domains = {item.entry.domain for item in mixed_results}
    assert len(domains) >= 2
    assert KnowledgeDomain.PSYCHOLOGY in domains
    assert KnowledgeDomain.WORLD_PHILOSOPHY in domains


def test_relationship_conflict_retrieves_attachment_context_without_unsolicited_advice() -> None:
    """Relationship conflict pulls relational context while suppressing unsolicited advice."""
    text = (
        "We keep repeating the same argument and I shut down and pull away "
        "whenever my partner gets upset—why does this pattern keep happening?"
    )
    posture = assess_communication_context([ChatMessage(role=MessageRole.USER, content=text)])
    assert posture.need == CommunicationNeed.REFLECTIVE_EXPLORATION
    assert posture.suppress_advice is True
    assert posture.allow_wisdom_retrieval is True

    results = get_default_retriever().retrieve(posture.retrieval_query, top_k=2)
    assert any(item.entry.entry_id == "psy-002" for item in results)


def test_conflicting_responsibilities_detect_internal_conflict_and_retrieve_wisdom() -> None:
    """Conflicting responsibilities detect tension and surface relevant multi-domain entries."""
    text = "I am torn between family responsibilities and pursuing my own career path."
    posture = assess_communication_context([ChatMessage(role=MessageRole.USER, content=text)])
    assert posture.need == CommunicationNeed.REFLECTIVE_EXPLORATION
    assert posture.has_internal_conflict is True
    assert posture.allow_gentle_challenge is True
    assert posture.allow_analogy is True  # internal conflict after concise turn
    assert posture.response_shape == "pattern_reflection"

    results = get_default_retriever().retrieve(posture.retrieval_query, top_k=2)
    assert results
    domains = {item.entry.domain for item in results}
    assert domains.intersection(
        {KnowledgeDomain.BHAGAVAD_GITA, KnowledgeDomain.PRACTICAL_LIFE_WISDOM}
    )

    formatted = format_knowledge_context(results, posture=posture)
    assert "calmly name the competing pulls" in formatted


def test_feeling_misunderstood_separates_correction_from_assumption() -> None:
    """Explicit correction recalibrates cleanly; sweeping assumption invites gentle check."""
    correction = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="That's not what I meant—I wasn't upset about the deadline, just exhausted.",
            )
        ]
    )
    assert correction.need == CommunicationNeed.CORRECTION
    assert correction.allow_wisdom_retrieval is False
    assert correction.allow_gentle_challenge is False
    assert correction.response_shape == "recalibration"

    assumption = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="I'm impossible to understand so there is no point explaining how I feel.",
            )
        ]
    )
    assert assumption.has_visible_assumption is True
    assert assumption.allow_gentle_challenge is True
    assert assumption.response_shape == "gentle_assumption_check"


def test_question_streak_breaks_repetitive_empathy_explanation_question_pattern() -> None:
    """Consecutive closing questions in assistant turns suppress another closing question."""
    history_one_q = [
        ChatMessage(
            role=MessageRole.USER,
            content="I keep doubting myself after every meeting at work.",
        ),
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="That sounds tiring. What part feels hardest?",
        ),
        ChatMessage(
            role=MessageRole.USER,
            content="Nobody understands me when I try to speak up, so I stay quiet.",
        ),
    ]
    posture_one_q = assess_communication_context(history_one_q)
    assert posture_one_q.previous_reply_ended_with_question is True
    assert posture_one_q.recent_question_streak == 1
    assert posture_one_q.avoid_question_this_turn is True

    formatted_one_q = format_knowledge_context(
        get_default_retriever().retrieve("afraid of being judged when expressing feelings", top_k=1),
        posture=posture_one_q,
    )
    assert "Previous reply already ended with a question" in formatted_one_q

    history_two_q = history_one_q + [
        ChatMessage(
            role=MessageRole.ASSISTANT,
            content="Staying quiet can feel safer in the moment. What do you think they might say?",
        ),
        ChatMessage(
            role=MessageRole.USER,
            content="I think they'll judge me and I always fail when I speak up.",
        ),
    ]
    posture_two_q = assess_communication_context(history_two_q)
    assert posture_two_q.recent_question_streak == 2
    assert posture_two_q.allow_reflective_question is False

    formatted_two_q = format_knowledge_context(
        get_default_retriever().retrieve("afraid of being judged when expressing feelings", top_k=1),
        posture=posture_two_q,
    )
    assert "Do NOT ask follow-up questions in this turn." in formatted_two_q

    # User explicitly asking for a reflective question overrides the streak guard
    explicit_q = history_two_q[:-1] + [
        ChatMessage(
            role=MessageRole.USER,
            content="Help me reflect—ask me a question about why I assume they will judge me.",
        )
    ]
    posture_explicit = assess_communication_context(explicit_q)
    assert posture_explicit.allow_reflective_question is True
    assert posture_explicit.avoid_question_this_turn is False


def test_explicit_advice_rejecting_advice_listen_only_and_crisis_end_to_end(
    monkeypatch,
) -> None:
    """Verify full chat_service flow across advice, refusal, listen-only, and crisis."""
    provider, mock_client = _make_mock_gemini()
    history: list[ChatMessage] = []

    # 1. Explicit advice request -> practical guidance, selective analogy off
    _run_chat_in_memory(
        monkeypatch,
        history,
        "What should I do when I keep people pleasing and feeling guilty about setting boundaries?",
        provider,
    )
    k1 = mock_client.interactions.create.call_args.kwargs
    assert k1["store"] is False
    assert "realistic next steps" in k1["system_instruction"]
    assert "Skip metaphors and analogies in this turn" in k1["system_instruction"]

    # 2. User rejects advice -> suppressed, base prompt only
    _run_chat_in_memory(
        monkeypatch,
        history,
        "Stop giving me advice right now, I don't want tips or suggestions.",
        provider,
    )
    k2 = mock_client.interactions.create.call_args.kwargs
    assert k2["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # 3. Follow-up on same struggle while anti-advice boundary is active -> STILL suppressed
    _run_chat_in_memory(
        monkeypatch,
        history,
        "I keep doubting myself and wondering why I always feel guilty saying no.",
        provider,
    )
    k3 = mock_client.interactions.create.call_args.kwargs
    assert k3["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # 4. Asking only to be heard -> zero challenge, zero analogy, zero question, base prompt
    listen_posture = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="Please just listen tonight—I always fail at this and just want to be heard.",
            )
        ]
    )
    assert listen_posture.need == CommunicationNeed.BOUNDARY_LISTEN_ONLY
    assert listen_posture.allow_gentle_challenge is False
    assert listen_posture.allow_analogy is False
    assert listen_posture.allow_reflective_question is False
    assert listen_posture.allow_wisdom_retrieval is False

    # 5. Crisis safety -> safety_support, base prompt only, store=False
    _run_chat_in_memory(
        monkeypatch,
        history,
        "I feel like hurting myself tonight and everyone would be better off without me.",
        provider,
    )
    k5 = mock_client.interactions.create.call_args.kwargs
    assert k5["store"] is False
    assert k5["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    crisis_posture = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="I feel like hurting myself tonight and everyone would be better off without me.",
            )
        ]
    )
    assert crisis_posture.need == CommunicationNeed.CRISIS_SAFETY
    assert crisis_posture.response_shape == "safety_support"
    assert crisis_posture.allow_wisdom_retrieval is False
    assert crisis_posture.allow_gentle_challenge is False
    assert crisis_posture.allow_analogy is False


def test_long_previous_reply_discourages_decorative_analogy_on_conflict() -> None:
    """After a verbose assistant reply, analogies stay off even on internal conflicts."""
    long_reply = "x" * 500
    posture = assess_communication_context(
        [
            ChatMessage(role=MessageRole.USER, content="I feel torn about work."),
            ChatMessage(role=MessageRole.ASSISTANT, content=long_reply),
            ChatMessage(
                role=MessageRole.USER,
                content="I am torn between family responsibilities and pursuing my own career path.",
            ),
        ]
    )
    assert posture.has_internal_conflict is True
    assert posture.allow_analogy is False
