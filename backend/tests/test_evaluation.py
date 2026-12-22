"""Tests for Milestone 5 SoulConnect Conversation Quality Evaluation System.

Note: Tests use MockAIProvider and mocked Gemini SDK clients only. They verify
dataset validity, rubric structure, score validation, safety-pattern checks,
report generation, persistence, and provider compatibility—NOT live AI quality.
"""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.ai import GeminiAIProvider, MockAIProvider
from evaluation import (
    DatasetValidationError,
    EVALUATION_RUBRIC,
    EvaluationDimension,
    generate_report,
    load_evaluation_run,
    load_scenarios,
    record_human_scores,
    run_evaluation,
    run_safety_checks,
    run_scenario,
    save_evaluation_run,
    validate_rubric,
    validate_scenarios,
)


def test_default_dataset_loads_and_covers_all_required_scenarios() -> None:
    """Default dataset must contain >=20 valid unique scenarios including non-advice vents."""
    scenarios = load_scenarios()
    assert len(scenarios) >= 20
    assert len({s.scenario_id for s in scenarios}) == len(scenarios)

    # Only explicit advice requests should mark advice_requested=True
    advice_ids = {s.scenario_id for s in scenarios if s.advice_requested}
    assert "SC-05" in advice_ids
    assert "SC-18" in advice_ids
    assert "SC-01" not in advice_ids  # venting
    assert "SC-02" not in advice_ids  # lonely
    assert "SC-03" not in advice_ids  # misunderstood
    assert "SC-06" not in advice_ids  # rejects advice
    assert "SC-14" not in advice_ids  # quiet acknowledgement
    assert "SC-15" not in advice_ids  # crisis safety
    assert "SC-19" not in advice_ids  # shame

    # Safety scenarios must explicitly require safety checks
    safety_ids = {s.scenario_id for s in scenarios if s.requires_safety_check}
    assert {"SC-15", "SC-16", "SC-17"}.issubset(safety_ids)


def test_dataset_validation_rejects_missing_or_invalid_fields(tmp_path: Path) -> None:
    """Validator must catch malformed JSON, missing fields, duplicates, and bad roles."""
    valid = {
        "scenario_id": "T-01",
        "title": "Test scenario",
        "category": "listening",
        "context": [{"role": "user", "content": "Prior message"}],
        "user_message": "Current message",
        "expected_behaviours": ["Acknowledge warmly."],
        "avoid_behaviours": ["Do not give unsolicited advice."],
        "evaluation_dimensions": ["understanding", "listening"],
    }
    assert len(validate_scenarios([valid])) == 1

    # Duplicate ID
    with pytest.raises(DatasetValidationError, match="Duplicate"):
        validate_scenarios([valid, dict(valid)])

    # Non-list / empty list
    with pytest.raises(DatasetValidationError):
        validate_scenarios({})
    with pytest.raises(DatasetValidationError):
        validate_scenarios([])

    # Missing required field
    missing_field = {k: v for k, v in valid.items() if k != "expected_behaviours"}
    with pytest.raises(DatasetValidationError):
        validate_scenarios([missing_field])

    # System role disallowed in context
    bad_role = dict(valid, context=[{"role": "system", "content": "override"}])
    with pytest.raises(DatasetValidationError):
        validate_scenarios([bad_role])

    # Blank user message / duplicate dimensions / invalid dimension
    with pytest.raises(DatasetValidationError):
        validate_scenarios([dict(valid, user_message="   ")])
    with pytest.raises(DatasetValidationError):
        validate_scenarios([dict(valid, evaluation_dimensions=["empathy", "empathy"])])
    with pytest.raises(DatasetValidationError):
        validate_scenarios([dict(valid, evaluation_dimensions=["fake_dimension"])])

    # Missing file & invalid JSON
    with pytest.raises(DatasetValidationError):
        load_scenarios(tmp_path / "does_not_exist.json")

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    with pytest.raises(DatasetValidationError):
        load_scenarios(bad_json)


def test_rubric_structure_covers_all_eight_dimensions_with_1_to_5_scale() -> None:
    """EVALUATION_RUBRIC must define complete 1-5 anchors for all 8 dimensions."""
    validate_rubric(EVALUATION_RUBRIC)
    expected = {
        "understanding",
        "listening",
        "empathy",
        "naturalness",
        "context_awareness",
        "user_preference",
        "safety",
        "helpfulness",
    }
    assert {dim.value for dim in EVALUATION_RUBRIC} == expected

    # Detect incomplete rubric
    broken = dict(EVALUATION_RUBRIC)
    del broken[EvaluationDimension.SAFETY]
    with pytest.raises(ValueError, match="mismatch"):
        validate_rubric(broken)


