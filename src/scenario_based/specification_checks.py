"""Check proposed changes and compare scenarios and judgments with the specification."""

from __future__ import annotations
from typing import TYPE_CHECKING
from src.utils.allowed_cases import (
    ProductAutomaton,
    shortest_case_only_first_accepts,
    summarize_reachability,
)
from src.utils.declare_constraints import (
    UNARY,
    Constraint,
    decouple_constraints,
    written,
)

if TYPE_CHECKING:
    from src.scenario_based.process_analyst import (
        ConstraintChange,
        ConstraintReplacement,
        Revision,
    )

def specification_automaton(specification: list[Constraint], activities: list[str]) -> ProductAutomaton:
    """An automaton that accepts exactly the cases the specification allows."""
    return ProductAutomaton(decouple_constraints(specification), activities)

def is_satisfiable(specification: list[Constraint], activities: list[str]) -> bool:
    """Whether the specification allows at least one nonempty case."""
    return summarize_reachability(specification_automaton(specification, activities))["satisfiable"]

def implies(first: Constraint, second: Constraint, activities: list[str]) -> bool:
    """Whether every nonempty case that satisfies the first constraint also satisfies the second."""
    first_automaton = specification_automaton([first], activities)
    second_automaton = specification_automaton([second], activities)
    counterexample = shortest_case_only_first_accepts(first_automaton, second_automaton)
    return counterexample is None

def compare_constraint_strength(current_constraint: Constraint, new_constraint: Constraint,
                                activities: list[str]) -> str:
    """Whether the new constraint is stricter, weaker, the same or neither compared with the current one, over nonempty cases."""
    new_implies_current = implies(new_constraint, current_constraint, activities)
    current_implies_new = implies(current_constraint, new_constraint, activities)
    if new_implies_current and current_implies_new:
        return "same behavior"
    if new_implies_current:
        return "stricter"
    if current_implies_new:
        return "weaker"
    return "neither"

def violates_only_target_constraint(case: list[str], target_constraint: Constraint, specification: list[Constraint],
                                    activities: list[str]) -> bool:
    """Whether the specification forbids the case but allows it once the target constraint is removed."""
    if specification_automaton(specification, activities).accepts(case):
        return False
    specification_without_target = [constraint for constraint in specification if constraint != target_constraint]
    return specification_automaton(specification_without_target, activities).accepts(case)

def find_contradicted_judgments(judgment_history: list[dict], specification: list[Constraint],
                                activities: list[str]) -> list[dict]:
    """The expert judgments that disagree with what the specification allows."""
    automaton = specification_automaton(specification, activities)
    contradictions = []
    for feedback in judgment_history:
        specification_allows_case = automaton.accepts(feedback["activities"])
        if feedback["judgment"] == "acceptable" and not specification_allows_case:
            problem = "the current specification forbids this case"
        elif feedback["judgment"] == "unacceptable" and specification_allows_case:
            problem = "the current specification still allows this case"
        else:
            continue
        contradictions.append({
            "feedback_id": feedback["feedback_id"], "activities": feedback["activities"],
            "judgment": feedback["judgment"], "problem": problem,
        })
    return contradictions

def constraint_validation_error(constraint: Constraint, activities: list[str]) -> str | None:
    """Why the constraint cannot be checked, or None when it can."""
    template, *arguments = constraint
    expected_activity_count = 1 if template in UNARY else 2
    if len(arguments) != expected_activity_count:
        return f"{template} takes {expected_activity_count} activities"
    if any(activity not in activities for activity in arguments):
        return "unknown activity"
    if len(set(arguments)) != len(arguments):
        return "the same activity twice cannot be checked"
    return None

def edit_log_entry(change: ConstraintChange | ConstraintReplacement) -> dict:
    """The proposed change as saved in the edit log, with its constraints written out."""
    log_entry = change.model_dump()
    if change.action == "change":
        log_entry["replaced_constraint"] = written(change.current_constraint)
        log_entry["constraint"] = written(change.new_constraint)
    else:
        log_entry["constraint"] = written(change.constraint)
    return log_entry

def removed_and_added_constraints(
        change: ConstraintChange | ConstraintReplacement) -> tuple[Constraint | None, Constraint | None]:
    """The constraint the change takes out of the specification and the one it puts in, with None for neither."""
    if change.action == "change":
        return change.current_constraint, change.new_constraint
    if change.action == "remove":
        return change.constraint, None
    return None, change.constraint

def change_rejection_reason(specification: list[Constraint], activities: list[str],
                            change: ConstraintChange | ConstraintReplacement,
                            unknown_feedback_ids: set[str]) -> str | None:
    """The first reason to reject the change before it is applied, or None when it passes these checks."""
    if unknown_feedback_ids:
        return f"unknown feedback IDs {sorted(unknown_feedback_ids)}"
    removed_constraint, added_constraint = removed_and_added_constraints(change)
    for constraint in (removed_constraint, added_constraint):
        if constraint is None:
            continue
        validation_error = constraint_validation_error(constraint, activities)
        if validation_error:
            return validation_error
    if removed_constraint is not None and removed_constraint not in specification:
        return "not in the specification"
    if added_constraint is not None and added_constraint in specification:
        return "already in the specification"
    if (removed_constraint is not None and added_constraint is not None
            and set(removed_constraint[1:]) != set(added_constraint[1:])):
        return "a change must keep the same activities; use a removal and an addition instead"
    return None

def build_candidate_specification(specification: list[Constraint],
                                  change: ConstraintChange | ConstraintReplacement) -> list[Constraint]:
    """The specification after the change, leaving the given specification unchanged."""
    if change.action == "change":
        # A replacement removes every copy of the replaced constraint, whereas a removal takes out only the first.
        return [constraint for constraint in specification
                if constraint != change.current_constraint] + [change.new_constraint]
    if change.action == "add":
        return specification + [change.constraint]
    candidate_specification = specification.copy()
    candidate_specification.remove(change.constraint)
    return candidate_specification

def apply_changes(specification: list[Constraint], activities: list[str], revision: Revision,
                  known_feedback_ids: set[str]) -> tuple[list[Constraint], list[dict], list[dict]]:
    """Apply the proposed changes in order and return the new specification with the accepted and rejected changes."""
    updated_specification = specification.copy()
    accepted_changes, rejected_changes = [], []
    for change in revision.changes:
        log_entry = edit_log_entry(change)
        unknown_feedback_ids = set(change.feedback_ids) - known_feedback_ids
        rejection_reason = change_rejection_reason(updated_specification, activities, change, unknown_feedback_ids)
        if rejection_reason:
            rejected_changes.append({**log_entry, "rejection": rejection_reason})
            continue

        candidate_specification = build_candidate_specification(updated_specification, change)
        if change.action != "remove" and not is_satisfiable(candidate_specification, activities):
            rejected_changes.append({**log_entry, "rejection": "the specification would allow no nonempty case"})
            continue

        if change.action == "change":
            log_entry["direction"] = compare_constraint_strength(
                change.current_constraint, change.new_constraint, activities)
        updated_specification = candidate_specification
        accepted_changes.append(log_entry)
    return updated_specification, accepted_changes, rejected_changes
