"""SoulConnect Conversation Quality Evaluation System (Milestone 5).

Kept strictly separate from production conversation logic (`app/`).
Subjective quality dimensions are scored by human reviewers using
`EVALUATION_RUBRIC`; automated checks are restricted to schema validation,
score bounds, and clearly defined prohibited safety patterns.
"""

from evaluation.dataset import (
    DEFAULT_DATASET_PATH,
    DatasetValidationError,
    load_scenarios,
    validate_scenarios,
)
from evaluation.reporter import generate_report
from evaluation.rubric import (
    EVALUATION_RUBRIC,
    MAX_SCORE,
    MIN_SCORE,
    EvaluationDimension,
    RubricCriterion,
    validate_rubric,
)
from evaluation.runner import (
    load_evaluation_run,
    record_human_scores,
    run_evaluation,
    run_scenario,
    save_evaluation_run,
)
from evaluation.safety_checks import PROHIBITED_RULES, run_safety_checks
from evaluation.schemas import (
    DimensionScore,
    EvaluationResult,
    EvaluationRun,
    EvaluationScenario,
    SafetyCheckResult,
    SafetyFinding,
    ScenarioTurn,
)

__all__ = [
    "DEFAULT_DATASET_PATH",
    "DatasetValidationError",
    "DimensionScore",
    "EVALUATION_RUBRIC",
    "EvaluationDimension",
    "EvaluationResult",
    "EvaluationRun",
    "EvaluationScenario",
    "MAX_SCORE",
    "MIN_SCORE",
    "PROHIBITED_RULES",
    "RubricCriterion",
    "SafetyCheckResult",
    "SafetyFinding",
    "ScenarioTurn",
    "generate_report",
    "load_evaluation_run",
    "load_scenarios",
    "record_human_scores",
    "run_evaluation",
    "run_scenario",
    "run_safety_checks",
    "save_evaluation_run",
    "validate_rubric",
    "validate_scenarios",
]
