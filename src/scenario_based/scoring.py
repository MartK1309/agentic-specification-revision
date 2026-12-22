"""Offline evaluation of the dialogue against the reference specification."""

from __future__ import annotations
from src.scenario_based.dataset import DialogueProcess
from src.scenario_based.specification_checks import specification_automaton
from src.utils.behavior_comparison import (
    WITH_EMPTY_CASE,
    WITHOUT_EMPTY_CASE,
    character_map,
    compare_specification_behavior,
)
from src.utils.declare_constraints import (
    Constraint,
    decouple_constraints,
    written,
)

Specification = tuple[Constraint, ...]
ComparisonResults = dict[tuple[Specification, Specification], dict]

def set_overlap(specification: list[Constraint], reference: list[Constraint]) -> dict:
    """Measure written constraint overlap using Jaccard, Sørensen–Dice, and Meet/min."""
    ours = {written(constraint) for constraint in specification}
    theirs = {written(constraint) for constraint in reference}
    shared = len(ours & theirs)
    total = len(ours | theirs)
    return {"rules": len(ours), "gold_rules": len(theirs), "shared": shared,
            "jaccard": shared / total if total else 1.0,
            "sorensen_dice": 2 * shared / (len(ours) + len(theirs)) if ours or theirs else 1.0,
            "meet_min": shared / min(len(ours), len(theirs)) if ours and theirs else 1.0}

def atomic_constraints(constraints: list[Constraint]) -> Specification:
    return tuple(decouple_constraints(constraints))

def compare_revisions(revisions: list[list[Constraint]], process: DialogueProcess) -> ComparisonResults:
    """Compare each distinct pair once, keeping the order of its constraints."""
    reference = atomic_constraints(process.reference_specification)
    pairs = []
    for revision in revisions:
        specification = atomic_constraints(revision)
        pairs.append((specification, reference))
        pairs.extend((specification, atomic_constraints([rule])) for rule in process.reference_specification)
        pairs.extend((reference, atomic_constraints([rule])) for rule in revision)

    unique_pairs = dict.fromkeys(pairs)
    jobs = [(process.activities, list(first), list(second)) for first, second in unique_pairs]
    return dict(zip(unique_pairs, compare_specification_behavior(jobs), strict=True))

def shortest(case: str | None, names: dict[str, str]) -> list[str] | None:
    """The checker's shortest example, one character per activity, as activity names. None when there is none."""
    return None if case is None else [names[character] for character in case]

def not_enforced(specification: Specification, constraints: list[Constraint], results: ComparisonResults) -> list[str]:
    return [written(rule) for rule in constraints
            if not results[specification, atomic_constraints([rule])][WITH_EMPTY_CASE]["sound"]]

def score_revision(revision: list[Constraint], reference: list[Constraint], results: ComparisonResults,
                   names: dict[str, str]) -> dict:
    specification = atomic_constraints(revision)
    target = atomic_constraints(reference)
    comparison = results[specification, target]
    rules = [written(constraint) for constraint in revision]
    if not comparison[WITHOUT_EMPTY_CASE]["satisfiable"]:
        return {"satisfiable": False, "rules": rules, "gold_total": len(reference)}

    behavior = comparison[WITH_EMPTY_CASE]
    missing = not_enforced(specification, reference, results)
    return {
        "satisfiable": True,
        "sound": behavior["sound"], "complete": behavior["complete"],
        "equivalent": behavior["sound"] and behavior["complete"],
        "shortest_case_model_allows_gold_forbids": shortest(behavior["case_model_allows_gold_forbids"], names),
        "shortest_case_gold_allows_model_forbids": shortest(behavior["case_gold_allows_model_forbids"], names),
        "gold_total": len(reference),
        "gold_forced": len(reference) - len(missing),
        "gold_missing": missing,
        "outside_gold": not_enforced(target, revision, results),
        "set_overlap": set_overlap(revision, reference),
        "rules": rules,
    }

def evaluate_revisions(revisions: list[list[Constraint]], process: DialogueProcess) -> list[dict]:
    """Score the starting specification and each revision against one reference in a single Java call."""
    if not revisions:
        return []
    names = {character: name for name, character in character_map(process.activities).items()}
    results = compare_revisions(revisions, process)
    return [score_revision(revision, process.reference_specification, results, names) for revision in revisions]

def evaluate_rule_tests(rule_tests: list[dict], history: list[dict], process: DialogueProcess) -> list[dict]:
    """Attach the reference decision and the expert's judgment when available."""
    reference = specification_automaton(process.reference_specification, process.activities)
    judgments = {item["scenario_id"]: item["judgment"] for item in history}
    return [{
        **test,
        "reference_allows": reference.accepts(test["activities"]) if "activities" in test else None,
        "judgment": judgments.get(test.get("scenario_id")),
    } for test in rule_tests]

def expert_errors(history: list[dict], process: DialogueProcess) -> list[dict]:
    """Judgments that disagree with the reference."""
    allowed = specification_automaton(process.reference_specification, process.activities)
    errors = []
    for item in history:
        reference_allows = allowed.accepts(item["activities"])
        if (item["judgment"] == "acceptable") != reference_allows:
            errors.append({"feedback_id": item["feedback_id"], "judgment": item["judgment"],
                           "reference_allows": reference_allows})
    return errors
