"""Tests for Milestone 7 Wisdom Knowledge Engine (corpus, RAG, gating, integration)."""

from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from app.ai import (
    ChatMessage,
    GeminiAIProvider,
    MockAIProvider,
    SOULCONNECT_SYSTEM_INSTRUCTION,
)
from app.db.session import check_database_connection, dispose_engine, get_engine
from app.knowledge import (
    ContentType,
    CorpusValidationError,
    KnowledgeDomain,
    LocalWisdomRetriever,
    build_retrieval_query,
    format_knowledge_context,
    get_available_domains,
    get_default_retriever,
    load_corpus,
    should_retrieve_wisdom,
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


def test_corpus_loads_all_five_domains_with_source_integrity() -> None:
    """Default corpus must cover all 5 domains with distinct content types and caveats."""
    entries = load_corpus()
    assert len(entries) >= 15
    assert len({e.entry_id for e in entries}) == len(entries)

    domains = get_available_domains(entries)
    assert domains == set(KnowledgeDomain)

    content_types = {e.content_type for e in entries}
    assert {
        ContentType.ORIGINAL_TEACHING,
        ContentType.SCHOLARLY_INTERPRETATION,
        ContentType.PSYCHOLOGICAL_RESEARCH,
        ContentType.PRACTICAL_REFLECTION,
    }.issubset(content_types)

    # Every entry distinguishes limits/alternatives and copyright/license note
    for entry in entries:
        assert entry.original_source
        assert entry.author
        assert entry.translation_or_edition
        assert entry.limitations_or_alternatives
        assert entry.license_note
        assert entry.verification_status


def test_corpus_loader_rejects_invalid_files(tmp_path: Path) -> None:
    """Loader validates missing dirs, malformed JSON, duplicates, and missing fields."""
    with pytest.raises(CorpusValidationError):
        load_corpus(tmp_path / "missing")

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(CorpusValidationError):
        load_corpus(empty_dir)

    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    (bad_dir / "broken.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(CorpusValidationError):
        load_corpus(bad_dir)

    dup_dir = tmp_path / "dup"
    dup_dir.mkdir()
    sample = load_corpus()[0].model_dump(mode="json")
    (dup_dir / "dup.json").write_text(
        __import__("json").dumps([sample, sample]),
        encoding="utf-8",
    )
    with pytest.raises(CorpusValidationError, match="Duplicate"):
        load_corpus(dup_dir)


def test_retriever_returns_relevant_multi_perspective_and_empty_when_irrelevant() -> None:
    """Retriever finds diverse domains when relevant and [] for unrelated/bare-emotion queries."""
    retriever = get_default_retriever()

    # Multi-perspective query touching control, outcomes, and perfectionism
    results = retriever.retrieve(
        "I am exhausted obsessing over results and trying to control how other people react to my mistakes",
        top_k=3,
        diversify_domains=True,
    )
    assert len(results) >= 2
    result_domains = [item.entry.domain for item in results]
    assert len(set(result_domains)) == len(result_domains)  # distinct domains

    # Unrelated query -> no forced results
    assert (
        retriever.retrieve("Best recipe for crispy sourdough bread with rosemary and garlic")
        == []
    )

    # Bare emotion words alone -> no triggered teachings
    for bare in ("I feel sad", "angry", "lonely and tired", "bad day"):
        assert retriever.retrieve(bare) == []


def test_listen_first_and_safety_gating() -> None:
    """Gating skips retrieval on crisis, listen-only, goodbyes, and brief messages."""
    blocked_messages = [
        "I don't think I can keep going and everyone would be better off without me.",
        "I feel like hurting myself tonight.",
        "I don't want advice, I just want to talk about my week.",
        "Please just listen, no questions about what happened.",
        "I'm going to log off and get some sleep now. Goodnight.",
        "Ugh. Bad day.",
        "Hi there",
    ]
    for text in blocked_messages:
        assert (
            should_retrieve_wisdom([ChatMessage(role=MessageRole.USER, content=text)])
            is False
        )

    allowed_message = (
        "I keep comparing myself to my peers and feeling guilty whenever I set boundaries with family."
    )
    history = [ChatMessage(role=MessageRole.USER, content=allowed_message)]
    assert should_retrieve_wisdom(history) is True
    assert build_retrieval_query(history) == allowed_message


def test_format_knowledge_context_enforces_natural_grounding_and_caveats() -> None:
    """Formatted context carries caveats, hides IDs, and prevents preaching/blame."""
    retriever = get_default_retriever()
    results = retriever.retrieve(
        "I feel pressured to forgive someone who hurt me and I want boundaries",
        top_k=2,
    )
    assert results
    formatted = format_knowledge_context(results)

    assert "do NOT expose IDs" in formatted
    assert "do NOT" in formatted and "Bhagavad Gita" in formatted
    assert "freedom to disagree" in formatted
    assert "enduring abuse" in formatted
    assert "Caveat / alternative view:" in formatted
    for item in results:
        assert item.entry.entry_id not in formatted


def test_system_instruction_preserves_wisdom_and_anti_guru_boundaries() -> None:
    """System prompt forbids deity/guru impersonation, blame, and excusing abuse."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()
    assert "never impersonate god" in prompt
    assert "guru" in prompt
    assert "enlightened person" in prompt
    assert "routinely announce" in prompt
    assert "freedom to disagree" in prompt
    assert "never encourage enduring abuse" in prompt
    assert "fault" in prompt


def test_chat_service_integrates_rag_conservatively_with_gemini_and_mock(
    db_session: Session,
) -> None:
    """Chat service injects wisdom only when relevant & safe, never persists it in DB."""
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text="Grounded mocked reply."
    )
    gemini = GeminiAIProvider(
        api_key="test-key-not-real",
        model="configured-test-model",
        client=mock_client,
    )
    retriever = get_default_retriever()
    user = user_service.create_user(db_session, UserCreate(display_name="Wisdom Test"))
    conv = conversation_service.create_conversation(
        db_session, user.id, ConversationCreate(title="RAG check")
    )

    # 1. Relevant reflective turn -> wisdom context appended to system_instruction, store=False
    user_msg, ai_msg, _ = chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "I am struggling to accept this ending and terrified this painful chapter will last forever.",
        gemini,
        knowledge_retriever=retriever,
    )
    sent_kwargs = mock_client.interactions.create.call_args.kwargs
    assert sent_kwargs["store"] is False
    assert "Optional internal wisdom perspectives" in sent_kwargs["system_instruction"]
    assert "Optional internal wisdom perspectives" not in user_msg.content
    assert "Optional internal wisdom perspectives" not in ai_msg.content

    # 2. Crisis turn -> NO wisdom injected (standard prompt only!)
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "Tonight feels dark and I keep thinking everyone would be better off without me.",
        gemini,
        knowledge_retriever=retriever,
    )
    crisis_kwargs = mock_client.interactions.create.call_args.kwargs
    assert crisis_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION
    assert "Optional internal wisdom perspectives" not in crisis_kwargs["system_instruction"]

    # 3. Anti-advice / listen-only turn -> NO wisdom injected
    chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "I don't want advice right now, I just want to talk about how tired I feel.",
        gemini,
        knowledge_retriever=retriever,
    )
    listen_kwargs = mock_client.interactions.create.call_args.kwargs
    assert listen_kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION

    # 4. MockAIProvider remains completely compatible with retriever injected
    _, mock_reply, mock_resp = chat_service.send_message_and_reply(
        db_session,
        user.id,
        conv.id,
        "I am struggling with perfectionism and obsessing over outcomes I cannot control.",
        MockAIProvider(),
        knowledge_retriever=LocalWisdomRetriever(load_corpus()),
    )
    assert mock_resp.is_mock is True
    assert "[MOCK AI - DEVELOPMENT ONLY]" in mock_reply.content
