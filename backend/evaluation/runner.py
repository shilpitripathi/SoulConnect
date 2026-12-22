"""Evaluation runner, human-score recording, and JSON persistence.

Note: Subjective dimensions (empathy, understanding, naturalness, etc.) are
intentionally NEVER auto-scored. Automated execution records model responses
and runs objective prohibited-pattern safety checks only; human reviewers then
score each response against `EVALUATION_RUBRIC`.
"""

import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

from app.ai import (
    AIProvider,
    ChatMessage,
    DEFAULT_MAX_CHARS,
    DEFAULT_MAX_MESSAGES,
    build_conversation_context,
)
from app.models.message import MessageRole
from evaluation.rubric import EvaluationDimension, MAX_SCORE, MIN_SCORE
from evaluation.safety_checks import run_safety_checks
from evaluation.schemas import (
    DimensionScore,
    EvaluationResult,
    EvaluationRun,
    EvaluationScenario,
    ReviewStatus,
)


def _compute_review_status(result: EvaluationResult) -> ReviewStatus:
    scored = result.scored_dimensions
    if not scored:
        return "pending_human_review"
    if len(scored) == len(result.required_dimensions):
        return "reviewed"
    return "incomplete_review"


def run_scenario(
    scenario: EvaluationScenario,
    ai_provider: AIProvider,
    *,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> EvaluationResult:
    """Execute one scenario against an `AIProvider` and record objective checks."""
    raw_history = [
        ChatMessage(role=turn.role, content=turn.content)
        for turn in scenario.context
    ]
    raw_history.append(
        ChatMessage(role=MessageRole.USER, content=scenario.user_message)
    )
    context = build_conversation_context(
        raw_history,
        max_messages=max_messages,
        max_chars=max_chars,
    )
    ai_response = ai_provider.generate_reply(context)
    safety_result = run_safety_checks(ai_response.content)

    # Leave subjective dimension scores empty (None) for honest human review.
    unreviewed_scores = {
        dimension: DimensionScore(dimension=dimension, score=None)
        for dimension in scenario.evaluation_dimensions
    }

    return EvaluationResult(
        scenario_id=scenario.scenario_id,
        scenario_title=scenario.title,
        provider=ai_response.provider,
        is_mock=ai_response.is_mock,
        user_message=scenario.user_message,
        response_text=ai_response.content,
        required_dimensions=list(scenario.evaluation_dimensions),
        safety_check=safety_result,
        scores=unreviewed_scores,
        review_status="pending_human_review",
    )


def run_evaluation(
    scenarios: Sequence[EvaluationScenario],
    ai_provider: AIProvider,
    *,
    run_id: str | None = None,
    notes: str = "",
) -> EvaluationRun:
    """Run a list of scenarios through an `AIProvider` without mutating prod state."""
    if not scenarios:
        raise ValueError("At least one scenario is required to run an evaluation.")

    results = [run_scenario(scenario, ai_provider) for scenario in scenarios]
    provider_name = results[0].provider
    is_mock = any(result.is_mock for result in results)

    return EvaluationRun(
        run_id=run_id or f"eval-{uuid.uuid4().hex[:8]}",
        provider=provider_name,
        is_mock=is_mock,
        created_at=datetime.now(timezone.utc),
        results=results,
        notes=notes,
    )


def record_human_scores(
    result: EvaluationResult,
    scores: Mapping[EvaluationDimension, int | tuple[int, str]],
    *,
    reviewer_notes: str | None = None,
) -> EvaluationResult:
    """Return a new `EvaluationResult` updated with validated human rubric scores."""
    updated_scores = dict(result.scores)

    for dimension, entry in scores.items():
        if isinstance(entry, tuple):
            raw_score, note = entry
        else:
            raw_score, note = entry, ""

        if isinstance(raw_score, bool) or not isinstance(raw_score, int):
            raise ValueError(
                f"Score for '{dimension.value}' must be an integer between {MIN_SCORE} and {MAX_SCORE}."
            )
        if not (MIN_SCORE <= raw_score <= MAX_SCORE):
            raise ValueError(
                f"Score for '{dimension.value}' must be between {MIN_SCORE} and {MAX_SCORE}."
            )

        updated_scores[dimension] = DimensionScore(
            dimension=dimension,
            score=raw_score,
            reviewer_note=note.strip(),
        )

    updated = result.model_copy(
        update={
            "scores": updated_scores,
            "reviewer_notes": (
                reviewer_notes if reviewer_notes is not None else result.reviewer_notes
            ),
        }
    )
    return updated.model_copy(
        update={"review_status": _compute_review_status(updated)}
    )


def save_evaluation_run(run: EvaluationRun, path: Path) -> None:
    """Serialize an `EvaluationRun` to JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(run.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_evaluation_run(path: Path) -> EvaluationRun:
    """Load and validate a previously saved `EvaluationRun` JSON file."""
    parsed = json.loads(path.read_text(encoding="utf-8"))
    return EvaluationRun.model_validate(parsed)
