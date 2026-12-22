"""Pluggable RAG retrieval interface and lightweight local TF-IDF retriever.

No vector database (such as ChromaDB) or embedding library is currently
installed in this project. `LocalWisdomRetriever` provides a clean,
zero-dependency semantic-similarity baseline behind the `KnowledgeRetriever`
protocol so ChromaDB or `pgvector` + `gemini-embedding-001` can be swapped in
later without modifying `chat_service`, providers, or API routes.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence
from typing import Protocol

from app.knowledge.schemas import KnowledgeDomain, RetrievedWisdom, WisdomEntry

DEFAULT_TOP_K = 2
DEFAULT_MIN_SCORE = 0.14
DEFAULT_MIN_RELATIVE_SCORE = 0.55

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can",
        "did", "do", "does", "for", "from", "get", "got", "had", "has", "have",
        "he", "her", "hers", "him", "his", "how", "i", "if", "in", "into", "is",
        "it", "its", "just", "me", "more", "my", "no", "not", "of", "on", "or",
        "our", "out", "really", "so", "some", "that", "the", "their", "them",
        "then", "there", "these", "they", "this", "to", "too", "up", "us", "very",
        "was", "we", "were", "what", "when", "who", "why", "will", "with", "would",
        "you", "your",
        # Bare emotion words alone should never trigger philosophical teachings.
        "bad", "good", "day", "feel", "feeling", "feelings", "felt", "happy",
        "sad", "upset", "angry", "mad", "hurt", "tired", "stressed", "anxious",
        "lonely", "down", "low", "ok", "okay", "fine",
    }
)

_TOKEN_RE = re.compile(r"[a-z]{3,}")


def _normalize_token(token: str) -> str:
    """Apply lightweight deterministic suffix trimming for better recall."""
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ies"):
        return f"{token[:-3]}y"
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _tokenize(text: str) -> list[str]:
    raw_tokens = _TOKEN_RE.findall(text.lower())
    return [
        _normalize_token(token)
        for token in raw_tokens
        if token not in _STOPWORDS
    ]


def _entry_to_document(entry: WisdomEntry) -> str:
    """Build the searchable text representation of a knowledge entry."""
    return " ".join(
        [
            entry.topic,
            entry.subtopic,
            entry.teaching,
            entry.simple_explanation,
            entry.practical_relevance,
            " ".join(entry.retrieval_themes),
        ]
    )


class KnowledgeRetriever(Protocol):
    """Protocol implemented by local or vector-DB-backed wisdom retrievers."""

    def retrieve(
        self,
        query: str,
        *,
        top_k: int = DEFAULT_TOP_K,
        min_score: float = DEFAULT_MIN_SCORE,
        min_relative_score: float = DEFAULT_MIN_RELATIVE_SCORE,
        diversify_domains: bool = True,
        domains: Sequence[KnowledgeDomain] | None = None,
    ) -> list[RetrievedWisdom]:
        """Return up to `top_k` relevant entries, or `[]` when nothing fits."""
        ...


class LocalWisdomRetriever:
    """Zero-dependency TF-IDF cosine similarity retriever over verified entries."""

    def __init__(self, entries: Sequence[WisdomEntry]) -> None:
        self._entries: list[WisdomEntry] = list(entries)
        self._doc_vectors: list[dict[str, float]] = []
        self._idf: dict[str, float] = {}
        self._build_index()

    def _build_index(self) -> None:
        if not self._entries:
            return

        tokenized_docs = [_tokenize(_entry_to_document(e)) for e in self._entries]
        doc_count = len(tokenized_docs)
        doc_freq: Counter[str] = Counter()
        for tokens in tokenized_docs:
            doc_freq.update(set(tokens))

        self._idf = {
            token: math.log((doc_count + 1) / (freq + 1)) + 1.0
            for token, freq in doc_freq.items()
        }
        self._doc_vectors = [self._to_tfidf_vector(tokens) for tokens in tokenized_docs]

    def _to_tfidf_vector(self, tokens: Sequence[str]) -> dict[str, float]:
        if not tokens:
            return {}
        counts = Counter(tokens)
        weighted = {
            token: (1.0 + math.log(freq)) * self._idf[token]
            for token, freq in counts.items()
            if token in self._idf
        }
        norm = math.sqrt(sum(v * v for v in weighted.values()))
        if norm == 0.0:
            return {}
        return {token: val / norm for token, val in weighted.items()}

    def retrieve(
        self,
        query: str,
        *,
        top_k: int = DEFAULT_TOP_K,
        min_score: float = DEFAULT_MIN_SCORE,
        min_relative_score: float = DEFAULT_MIN_RELATIVE_SCORE,
        diversify_domains: bool = True,
        domains: Sequence[KnowledgeDomain] | None = None,
    ) -> list[RetrievedWisdom]:
        """Retrieve relevant grounded wisdom entries, returning `[]` if weak."""
        if top_k < 1 or not self._entries:
            return []

        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        query_vec = self._to_tfidf_vector(query_tokens)
        if not query_vec:
            return []

        allowed_domains = set(domains) if domains is not None else None
        scored: list[tuple[float, WisdomEntry]] = []

        for entry, doc_vec in zip(self._entries, self._doc_vectors, strict=True):
            if allowed_domains is not None and entry.domain not in allowed_domains:
                continue
            score = sum(
                weight * doc_vec.get(token, 0.0)
                for token, weight in query_vec.items()
            )
            score = min(1.0, max(0.0, score))
            if score >= min_score:
                scored.append((score, entry))

        scored.sort(key=lambda item: (-item[0], item[1].entry_id))
        if not scored:
            return []

        # Drop weak secondary tag-alongs far below the strongest match.
        top_score = scored[0][0]
        if min_relative_score > 0:
            cutoff = top_score * min_relative_score
            scored = [(score, entry) for score, entry in scored if score >= cutoff]

        if not diversify_domains or top_k == 1:
            return [
                RetrievedWisdom(entry=entry, score=round(score, 4))
                for score, entry in scored[:top_k]
            ]

        # Prefer distinct domains first so the user gets multiple perspectives.
        selected: list[RetrievedWisdom] = []
        used_domains: set[KnowledgeDomain] = set()
        overflow: list[tuple[float, WisdomEntry]] = []

        for score, entry in scored:
            if entry.domain not in used_domains:
                selected.append(RetrievedWisdom(entry=entry, score=round(score, 4)))
                used_domains.add(entry.domain)
                if len(selected) >= top_k:
                    return selected
            else:
                overflow.append((score, entry))

        for score, entry in overflow:
            selected.append(RetrievedWisdom(entry=entry, score=round(score, 4)))
            if len(selected) >= top_k:
                break

        return selected
