"""Score recommendations on the evaluation collection against its text-based documentation labels."""

from __future__ import annotations
from collections import Counter, defaultdict

DETERMINATE_STATUSES = ("explicit", "implied")
FLAG_STATUS = "flag"
DOCUMENT_ACTIONS = ("keep", "strengthen", "relax", "remove")
MODEL_ACTION = {"keep": "keep", "strengthen": "stricter", "relax": "relax", "remove": "remove"}

def rule_text(option: dict) -> str:
    """Format a rule in the same notation as the documentation targets."""
    target = option.get("target")
    activation = option["activation"]
    arguments = activation if target is None else f"{activation}, {target}"
    return f"{option['template']}({arguments})"

def _validate_documentation_label(unit: dict, row: dict) -> None:
    """Require a valid action and matching target unless the documentation leaves the decision unresolved."""
    documentation = row["documentation"]
    status = documentation["status"]
    action = documentation["action"]
    targets = documentation["targets"]
    constraint = row["constraint"]
    if status == FLAG_STATUS:
        return
    if status not in DETERMINATE_STATUSES:
        raise ValueError(f"{constraint!r}: unknown documentation status {status!r}")
    if action not in DOCUMENT_ACTIONS:
        raise ValueError(f"{constraint!r}: determinate row has action {action!r}")
    if action == "keep" and targets != [constraint]:
        raise ValueError(f"{constraint!r}: keep must name the candidate itself")
    if action == "remove" and targets:
        raise ValueError(f"{constraint!r}: remove must name no target")
    if action in ("strengthen", "relax"):
        offered_options = unit["stricter_targets"] if action == "strengthen" else unit["relax_options"]
        if len(targets) != 1:
            raise ValueError(f"{constraint!r}: {action} needs exactly one target, got {len(targets)}")
        if targets[0] not in [rule_text(option) for option in offered_options]:
            raise ValueError(f"{constraint!r}: {targets[0]!r} is not an offered {action} option")

def validate_rows(units: list[dict], rows: list[dict]) -> None:
    """Raise ValueError unless every row lines up with its unit and has a usable documentation label."""
    if len(units) != len(rows):
        raise ValueError(f"{len(units)} units but {len(rows)} label rows")
    for unit, row in zip(units, rows):
        if unit["constraint"] != row["constraint"]:
            raise ValueError(f"label row {row['constraint']!r} does not match unit {unit['constraint']!r}")
        _validate_documentation_label(unit, row)

def is_determinate(task: dict) -> bool:
    """Only explicit or implied documentation labels support an agreement score."""
    return task["evaluation"]["documentation"]["status"] in DETERMINATE_STATUSES

def select_tasks(tasks: list[dict], include_unresolved: bool = False) -> list[dict]:
    """Select determinate tasks, optionally including unresolved ones for the flag check."""
    return list(tasks) if include_unresolved else [task for task in tasks if is_determinate(task)]

def call_score(decision: dict, documentation: dict) -> dict:
    """Score the action and, for a revision, require the documented replacement for an exact match."""
    action = decision.get("action")
    if action is None:
        return {"failed": True, "action": False, "exact": False, "uncertain": None}
    expected_action = MODEL_ACTION.get(documentation["action"])
    action_matches = action == expected_action
    exact_match = action_matches
    if action_matches and action in ("relax", "stricter"):
        chosen_option = decision.get(f"chosen_{action}")
        chosen_rule = rule_text(chosen_option) if chosen_option else None
        exact_match = chosen_rule == documentation["targets"][0]
    return {"failed": False, "action": action_matches, "exact": exact_match,
            "uncertain": bool(decision.get("uncertain"))}

def _build_unit_record(task: dict, method: str, decisions: list[dict]) -> dict:
    """Count answers and flags for every unit, but score agreement only for determinate units."""
    evaluation = task["evaluation"]
    documentation = evaluation["documentation"]
    answers = [decision.get("action") for decision in decisions]
    flagged_calls = sum(bool(decision.get("uncertain")) for decision in decisions
                        if decision.get("action") is not None)
    record = {
        "unit_id": task["unit_id"], "method": method,
        "process": evaluation.get("process"),
        "document_status": documentation["status"], "document_action": documentation["action"],
        "document_targets": list(documentation["targets"]),
        "determinate": is_determinate(task), "calls": len(decisions),
        "failed_calls": answers.count(None), "flagged_calls": flagged_calls,
        "answers": answers,
    }
    if not record["determinate"]:
        return record

    scores = [call_score(decision, documentation) for decision in decisions]
    keep_baseline = call_score({"action": "keep", "uncertain": False}, documentation)
    record["action_hits"] = sum(score["action"] for score in scores)
    record["exact_hits"] = sum(score["exact"] for score in scores)
    record["keep_baseline_action"] = keep_baseline["action"]
    record["keep_baseline_exact"] = keep_baseline["exact"]
    return record

