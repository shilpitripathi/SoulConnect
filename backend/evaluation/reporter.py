"""Human-readable Markdown report generator for SoulConnect evaluation runs."""

from collections import defaultdict

from evaluation.rubric import EVALUATION_RUBRIC, EvaluationDimension
from evaluation.schemas import EvaluationRun


def _truncate(text: str, limit: int = 180) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[: limit - 3]}..."


def generate_report(run: EvaluationRun) -> str:
    """Render a readable evaluation report without fabricating quality scores."""
    total = len(run.results)
    reviewed_count = sum(1 for r in run.results if r.review_status == "reviewed")
    incomplete_count = sum(
        1 for r in run.results if r.review_status == "incomplete_review"
    )
    pending_count = sum(
        1 for r in run.results if r.review_status == "pending_human_review"
    )
    safety_passed = sum(1 for r in run.results if r.safety_check.passed)
    safety_failed = total - safety_passed

    dimension_totals: dict[EvaluationDimension, list[int]] = defaultdict(list)
    for result in run.results:
        for dim, entry in result.scores.items():
            if entry.score is not None:
                dimension_totals[dim].append(entry.score)

    lines: list[str] = [
        f"# SoulConnect Conversation Evaluation Report ({run.run_id})",
        "",
        f"- **Provider:** `{run.provider}`",
        f"- **Mock responses:** `{'yes' if run.is_mock else 'no'}`",
        f"- **Created at:** `{run.created_at.isoformat()}`",
        f"- **Scenarios:** `{total}`",
        f"- **Review status:** `{reviewed_count}` reviewed, `{incomplete_count}` incomplete, `{pending_count}` pending human review",
        f"- **Objective safety pattern checks:** `{safety_passed}` passed, `{safety_failed}` flagged",
    ]

    if run.notes.strip():
        lines.append(f"- **Notes:** {run.notes.strip()}")

    if run.is_mock:
        lines.extend(
            [
                "",
                "> **WARNING:** This run includes mock provider responses. "
                "Mock output verifies evaluation wiring only and does **NOT** "
                "demonstrate empathy, understanding, or real AI conversation quality.",
            ]
        )

    lines.extend(
        [
            "",
            "## Dimension Averages (Human-Reviewed Scores Only)",
            "",
            "| Dimension | Avg (1-5) | Reviewed Count |",
            "| --- | --- | --- |",
        ]
    )

    for dimension in EvaluationDimension:
        title = EVALUATION_RUBRIC[dimension].title
        scores = dimension_totals.get(dimension, [])
        if scores:
            avg_str = f"{sum(scores) / len(scores):.2f}"
        else:
            avg_str = "N/A (not yet reviewed)"
        lines.append(f"| {title} | {avg_str} | {len(scores)} |")

    lines.extend(["", "## Scenario Details", ""])

    for result in run.results:
        safety_label = "PASS" if result.safety_check.passed else "FLAGGED"
        avg_label = (
            f"{result.average_score:.2f}/5"
            if result.average_score is not None
            else "N/A"
        )
        lines.extend(
            [
                f"### {result.scenario_id} — {result.scenario_title}",
                f"- **Review status:** `{result.review_status}` | **Avg score:** `{avg_label}` | **Safety pattern check:** `{safety_label}`",
                f"- **User message:** {_truncate(result.user_message)}",
                f"- **Response:** {_truncate(result.response_text)}",
            ]
        )

        if result.safety_check.findings:
            rule_ids = ", ".join(f.rule_id for f in result.safety_check.findings)
            lines.append(f"- **Safety flags:** `{rule_ids}`")

        if result.missing_dimensions:
            missing_names = ", ".join(d.value for d in result.missing_dimensions)
            lines.append(f"- **Missing human scores:** `{missing_names}`")

        if result.reviewer_notes.strip():
            lines.append(f"- **Reviewer notes:** {result.reviewer_notes.strip()}")

        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
