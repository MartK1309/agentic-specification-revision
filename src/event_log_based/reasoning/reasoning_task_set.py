"""Build near-miss review tasks, keeping reference labels and measures separate from prompt data."""

from __future__ import annotations
from src.event_log_based.evaluation import reference_labeling
from src.event_log_based.reasoning.reasoning_decision import ActionType
from src.utils import verbalizer

def _unit_id(branch: list, activation: str | None, target: str | None) -> str:
    """Identify a Sepsis unit by its branch type and ordered activities."""
    branch_type = branch[0] if branch else "unknown"
    return "|".join(str(part) for part in (branch_type, activation, target))

def _prompt_option(option: dict) -> dict:
    """Describe a replacement and its violating traces without including its measures."""
    template = option["template"]
    activation = option.get("activation")
    target = option.get("target")
    return {
        "template": template,
        "activation": activation,
        "target": target,
        "text": verbalizer.verbalize(template, activation, target),
        "violating_trace_ids": list(option.get("violating_trace_ids", [])),
    }

def build_task_prompt(
    template: str, activation: str | None, target: str | None, *,
    violating_trace_ids: list[str], relax_options: list[dict], stricter_targets: list[dict],
) -> dict:
    """Build the prompt data for either review, offering a revision only when it has a target."""
    available_actions = [ActionType.KEEP]
    if relax_options:
        available_actions.append(ActionType.RELAX)
    if stricter_targets:
        available_actions.append(ActionType.STRICTER)
    available_actions.append(ActionType.REMOVE)

    return {
        "constraint": {"template": template, "activation": activation, "target": target},
        "constraint_text": verbalizer.verbalize(template, activation, target),
        "violating_trace_ids": list(violating_trace_ids),
        "available_actions": available_actions,
        "relax_options": [_prompt_option(option) for option in relax_options],
        "stricter_options": [_prompt_option(option) for option in stricter_targets],
    }

def _build_reference_evaluation(constraint: dict, branch: list, relax_options: list[dict],
                                stricter_targets: list[dict]) -> dict:
    """Record the Table 17 reference decision and the measures for the constraint and its alternatives."""
    template = constraint["template"]
    raw_label, reference_label, gradable = reference_labeling.label_unit_with_reference(
        template, constraint.get("activation"), constraint.get("target"))
    return {
        "gold_label": reference_label,
        "raw_label": raw_label,
        "gradable": gradable,
        "unit_confidence": constraint.get("tr_confidence"),
        "relax_confidences": [
            {"template": option["template"],
             "tr_confidence": option.get("tr_confidence"),
             "mined": option.get("mined")}
            for option in relax_options
        ],
        "stricter_confidences": [
            {"template": option["template"],
             "tr_confidence": option.get("tr_confidence"),
             "ev_confidence": option.get("ev_confidence")}
            for option in stricter_targets
        ],
        "branch": branch,
        "polarity": reference_labeling.polarity(template),
        "relaxable": bool(relax_options),
        "strictenable": bool(stricter_targets),
    }

def _build_reasoning_task(decision_unit: dict) -> dict:
    """Pair a Sepsis unit's prompt data with its reference evaluation under a stable ID."""
    constraint = decision_unit["decision_unit"]
    activation = constraint.get("activation")
    target = constraint.get("target")
    branch = decision_unit["branch"] or []
    relax_options = decision_unit.get("relax_options", [])
    stricter_targets = decision_unit.get("stricter_targets", [])
    return {
        "unit_id": _unit_id(branch, activation, target),
        "prompt": build_task_prompt(
            constraint["template"], activation, target,
            violating_trace_ids=decision_unit["violating_trace_ids"],
            relax_options=relax_options, stricter_targets=stricter_targets,
        ),
        "evaluation": _build_reference_evaluation(constraint, branch, relax_options, stricter_targets),
    }

def build_reasoning_tasks(decision_units: list[dict]) -> list[dict]:
    """Build one review task per near miss in discovery order."""
    return [_build_reasoning_task(unit) for unit in decision_units]