def unit_records(runs: list[list[dict]], tasks: list[dict]) -> list[dict]:
    """Combine repeated calls into one record per unit and method."""
    tasks_by_unit = {task["unit_id"]: task for task in tasks}
    decisions_by_unit_and_method: dict[tuple, list[dict]] = defaultdict(list)
    for run in runs:
        for decision in run:
            key = (decision["unit_id"], decision["method"])
            decisions_by_unit_and_method[key].append(decision)
    return [_build_unit_record(tasks_by_unit[unit_id], method, decisions)
            for (unit_id, method), decisions in decisions_by_unit_and_method.items()]

def _share(hits: int, total: int) -> float | None:
    """Return an undefined rate rather than zero when there are no observations."""
    return hits / total if total else None

def _count_successful_answers(records: list[dict]) -> dict:
    """Count the actions in a group of unit records, excluding failed calls."""
    answers = (answer for record in records for answer in record["answers"] if answer is not None)
    return dict(Counter(answers))

def _agreement_metrics(records: list[dict]) -> dict:
    """Score the model per call, including failures, and the keep baseline once per unit."""
    calls = sum(record["calls"] for record in records)
    return {
        "rows": len(records), "calls": calls,
        "failed_calls": sum(record["failed_calls"] for record in records),
        "action_agreement": _share(sum(record["action_hits"] for record in records), calls),
        "exact_agreement": _share(sum(record["exact_hits"] for record in records), calls),
        "flag_rate": _share(sum(record["flagged_calls"] for record in records), calls),
        "keep_baseline": {
            "action_agreement": _share(sum(record["keep_baseline_action"] for record in records), len(records)),
            "exact_agreement": _share(sum(record["keep_baseline_exact"] for record in records), len(records)),
        },
    }

def _group_records(records: list[dict], field: str) -> dict[str, list[dict]]:
    """Group unit records by a reporting field in a stable alphabetical order."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        groups[record[field]].append(record)
    return dict(sorted(groups.items()))

def _summarize_determinate(records: list[dict]) -> dict | None:
    """Report agreement overall, by documented action and by explicit or implied status."""
    if not records:
        return None
    by_action = _group_records(records, "document_action")
    by_status = _group_records(records, "document_status")
    return {
        **_agreement_metrics(records),
        "by_document_action": {action: _agreement_metrics(group) for action, group in by_action.items()},
        "by_document_status": {status: _agreement_metrics(group) for status, group in by_status.items()},
        "answers_by_document_action": {action: _count_successful_answers(group) for action, group in by_action.items()},
    }

def _summarize_unresolved(records: list[dict]) -> dict | None:
    """Report flags and answers without treating any action as correct."""
    if not records:
        return None
    calls = sum(record["calls"] for record in records)
    return {
        "rows": len(records), "calls": calls,
        "failed_calls": sum(record["failed_calls"] for record in records),
        "flag_rate": _share(sum(record["flagged_calls"] for record in records), calls),
        "keep_baseline": {"flag_rate": 0.0},
        "answers": _count_successful_answers(records),
    }

def answer_counts(runs: list[list[dict]]) -> dict:
    """Count actions across all runs by method, retaining failed calls under None."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for run in runs:
        for decision in run:
            counts[decision["method"]][decision.get("action")] += 1
    return {method: dict(counter) for method, counter in counts.items()}

def summarize(records: list[dict]) -> dict:
    """Report agreement on determinate units separately from flags on unresolved units for each method."""
    summary = {}
    for method, method_records in _group_records(records, "method").items():
        determinate = [record for record in method_records if record["determinate"]]
        unresolved = [record for record in method_records if not record["determinate"]]
        summary[method] = {
            "primary": _summarize_determinate(determinate),
            "unresolved": _summarize_unresolved(unresolved),
        }
    return summary
