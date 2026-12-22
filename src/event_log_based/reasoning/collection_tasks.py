"""Build reasoning tasks from one process of the evaluation collection."""

from __future__ import annotations
from src.event_log_based.evaluation import reference_labeling
from src.event_log_based.reasoning.reasoning_task_set import build_task_prompt

def _check_alignment(units: list[dict], rows: list[dict]) -> None:
    """Check that each label refers to the constraint at the same position in the unit list."""
    if len(units) != len(rows):
        raise ValueError(f"{len(units)} units but {len(rows)} label rows")
    for unit, row in zip(units, rows):
        if unit["constraint"] != row["constraint"]:
            raise ValueError(f"label row {row['constraint']!r} does not match unit {unit['constraint']!r}")

def _build_task(unit: dict, row: dict, process: str) -> dict:
    """Attach the documentation label to the evaluation, never to the prompt."""
    template = unit["template"]
    return {
        "unit_id": unit["constraint"],
        "prompt": build_task_prompt(
            template, unit["activation"], unit["target"],
            violating_trace_ids=unit["violating_trace_ids"],
            relax_options=unit["relax_options"], stricter_targets=unit["stricter_targets"],
        ),
        "evaluation": {
            "process": process,
            "documentation": row["documentation"],
            "polarity": reference_labeling.polarity(template),
            "unit_confidence": unit["tr_confidence"],
        },
    }

def build_collection_tasks(units: list[dict], rows: list[dict], process: str) -> list[dict]:
    """Build one review task per near miss after checking the label order."""
    _check_alignment(units, rows)
    return [_build_task(unit, row, process) for unit, row in zip(units, rows)]
