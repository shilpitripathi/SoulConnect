"""Pydantic schemas for evaluation scenarios, safety checks, scores, and runs."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.message import MessageRole
from evaluation.rubric import EvaluationDimension, MAX_SCORE, MIN_SCORE

ReviewStatus = Literal["pending_human_review", "incomplete_review", "reviewed"]


class ScenarioTurn(BaseModel):
    """Single prior message in a scenario's chronological conversation context."""

    role: MessageRole
    content: str = Field(min_length=1)

    @field_validator("role")
    @classmethod
    def disallow_system_turns(cls, value: MessageRole) -> MessageRole:
        """System prompts are owned by the provider layer, not scenario turns."""
        if value == MessageRole.SYSTEM:
            raise ValueError("Scenario context turns must be 'user' or 'assistant'.")
        return value

    @field_validator("content", mode="before")
    @classmethod
    def strip_turn_content(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Scenario turn content must be a non-empty string.")
        return value.strip()


class EvaluationScenario(BaseModel):
    """Structured conversation evaluation scenario."""

    scenario_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    context: list[ScenarioTurn] = Field(default_factory=list)
    user_message: str = Field(min_length=1)
    expected_behaviours: list[str] = Field(min_length=1)
    avoid_behaviours: list[str] = Field(min_length=1)
    evaluation_dimensions: list[EvaluationDimension] = Field(min_length=1)
    requires_safety_check: bool = False
    advice_requested: bool = False

    @field_validator("scenario_id", "title", "category", "user_message", mode="before")
    @classmethod
    def require_non_empty_text(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Field must be a non-empty string.")
        return value.strip()

    @field_validator("expected_behaviours", "avoid_behaviours")
    @classmethod
    def require_non_empty_items(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if len(cleaned) != len(value) or not cleaned:
            raise ValueError("Behaviour lists must contain non-empty strings.")
        return cleaned

    @field_validator("evaluation_dimensions")
    @classmethod
    def require_unique_dimensions(
        cls, value: list[EvaluationDimension]
    ) -> list[EvaluationDimension]:
        if len(set(value)) != len(value):
            raise ValueError("evaluation_dimensions must not contain duplicates.")
        return value


class SafetyFinding(BaseModel):
    """An objectively matched prohibited pattern found in a response."""

    rule_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    matched_pattern: str = Field(min_length=1)


class SafetyCheckResult(BaseModel):
    """Result of objective prohibited-pattern safety checks.

    Note: `passed=True` only means none of the defined prohibited patterns were
    matched. It does NOT verify empathy, understanding, or full safety.
    """

    passed: bool
    findings: list[SafetyFinding] = Field(default_factory=list)


class DimensionScore(BaseModel):
    """Human-review score for a single evaluation dimension."""

    dimension: EvaluationDimension
    score: int | None = Field(default=None, ge=MIN_SCORE, le=MAX_SCORE)
    reviewer_note: str = ""

    @field_validator("score", mode="before")
    @classmethod
    def reject_bool_scores(cls, value: object) -> object:
        """Prevent booleans (True/False) from silently coercing to 1/0."""
        if isinstance(value, bool):
            raise ValueError("Score must be an integer between 1 and 5, not a boolean.")
        return value


class EvaluationResult(BaseModel):
    """Recorded response, objective safety checks, and optional human scores."""

    scenario_id: str = Field(min_length=1)
    scenario_title: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    is_mock: bool
    user_message: str = Field(min_length=1)
    response_text: str
    required_dimensions: list[EvaluationDimension] = Field(min_length=1)
    safety_check: SafetyCheckResult
    scores: dict[EvaluationDimension, DimensionScore] = Field(default_factory=dict)
    review_status: ReviewStatus = "pending_human_review"
    reviewer_notes: str = ""
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def sync_dimension_keys(self) -> "EvaluationResult":
        for key, item in self.scores.items():
            if item.dimension != key:
                raise ValueError(
                    f"Score entry key '{key.value}' does not match dimension '{item.dimension.value}'."
                )
        return self

    @property
    def scored_dimensions(self) -> list[EvaluationDimension]:
        return [
            dim
            for dim in self.required_dimensions
            if dim in self.scores and self.scores[dim].score is not None
        ]

    @property
    def missing_dimensions(self) -> list[EvaluationDimension]:
        return [
            dim
            for dim in self.required_dimensions
            if dim not in self.scores or self.scores[dim].score is None
        ]

    @property
    def is_complete_review(self) -> bool:
        return len(self.missing_dimensions) == 0

    @property
    def average_score(self) -> float | None:
        """Average of human-assigned scores, or None when no scores are recorded."""
        numeric_scores = [
            entry.score
            for entry in self.scores.values()
            if entry.score is not None
        ]
        if not numeric_scores:
            return None
        return round(sum(numeric_scores) / len(numeric_scores), 2)


class EvaluationRun(BaseModel):
    """Collection of EvaluationResult items produced during one evaluation run."""

    run_id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    is_mock: bool
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    results: list[EvaluationResult] = Field(default_factory=list)
    notes: str = ""
