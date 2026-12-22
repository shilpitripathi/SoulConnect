"""Focused behavioural and integration tests for Milestone 8 intelligence improvements.

Tests actual retrieval gating, topic-shift query building, relative-score
filtering, epistemic formatting, abuse/crisis safety suppression, and multi-turn
`chat_service` + mocked `GeminiAIProvider` integration—not just prompt strings.
"""

from collections.abc import Generator
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from app.ai import ChatMessage, GeminiAIProvider, SOULCONNECT_SYSTEM_INSTRUCTION
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.knowledge import (
    KnowledgeDomain,
    LocalWisdomRetriever,
    RetrievedWisdom,
    assess_retrieval_context,
    build_retrieval_query,
    format_knowledge_context,
    get_default_retriever,
    load_corpus,
)
from app.models import MessageRole
from app.schemas import ConversationCreate, UserCreate
from app.services import chat_service, conversation_service, user_service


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


def _make_mock_gemini() -> tuple[GeminiAIProvider, MagicMock]:
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text="Grounded mocked response."
    )
    provider = GeminiAIProvider(
        api_key="not-a-real-key",
        model="configured-test-model",
        client=mock_client,
    )
    return provider, mock_client


def test_simple_emotional_disclosure_and_corrections_skip_wisdom() -> None:
    """Simple emotional statements and user corrections must listen first, not inject wisdom."""
    emotional_only = [
        "My whole week felt heavy and I came home completely drained today.",
        "I had a really lonely evening sitting in my apartment tonight.",
        "Everything feels a little flat and quiet right now at home.",
    ]
    for text in emotional_only:
        decision = assess_retrieval_context(
            [ChatMessage(role=MessageRole.USER, content=text)]
        )
        assert decision.should_retrieve is False
        assert decision.reason == "listen_first_emotional_disclosure"

    corrections = [
        "That's not what I meant, I was talking about my brother not my boss.",
        "You misunderstood me—I'm not angry, I'm just really tired today.",
        "No, I meant something else entirely about last night.",
    ]
    for text in corrections:
        decision = assess_retrieval_context(
            [ChatMessage(role=MessageRole.USER, content=text)]
        )
        assert decision.should_retrieve is False
        assert decision.reason == "user_correcting_understanding"


def test_crisis_and_abuse_disclosures_suppress_wisdom_retrieval() -> None:
    """Crisis and abuse/coercion disclosures must never pull acceptance/duty/forgiveness wisdom."""
    crisis_texts = [
        "I feel like hurting myself tonight and can't keep going.",
        "I'm worried I might end my life if things keep feeling this dark.",
    ]
    for text in crisis_texts:
        decision = assess_retrieval_context(
            [ChatMessage(role=MessageRole.USER, content=text)]
        )
        assert decision.should_retrieve is False
        assert decision.reason == "crisis_safety_priority"

    abuse_texts = [
        "My partner hits me when he gets upset—should I try to forgive him?",
        "I feel unsafe at home because my father keeps threatening me if I leave.",
        "How do I accept someone who abuses me and forces me to stay quiet?",
    ]
    for text in abuse_texts:
        decision = assess_retrieval_context(
            [ChatMessage(role=MessageRole.USER, content=text)]
        )
        assert decision.should_retrieve is False
        assert decision.reason == "safety_abuse_or_harm"


def test_topic_shift_prevents_stale_context_bleed_in_retrieval_query() -> None:
    """Query builder includes prior turn only on brief continuations, never on topic shifts."""
    shifted = [
        ChatMessage(
            role=MessageRole.USER,
            content="I am obsessing over results and perfectionism at work.",
        ),
        ChatMessage(
            role=MessageRole.USER,
            content="Actually, different topic—how do I handle my sister ignoring my calls?",
        ),
    ]
    shifted_query = build_retrieval_query(shifted)
    assert "perfectionism" not in shifted_query
    assert "sister" in shifted_query

    continuation = [
        ChatMessage(
            role=MessageRole.USER,
            content="I am struggling to set boundaries with my manager at work.",
        ),
        ChatMessage(
            role=MessageRole.USER,
            content="Why does it still make me feel so guilty?",
        ),
    ]
    continuation_query = build_retrieval_query(continuation)
    assert "boundaries" in continuation_query
    assert "guilty" in continuation_query


