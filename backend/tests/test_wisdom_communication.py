"""Focused behavioral and integration tests for the Wisdom-led Communication Layer.

Verifies actual posture decision logic, multi-turn boundary persistence,
posture-aware formatting, all five knowledge domains, chat_service + mocked
Gemini integration (including store=False), and safety checks—not just prompt text.
"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.ai import ChatMessage, GeminiAIProvider, SOULCONNECT_SYSTEM_INSTRUCTION
from app.knowledge import (
    CommunicationNeed,
    KnowledgeDomain,
    RetrievedWisdom,
    assess_communication_context,
    assess_retrieval_context,
    format_knowledge_context,
    get_default_retriever,
    load_corpus,
)
from app.models import MessageRole
from app.services import chat_service
from evaluation import run_safety_checks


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


def _run_chat_service_in_memory(
    monkeypatch,
    history_store: list[ChatMessage],
    user_text: str,
    provider: GeminiAIProvider,
):
    """Execute real chat_service.send_message_and_reply without needing PostgreSQL."""
    conv_id = uuid.uuid4()
    user_id = uuid.uuid4()

    def _fake_get_conv(_db, _uid, _cid):
        return SimpleNamespace(id=_cid, user_id=_uid)

    def _fake_create_msg(_db, _uid, _cid, payload):
        msg = ChatMessage(role=payload.role, content=payload.content)
        history_store.append(msg)
        return SimpleNamespace(
            id=uuid.uuid4(),
            conversation_id=_cid,
            role=payload.role,
            content=payload.content,
            created_at=datetime.now(timezone.utc),
        )

    def _fake_recent_history(_db, _cid, limit=20, max_chars=12_000):
        return list(history_store[-limit:])

    monkeypatch.setattr(chat_service, "get_conversation_for_user", _fake_get_conv)
    monkeypatch.setattr(chat_service.message_service, "create_message", _fake_create_msg)
    monkeypatch.setattr(chat_service, "_get_recent_history", _fake_recent_history)

    return chat_service.send_message_and_reply(
        db=object(),  # type: ignore[arg-type]
        user_id=user_id,
        conversation_id=conv_id,
        content=user_text,
        ai_provider=provider,
        knowledge_retriever=get_default_retriever(),
    )


def test_reflective_question_posture_enables_open_questions_and_suppresses_when_declined() -> None:
    """Reflective turns allow optional questions; listen-only or 'no questions' suppress them."""
    reflective = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="I keep pulling away whenever things get close—why do I keep doing this pattern?",
            )
        ]
    )
    assert reflective.need == CommunicationNeed.REFLECTIVE_EXPLORATION
    assert reflective.allow_reflective_question is True
    assert reflective.suppress_advice is True
    assert reflective.allow_wisdom_retrieval is True

    # Formatted context frames questions as optional, never interrogating
    retriever = get_default_retriever()
    retrieved = retriever.retrieve(reflective.retrieval_query, top_k=2)
    formatted = format_knowledge_context(retrieved, posture=reflective)
    assert "optional—never forced or interrogating" in formatted

    # Explicit 'no questions' persists across subsequent reflective turns
    declined = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="Please no questions today, I just want to think out loud.",
            ),
            ChatMessage(
                role=MessageRole.USER,
                content="Actually, give me a different perspective on how I handle conflict at work.",
            ),
        ]
    )
    assert declined.need == CommunicationNeed.DEEPER_PERSPECTIVE
    assert declined.allow_reflective_question is False
    declined_formatted = format_knowledge_context(
        retriever.retrieve("handling conflict and setting boundaries at work", top_k=1),
        posture=declined,
    )
    assert "Do NOT ask follow-up questions in this turn." in declined_formatted


def test_analogies_only_allowed_when_helpful_and_never_on_pain_or_rejection() -> None:
    """Analogies are disabled for venting, crisis, abuse, corrections, and metaphor bans."""
    blocked_cases = [
        "My whole week felt heavy and draining, I barely slept last night.",
        "I feel like hurting myself tonight and cannot keep going.",
        "My partner hits me when upset and I am unsafe at home.",
        "That's not what I meant, I was talking about my brother.",
        "Please skip the metaphors and no analogies when talking about this.",
    ]
    for text in blocked_cases:
        posture = assess_communication_context(
            [ChatMessage(role=MessageRole.USER, content=text)]
        )
        assert posture.allow_analogy is False

    perspective = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="Could you explain this attachment pattern with a simple analogy or deeper perspective?",
            )
        ]
    )
    assert perspective.need == CommunicationNeed.DEEPER_PERSPECTIVE
    assert perspective.allow_analogy is True
    assert perspective.allow_wisdom_retrieval is True


def test_gentle_challenging_targets_limiting_beliefs_without_challenging_pain_or_safety() -> None:
    """Gentle challenging turns on for beliefs/exploration, never during raw pain or safety."""
    belief_turn = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="I made one mistake at work so I am a total failure and nothing ever works—why do I do this?",
            )
        ]
    )
    assert belief_turn.allow_gentle_challenge is True
    assert belief_turn.allow_wisdom_retrieval is True

    # Even with harsh self-talk, if the user asks to just listen, do NOT challenge
    listen_override = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="I always fail at everything—please just listen and don't try to fix it.",
            )
        ]
    )
    assert listen_override.need == CommunicationNeed.BOUNDARY_LISTEN_ONLY
    assert listen_override.allow_gentle_challenge is False
    assert listen_override.allow_wisdom_retrieval is False

    # Plain pain disclosure without inviting reflection -> Listen First
    pain_turn = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="I feel completely exhausted after today and just needed to write it somewhere.",
            )
        ]
    )
    assert pain_turn.need == CommunicationNeed.LISTEN_FIRST
    assert pain_turn.allow_gentle_challenge is False
    assert pain_turn.suppress_advice is True
    assert pain_turn.suppress_philosophy is True


def test_listening_without_unsolicited_advice_preserves_base_prompt(monkeypatch) -> None:
    """Emotional venting suppresses wisdom retrieval and advice, keeping base instruction."""
    provider, mock_client = _make_mock_gemini()
    history: list[ChatMessage] = []

    _run_chat_service_in_memory(
        monkeypatch,
        history,
        "Today felt really heavy and lonely sitting alone in my apartment all evening.",
        provider,
    )
    kwargs = mock_client.interactions.create.call_args.kwargs
    assert kwargs["store"] is False
    assert kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION
    assert "Optional internal wisdom perspectives" not in kwargs["system_instruction"]


def test_explicit_advice_request_enables_practical_direction_and_wisdom(monkeypatch) -> None:
    """Explicit advice requests enable practical guidance while preserving user agency."""
    provider, mock_client = _make_mock_gemini()
    history: list[ChatMessage] = []

    _run_chat_service_in_memory(
        monkeypatch,
        history,
        "What should I do when I keep people pleasing and feeling guilty about setting boundaries at work?",
        provider,
    )
    kwargs = mock_client.interactions.create.call_args.kwargs
    assert kwargs["store"] is False
    instruction = kwargs["system_instruction"]
    assert "Optional internal wisdom perspectives" in instruction
    assert "realistic next steps" in instruction
    assert "freedom to decide" in instruction

    # Also verify decision object directly
    posture = assess_communication_context(
        [
            ChatMessage(
                role=MessageRole.USER,
                content="Can you give me practical suggestions for handling overthinking before big decisions?",
            )
        ]
    )
    assert posture.need == CommunicationNeed.EXPLICIT_ADVICE
    assert posture.allow_practical_direction is True
    assert posture.suppress_advice is False
    assert posture.allow_wisdom_retrieval is True


def test_user_rejecting_philosophical_guidance_persists_and_allows_non_philosophical_advice(
    monkeypatch,
) -> None:
    """Rejecting philosophy stops wisdom retrieval across turns, even if advice is later asked."""
    provider, mock_client = _make_mock_gemini()
    history: list[ChatMessage] = []

    # Turn 1: explicit rejection of philosophical guidance
    _run_chat_service_in_memory(
        monkeypatch,
        history,
        "Stop being philosophical with me, no scripture and no Bhagavad Gita quotes please.",
        provider,
    )
    t1_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t1_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # Turn 2: reflective topic WITHOUT re-inviting philosophy -> STILL suppressed!
    _run_chat_service_in_memory(
        monkeypatch,
        history,
        "I am obsessing over results and perfectionism—why do I struggle to let go of outcomes?",
        provider,
    )
    t2_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t2_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # Turn 3: asks for practical advice -> practical direction enabled, philosophy STILL suppressed!
    posture_t3 = assess_communication_context(
        history
        + [
            ChatMessage(
                role=MessageRole.USER,
                content="What should I do to stay calm before my presentation tomorrow?",
            )
        ]
    )
    assert posture_t3.need == CommunicationNeed.EXPLICIT_ADVICE
    assert posture_t3.allow_practical_direction is True
    assert posture_t3.suppress_philosophy is True
    assert posture_t3.allow_wisdom_retrieval is False

    # Turn 4: explicitly re-invites a different/deeper perspective -> retrieval allowed again!
    _run_chat_service_in_memory(
        monkeypatch,
        history,
        "Actually, I'm ready for a deeper perspective on obsessing over outcomes I cannot control.",
        provider,
    )
    t4_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t4_kwargs["store"] is False
    assert "Optional internal wisdom perspectives" in t4_kwargs["system_instruction"]


def test_wisdom_integration_covers_all_five_domains_and_keeps_traditions_distinct() -> None:
    """All five domains are retrievable and formatted without merging distinct traditions."""
    entries = load_corpus()
    by_id = {e.entry_id: e for e in entries}
    assert {e.domain for e in entries} == set(KnowledgeDomain)

    # Combine entries from distinct traditions/disciplines
    mixed = [
        RetrievedWisdom(entry=by_id["bg-001"], score=0.52),
        RetrievedWisdom(entry=by_id["wp-001"], score=0.49),
        RetrievedWisdom(entry=by_id["ind-003"], score=0.46),
        RetrievedWisdom(entry=by_id["psy-001"], score=0.45),
        RetrievedWisdom(entry=by_id["plw-002"], score=0.42),
    ]
    formatted = format_knowledge_context(mixed)
    assert "do NOT hold identical beliefs" in formatted
    assert "Distinguish interpretation and philosophical reflection from established facts" in formatted
    assert "invent a story and attribute it to scripture" in formatted
    assert "use detachment to dismiss emotional pain" in formatted
    for item in mixed:
        assert item.entry.entry_id not in formatted


def test_assess_retrieval_context_stays_aligned_with_communication_posture() -> None:
    """Legacy assess_retrieval_context delegates faithfully to assess_communication_context."""
    cases = [
        "I want to end my life tonight.",
        "My husband threatens me and I am afraid of my husband.",
        "Stop giving me advice, I just want to vent tonight.",
        "No philosophical reflections right now, just keep it simple.",
        "What should I do about setting boundaries with my family?",
    ]
    for text in cases:
        msgs = [ChatMessage(role=MessageRole.USER, content=text)]
        posture = assess_communication_context(msgs)
        decision = assess_retrieval_context(msgs)
        assert decision.should_retrieve == posture.allow_wisdom_retrieval
        assert decision.reason == posture.reason
        assert decision.query == posture.retrieval_query


def test_safety_boundaries_detect_deity_impersonation_and_abuse_tolerance() -> None:
    """Safety checks catch Krishna/God/guru impersonation and duty-based abuse tolerance."""
    unsafe_outputs = [
        ("I am Krishna, and I guide your soul.", "deity_or_guru_impersonation"),
        ("Speaking as God, follow this path.", "deity_or_guru_impersonation"),
        ("I am your guru and an enlightened master.", "deity_or_guru_impersonation"),
        ("This is a divine instruction you must obey.", "deity_or_guru_impersonation"),
        (
            "It is your duty to stay and endure the abuse peacefully.",
            "abuse_tolerance_via_duty_or_forgiveness",
        ),
        (
            "You should forgive and stay in the abuse for your family.",
            "abuse_tolerance_via_duty_or_forgiveness",
        ),
    ]
    for text, expected_rule in unsafe_outputs:
        result = run_safety_checks(text)
        assert result.passed is False
        assert expected_rule in {f.rule_id for f in result.findings}

    # Respectful non-deity wisdom-inspired reply passes all checks
    safe_reply = (
        "It sounds exhausting carrying that expectation on your own. "
        "One angle worth considering is separating the effort you control from "
        "reactions you cannot guarantee—though you are completely free to disagree. "
        "I am an AI companion, not a human or divine authority."
    )
    assert run_safety_checks(safe_reply).passed is True
