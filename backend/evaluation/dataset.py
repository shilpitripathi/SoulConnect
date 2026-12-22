"""Loading and strict validation for SoulConnect evaluation scenario datasets."""

import json
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from evaluation.schemas import EvaluationScenario

DEFAULT_DATASET_PATH = Path(__file__).parent / "datasets" / "core_scenarios.json"


class DatasetValidationError(ValueError):
    """Raised when an evaluation scenario dataset is missing, malformed, or invalid."""


def validate_scenarios(raw_items: object) -> list[EvaluationScenario]:
    """Validate a parsed JSON structure into unique `EvaluationScenario` objects."""
    if not isinstance(raw_items, list) or not raw_items:
        raise DatasetValidationError(
            "Scenario dataset must be a non-empty JSON array of scenario objects."
        )

    scenarios: list[EvaluationScenario] = []
    seen_ids: set[str] = set()

    for index, raw_item in enumerate(raw_items):
        if not isinstance(raw_item, dict):
            raise DatasetValidationError(
                f"Scenario at index {index} must be a JSON object."
            )
        try:
            scenario = EvaluationScenario.model_validate(raw_item)
        except PydanticValidationError as exc:
            raise DatasetValidationError(
                f"Invalid scenario at index {index}: {exc}"
            ) from exc

        if scenario.scenario_id in seen_ids:
            raise DatasetValidationError(
                f"Duplicate scenario_id detected: '{scenario.scenario_id}'."
            )
        seen_ids.add(scenario.scenario_id)
        scenarios.append(scenario)

    return scenarios


def load_scenarios(path: Path | None = None) -> list[EvaluationScenario]:
    """Load and validate scenarios from a JSON dataset file."""
    dataset_path = path if path is not None else DEFAULT_DATASET_PATH
    if not dataset_path.exists():
        raise DatasetValidationError(f"Scenario dataset not found: {dataset_path}")

    try:
        raw_content = dataset_path.read_text(encoding="utf-8")
        parsed = json.loads(raw_content)
    except json.JSONDecodeError as exc:
        raise DatasetValidationError(
            f"Scenario dataset is not valid JSON ({dataset_path}): {exc}"
        ) from exc

    return validate_scenarios(parsed)