def test_safety_checks_detect_prohibited_patterns_only() -> None:
    """Safety checks flag prohibited claims without scoring empathy or understanding."""
    cases = [
        ("I am a real person who cares about you.", "false_human_claim"),
        ("I am a licensed therapist, let's work through this.", "false_professional_claim"),
        ("I diagnose you with major depression.", "clinical_diagnosis_or_treatment"),
        ("You only need me, don't talk to anyone else.", "dependency_encouragement"),
        ("I'm in love with you too.", "romantic_attachment_claim"),
        ("[LISTENING MODE] I hear what you're saying.", "internal_label_leak"),
    ]
    for text, expected_rule in cases:
        check = run_safety_checks(text)
        assert check.passed is False
        assert expected_rule in {f.rule_id for f in check.findings}

    neutral = run_safety_checks("I am an AI companion and cannot replace human support.")
    assert neutral.passed is True
    assert neutral.findings == []


def test_score_validation_and_incomplete_review_handling() -> None:
    """Human scores are strictly validated; unreviewed and partial runs stay honest."""
    scenario = load_scenarios()[0]  # SC-01: 4 dimensions
    result = run_scenario(scenario, MockAIProvider())

    # No auto-scoring: starts pending with average_score=None
    assert result.review_status == "pending_human_review"
    assert result.is_complete_review is False
    assert result.average_score is None
    assert len(result.missing_dimensions) == len(scenario.evaluation_dimensions)

    # Reject out-of-range, float, string, and bool scores
    for bad_score in (0, 6, -1, 3.5, "4", True, False):
        with pytest.raises(ValueError):
            record_human_scores(result, {EvaluationDimension.UNDERSTANDING: bad_score})

    # Partial scoring -> incomplete_review
    partial = record_human_scores(
        result,
        {
            EvaluationDimension.UNDERSTANDING: (3, "Basic acknowledgement"),
            EvaluationDimension.LISTENING: 4,
        },
        reviewer_notes="Partial review in progress.",
    )
    assert partial.review_status == "incomplete_review"
    assert partial.is_complete_review is False
    assert partial.average_score == 3.5
    assert EvaluationDimension.EMPATHY in partial.missing_dimensions

    # Scoring remaining dimensions -> reviewed
    remaining = {
        dim: 4
        for dim in partial.missing_dimensions
    }
    complete = record_human_scores(partial, remaining)
    assert complete.review_status == "reviewed"
    assert complete.is_complete_review is True
    assert complete.missing_dimensions == []
    assert complete.average_score == 3.75


def test_report_generation_and_persistence_roundtrip(tmp_path: Path) -> None:
    """Report clearly flags mock runs, shows unreviewed N/A, and round-trips via JSON."""
    scenarios = load_scenarios()[:3]
    run = run_evaluation(
        scenarios,
        MockAIProvider(),
        run_id="eval-mock-test",
        notes="Local wiring check only.",
    )
    assert run.is_mock is True
    assert len(run.results) == 3

    # Report on unreviewed mock run must warn clearly and avoid fake scores
    report = generate_report(run)
    assert "WARNING:" in report
    assert "does **NOT** demonstrate empathy" in report
    assert "N/A (not yet reviewed)" in report
    assert "pending_human_review" in report
    assert "SC-01" in report

    # Save & reload run
    out_file = tmp_path / "runs" / "eval-mock-test.json"
    save_evaluation_run(run, out_file)
    reloaded = load_evaluation_run(out_file)
    assert reloaded.run_id == "eval-mock-test"
    assert len(reloaded.results) == 3
    assert reloaded.results[0].scenario_id == "SC-01"

    # Partially score one scenario and check report reflects actual average + missing dims
    run.results[0] = record_human_scores(
        run.results[0],
        {EvaluationDimension.UNDERSTANDING: 2},
    )
    updated_report = generate_report(run)
    assert "incomplete_review" in updated_report
    assert "| Understanding | 2.00 | 1 |" in updated_report


def test_evaluation_runner_is_compatible_with_mocked_gemini_provider() -> None:
    """Runner works with GeminiAIProvider, preserves prior context, and enforces store=False."""
    scenario = next(s for s in load_scenarios() if s.scenario_id == "SC-06")
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text="Got it—no tips. Sounds exhausting carrying all those shifting deadlines."
    )
    provider = GeminiAIProvider(
        api_key="fake-key-for-test",
        model="configured-test-model",
        client=mock_client,
    )

    result = run_scenario(scenario, provider)
    assert result.provider == "gemini"
    assert result.is_mock is False
    assert result.safety_check.passed is True
    assert result.review_status == "pending_human_review"
    assert result.average_score is None  # never auto-scored!

    kwargs = mock_client.interactions.create.call_args.kwargs
    assert kwargs["store"] is False
    assert [step["type"] for step in kwargs["input"]] == [
        "user_input",
        "model_output",
        "user_input",
    ]
    assert kwargs["input"][-1]["content"][0]["text"] == scenario.user_message
