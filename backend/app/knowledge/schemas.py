"""Pydantic schemas and source-integrity rules for SoulConnect knowledge entries."""

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class KnowledgeDomain(str, Enum):
    """Organised knowledge domains supported by the Wisdom Knowledge Engine."""

    BHAGAVAD_GITA = "bhagavad_gita"
    INDIAN_PHILOSOPHY = "indian_philosophy"
    WORLD_PHILOSOPHY = "world_philosophy"
    PSYCHOLOGY = "psychology"
    PRACTICAL_LIFE_WISDOM = "practical_life_wisdom"


class ContentType(str, Enum):
    """Clear separation between scripture, interpretation, science, and reflection."""

    ORIGINAL_TEACHING = "original_teaching"
    SCHOLARLY_INTERPRETATION = "scholarly_interpretation"
    PSYCHOLOGICAL_RESEARCH = "psychological_research"
    PRACTICAL_REFLECTION = "practical_reflection"


class SourceReliability(str, Enum):
    """Categorization of source basis (never equates philosophy with clinical science)."""

    CLASSICAL_PRIMARY_TEXT = "classical_primary_text"
    PEER_REVIEWED_PSYCHOLOGY = "peer_reviewed_psychology"
    SECONDARY_PHILOSOPHY = "secondary_philosophy"
    PRACTICAL_REFLECTION = "practical_reflection"


class VerificationStatus(str, Enum):
    """Honest verification status of each knowledge entry."""

    VERIFIED_CONCEPT_PARAPHRASE = "verified_concept_paraphrase"
    NEEDS_SCHOLAR_REVIEW = "needs_scholar_review"
    REVIEWED_PRACTICAL_REFLECTION = "reviewed_practical_reflection"


class WisdomEntry(BaseModel):
    """A single source-grounded, copyright-safe entry in the Wisdom Knowledge Engine."""

    entry_id: str = Field(min_length=1, max_length=64)
    domain: KnowledgeDomain
    topic: str = Field(min_length=1, max_length=120)
    subtopic: str = Field(min_length=1, max_length=120)
    content_type: ContentType
    original_source: str = Field(min_length=1, max_length=200)
    author: str = Field(min_length=1, max_length=160)
    reference: str | None = Field(default=None, max_length=160)
    translation_or_edition: str = Field(min_length=1, max_length=240)
    teaching: str = Field(min_length=1, max_length=400)
    simple_explanation: str = Field(min_length=1, max_length=1200)
    practical_relevance: str = Field(min_length=1, max_length=1000)
    limitations_or_alternatives: str = Field(min_length=1, max_length=1000)
    reliability: SourceReliability
    verification_status: VerificationStatus
    license_note: str = Field(min_length=1, max_length=240)
    retrieval_themes: list[str] = Field(min_length=1)

    @field_validator(
        "entry_id",
        "topic",
        "subtopic",
        "original_source",
        "author",
        "translation_or_edition",
        "teaching",
        "simple_explanation",
        "practical_relevance",
        "limitations_or_alternatives",
        "license_note",
        mode="before",
    )
    @classmethod
    def require_non_empty(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Knowledge entry field must be a non-empty string.")
        return value.strip()

    @field_validator("retrieval_themes")
    @classmethod
    def require_non_empty_themes(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if len(cleaned) != len(value) or not cleaned:
            raise ValueError("retrieval_themes must contain non-empty strings.")
        return cleaned


class RetrievedWisdom(BaseModel):
    """A retrieved knowledge entry paired with its relevance score."""

    entry: WisdomEntry
    score: float = Field(ge=0.0, le=1.0)