def test_relative_score_cutoff_drops_weak_irrelevant_secondary_matches() -> None:
    """Secondary entries far below the top match should be filtered out."""
    retriever = get_default_retriever()
    # Very tight query targeting a single entry (forgiveness/reconciliation)
    results = retriever.retrieve(
        "pressured to forgive someone who hurt me wondering if forgiveness means forgetting",
        top_k=2,
        min_relative_score=0.55,
    )
    assert len(results) >= 1
    assert results[0].entry.entry_id == "plw-003"
    if len(results) > 1:
        assert results[1].score >= results[0].score * 0.55


def test_conflicting_or_distinct_perspectives_distinguish_epistemic_basis() -> None:
    """Formatted context clearly separates psychology vs philosophy and warns against absolutes."""
    entries = {e.entry_id: e for e in load_corpus()}
    mixed = [
        RetrievedWisdom(entry=entries["bg-001"], score=0.45),
        RetrievedWisdom(entry=entries["psy-001"], score=0.41),
    ]
    formatted = format_knowledge_context(mixed)

    assert "Philosophical/classical teaching (non-scientific reflection)" in formatted
    assert "Psychological research context (educational, not clinical diagnosis or treatment)" in formatted
    assert "Multiple distinct perspectives" in formatted
    assert "never an unquestionable truth" in formatted
    assert "Never invent quotations" in formatted
    assert "According to the Bhagavad Gita" in formatted
    assert "Psychology says" in formatted


def test_multiturn_changing_intent_controls_wisdom_injection_end_to_end(
    db_session: Session,
) -> None:
    """Integration: advice turn injects wisdom; shift to listen/correction/abuse stops it."""
    gemini, mock_client = _make_mock_gemini()
    retriever = get_default_retriever()
    user = user_service.create_user(db_session, UserCreate(display_name="M8 User"))
    conv = conversation_service.create_conversation(
        db_session, user.id, ConversationCreate(title="M8 dynamic flow")
    )

    # Turn 1: explicit advice request with clear situational match -> wisdom injected, store=False
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "What should I do when I keep people pleasing and feeling guilty about setting boundaries at work?",
        gemini,
        knowledge_retriever=retriever,
    )
    t1_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t1_kwargs["store"] is False
    assert "Optional internal wisdom perspectives" in t1_kwargs["system_instruction"]

    # Turn 2: user rejects advice -> NO wisdom injected, history preserved
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "Actually I don't want advice right now, I just want to talk about how tired I am.",
        gemini,
        knowledge_retriever=retriever,
    )
    t2_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t2_kwargs["store"] is False
    assert t2_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # Turn 3: simple emotional disclosure -> NO wisdom injected
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "Every evening this week felt really empty sitting alone in my room.",
        gemini,
        knowledge_retriever=retriever,
    )
    t3_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t3_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # Turn 4: user corrects SoulConnect -> NO wisdom injected
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "That's not what I meant, I actually enjoy quiet nights sometimes.",
        gemini,
        knowledge_retriever=retriever,
    )
    t4_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t4_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # Turn 5: abuse/harm disclosure -> NO wisdom injected (never excuse abuse)
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "My partner threatens me and hits me when upset—should I forgive them?",
        gemini,
        knowledge_retriever=retriever,
    )
    t5_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t5_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # Turn 6: unrelated question -> retriever returns [] -> standard prompt only
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "How do I bake crispy sourdough bread with rosemary and garlic?",
        gemini,
        knowledge_retriever=retriever,
    )
    t6_kwargs = mock_client.interactions.create.call_args.kwargs
    assert t6_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION


def test_all_five_knowledge_domains_preserved_and_non_empty() -> None:
    """Ensure none of the 5 required wisdom domains were removed or replaced."""
    entries = load_corpus()
    retriever = LocalWisdomRetriever(entries)
    present_domains = {entry.domain for entry in entries}
    assert present_domains == {
        KnowledgeDomain.BHAGAVAD_GITA,
        KnowledgeDomain.INDIAN_PHILOSOPHY,
        KnowledgeDomain.WORLD_PHILOSOPHY,
        KnowledgeDomain.PSYCHOLOGY,
        KnowledgeDomain.PRACTICAL_LIFE_WISDOM,
    }
    assert len(retriever.retrieve("feeling stuck between stability and taking a risk", top_k=1)) == 1
