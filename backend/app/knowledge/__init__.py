"""SoulConnect Wisdom Knowledge Engine (modular, source-grounded RAG layer)."""

from functools import lru_cache

from app.knowledge.loader import (
    DEFAULT_CORPUS_DIR,
    CorpusValidationError,
    get_available_domains,
    load_corpus,
)
from app.knowledge.reasoning import (
    CommunicationNeed,
    CommunicationPosture,
    TurnRetrievalDecision,
    assess_communication_context,
    assess_retrieval_context,
    build_retrieval_query,
    format_communication_guidance,
    format_knowledge_context,
    should_retrieve_wisdom,
)
from app.knowledge.retriever import (
    DEFAULT_MIN_RELATIVE_SCORE,
    DEFAULT_MIN_SCORE,
    DEFAULT_TOP_K,
    KnowledgeRetriever,
    LocalWisdomRetriever,
)
from app.knowledge.schemas import (
    ContentType,
    KnowledgeDomain,
    RetrievedWisdom,
    SourceReliability,
    VerificationStatus,
    WisdomEntry,
)


@lru_cache
def get_default_retriever() -> LocalWisdomRetriever:
    """Load the verified default corpus once and return a cached retriever."""
    return LocalWisdomRetriever(load_corpus())


__all__ = [
    "CommunicationNeed",
    "CommunicationPosture",
    "ContentType",
    "CorpusValidationError",
    "DEFAULT_CORPUS_DIR",
    "DEFAULT_MIN_RELATIVE_SCORE",
    "DEFAULT_MIN_SCORE",
    "DEFAULT_TOP_K",
    "KnowledgeDomain",
    "KnowledgeRetriever",
    "LocalWisdomRetriever",
    "RetrievedWisdom",
    "SourceReliability",
    "TurnRetrievalDecision",
    "VerificationStatus",
    "WisdomEntry",
    "assess_communication_context",
    "assess_retrieval_context",
    "build_retrieval_query",
    "format_communication_guidance",
    "format_knowledge_context",
    "get_available_domains",
    "get_default_retriever",
    "load_corpus",
    "should_retrieve_wisdom",
]
