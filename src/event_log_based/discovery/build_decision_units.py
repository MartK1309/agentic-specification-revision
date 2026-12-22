"""Select atomic near misses and attach violating traces and weaker and stricter alternatives."""

from __future__ import annotations
from collections.abc import Iterator
from itertools import pairwise
from typing import Any
from src.event_log_based.discovery.find_violating_traces import (
    per_trace_outcomes,
    per_trace_states,
    violating_trace_ids,
)
from src.utils.subsumption import (
    ALL_COUPLINGS,
    branch_key,
    mirrored_stricter_forms,
    mirrored_weaker_forms,
    split_coupling,
    stricter_forms,
    strictness_rank,
    weaker_forms,
)

OPTION_VIOLATING_CAP = 5

def _constraint_key(constraint: dict) -> tuple:
    """Identify a constraint by its template and ordered arguments."""
    return (constraint["template"], constraint.get("activation"), constraint.get("target"))

def _selected_confidence(measures: dict, confidence_type: str) -> float:
    """Use the requested confidence, falling back to trace confidence if event confidence is absent."""
    if confidence_type == "trace":
        return measures["tr_confidence"]
    return measures.get("ev_confidence", measures["tr_confidence"])

def _resolve_branch_clashes(unit_constraints: list[dict], confidence_type: str,
                            hierarchy_policy: str = "measure-first") -> list[dict]:
    """Apply the discovery policy when a split component and a mined form share a branch and pair."""
    confidence_field = "ev_confidence" if confidence_type == "event" else "tr_confidence"

    def priority(constraint: dict) -> tuple:
        """Prefer the strictest form, or the most confident one with ties going to the weaker form."""
        rank = strictness_rank(constraint["template"])
        confidence = constraint.get(confidence_field) or 0.0
        if hierarchy_policy == "hierarchy-first":
            return (rank, confidence)
        return (confidence, -rank)

    best_by_branch: dict[tuple, dict] = {}
    for constraint in unit_constraints:
        key = branch_key(constraint)
        current = best_by_branch.get(key)
        if current is None or priority(constraint) > priority(current):
            best_by_branch[key] = constraint
    # Keep the winning constraints in their original order, not the order their branches first appeared.
    return [constraint for constraint in unit_constraints if best_by_branch[branch_key(constraint)] is constraint]

def _replace_chain_forms(unit_constraints: list[dict],
                         unpruned_constraint_lookup: dict[tuple, dict],
                         confidence_lower: float, confidence_upper: float,
                         confidence_type: str) -> tuple[list[dict], int, int]:
    """Replace each chain form with the nearest stricter non-chain form in the band, or drop it."""
    kept, promoted, dropped = [], 0, 0
    for constraint in unit_constraints:
        if "Chain" not in constraint["template"]:
            kept.append(constraint)
            continue
        replacement = None
        for name in stricter_forms(constraint["template"]):
            if "Chain" in name:
                continue
            native = unpruned_constraint_lookup.get(
                (name, constraint.get("activation"), constraint.get("target")))
            if native is None:
                continue
            if confidence_lower <= _selected_confidence(native, confidence_type) < confidence_upper:
                replacement = {**constraint, **native, "template": name}
                break
        if replacement is None:
            dropped += 1
            continue
        promoted += 1
        kept.append(replacement)
    return kept, promoted, dropped

def _attach_native_metrics(component: dict, unpruned_constraint_lookup: dict[tuple, dict]) -> dict:
    """Require the component's own MINERful measures from the unpruned run."""
    key = _constraint_key(component)
    native = unpruned_constraint_lookup.get(key)
    if native is None:
        raise KeyError(
            f"No MINERful-native measures for coupling component {key}. "
            "Expected discover_unpruned()'s lookup to contain every atomic "
            "split of every coupling; this key is missing."
        )
    return {
        **component,
        "tr_coverage": native["tr_coverage"],
        "tr_confidence": native["tr_confidence"],
        "ev_confidence": native["ev_confidence"],
    }

def _atomic_constraints(constraints: list[dict], unpruned_constraint_lookup: dict[tuple, dict]) -> Iterator[dict]:
    """Split couplings before filtering because their components can have different confidence values."""
    for constraint in constraints:
        if constraint["template"] not in ALL_COUPLINGS:
            yield constraint
            continue
        for component in split_coupling(constraint):
            yield _attach_native_metrics(component, unpruned_constraint_lookup)

def _is_near_miss_atomic(constraint: dict, lower: float, upper: float, confidence_type: str = "event") -> bool:
    """Check the confidence band and enforce MINERful's trace floor even for unpruned components."""
    if constraint["tr_confidence"] < lower:
        return False
    return lower <= _selected_confidence(constraint, confidence_type) < upper

def _select_near_misses(constraints: list[dict], unpruned_constraint_lookup: dict[tuple, dict],
                        confidence_lower: float, confidence_upper: float, confidence_type: str) -> list[dict]:
    """Keep the first qualifying occurrence of each atomic constraint in discovery order."""
    near_misses: dict[tuple, dict] = {}
    for constraint in _atomic_constraints(constraints, unpruned_constraint_lookup):
        if _is_near_miss_atomic(constraint, confidence_lower, confidence_upper, confidence_type):
            near_misses.setdefault(_constraint_key(constraint), constraint)
    return list(near_misses.values())

def _measure_coverage_confidence(log: Any, constraint: dict) -> tuple[float, float]:
    """Measure the share of traces that activate the constraint and the share of those that fulfill it."""
    state = per_trace_states(log, [constraint])
    if not state["valid_indices"]:
        return 0.0, 0.0

    trace_count = len(state["results"])
    outcomes = per_trace_outcomes(state["results"])
    activating_count = sum(1 for _, activated, _ in outcomes if activated)
    fulfilled_count = sum(1 for _, activated, satisfied in outcomes if activated and satisfied)

    coverage = round(activating_count / trace_count, 6) if trace_count else 0.0
    confidence = round(fulfilled_count / activating_count, 6) if activating_count else 0.0
    return coverage, confidence

def _build_relax_option(
    log: Any,
    candidate: dict,
    mined_keys: set[tuple],
    measure_cache: dict[tuple, tuple[float, float]],
) -> dict:
    """Measure each weaker option once, even when several units offer it."""
    key = _constraint_key(candidate)
    if key not in measure_cache:
        measure_cache[key] = _measure_coverage_confidence(log, candidate)
    _, confidence = measure_cache[key]
    entry: dict = {
        "template": candidate["template"],
        "tr_confidence": confidence,
        "mined": key in mined_keys,
    }
    if candidate.get("activation") is not None:
        entry["activation"] = candidate["activation"]
    if candidate.get("target") is not None:
        entry["target"] = candidate["target"]
    return entry

def _attach_option_violations(log, targets: list[dict]) -> list[dict]:
    """Record which traces would break each offered option."""
    for target in targets:
        constraint = {"template": target["template"],
                      "activation": target.get("activation"),
                      "target": target.get("target")}
        target["violating_trace_ids"] = violating_trace_ids(log, constraint, cap=OPTION_VIOLATING_CAP)
    return targets

def _relax_options_for(
    log: Any,
    decision_unit: dict,
    mined_keys: set[tuple],
    measure_cache: dict[tuple, tuple[float, float]],
) -> list[dict]:
    """Return weaker forms of the atomic decision unit, nearest first."""
    template = decision_unit["template"]
    activation = decision_unit.get("activation")
    target = decision_unit.get("target")

    candidates = [(weaker_template, activation, target)
                  for weaker_template in weaker_forms(template)]
    candidates += mirrored_weaker_forms(template, activation, target)

    return [
        _build_relax_option(
            log,
            {"template": weaker_template, "activation": weaker_activation,
             "target": weaker_target},
            mined_keys,
            measure_cache,
        )
        for weaker_template, weaker_activation, weaker_target in candidates
    ]

def _stricter_targets_for(
    decision_unit: dict,
    unpruned_constraint_lookup: dict[tuple, dict],
) -> list[dict]:
    """Return all stronger forms, nearest first."""
    template = decision_unit["template"]
    activation = decision_unit.get("activation")
    target = decision_unit.get("target")

    # Same pair for the ladder in this branch, plus the mirrored pair for the one edge the
    # ladders cannot hold, where Precedence(a, b) is stricter than Responded Existence(b, a).
    candidates = [(name, activation, target) for name in stricter_forms(template)]
    candidates += mirrored_stricter_forms(template, activation, target)

    targets: list[dict] = []
    for stronger_template, stronger_activation, stronger_target in candidates:
        native = unpruned_constraint_lookup.get(
            (stronger_template, stronger_activation, stronger_target))
        entry = {
            "template": stronger_template,
            "activation": stronger_activation,
            "target": stronger_target,
            "mined": native is not None,
        }
        if native is not None:
            entry["tr_confidence"] = native["tr_confidence"]
            entry["ev_confidence"] = native.get("ev_confidence")
        targets.append(entry)
    return targets

def _check_stricter_monotonicity(decision_unit: dict, stricter_targets: list[dict],
                                 confidence_type: str) -> None:
    """A stronger form must never have higher confidence than the unit itself."""
    if not stricter_targets:
        return
    unit_confidence = _selected_confidence(decision_unit, confidence_type)
    for target in stricter_targets:
        if "tr_confidence" not in target:
            continue          # offered without a mined measure, nothing to compare
        if _selected_confidence(target, confidence_type) > unit_confidence + 1e-9:
            raise ValueError(
                f"Stricter monotonicity violation: {target['template']!r} confidence "
                f"exceeds unit {decision_unit['template']!r}. Signals a metric bug."
            )

def _check_relax_monotonicity(decision_unit: dict, relax_options: list[dict]) -> None:
    """Check that trace confidence never drops as each option gets weaker."""
    for stronger, weaker in pairwise([decision_unit, *relax_options]):
        if weaker["tr_confidence"] < stronger["tr_confidence"] - 1e-9:
            raise ValueError(
                f"Monotonicity violation: {stronger['template']!r} confidence {stronger['tr_confidence']:.6f} "
                f"> {weaker['template']!r} confidence {weaker['tr_confidence']:.6f}. "
                "This signals a metric or mapping bug."
            )

def build_decision_units(
    log: Any,
    constraints: list[dict],
    confidence_lower: float = 0.95,
    confidence_upper: float = 1.0,
    confidence_type: str = "event",
    violating_cap: int = 50,
    unpruned_constraint_lookup: dict[tuple, dict] | None = None,
    exclude_chain_templates: bool = False,
    hierarchy_policy: str = "measure-first",
) -> list[dict]:
    """Build one review unit per surviving branch and activity pair, with violations and alternatives."""
    if unpruned_constraint_lookup is None:
        raise ValueError("unpruned_constraint_lookup is required")

    unit_constraints = _select_near_misses(constraints, unpruned_constraint_lookup,
                                           confidence_lower, confidence_upper, confidence_type)
    if exclude_chain_templates:
        unit_constraints, promoted, dropped = _replace_chain_forms(
            unit_constraints, unpruned_constraint_lookup,
            confidence_lower, confidence_upper, confidence_type)
        print(f"Chain templates excluded: {promoted} branches promoted to their nearest "
              f"non-chain form, {dropped} branches dropped for having none")

    unit_constraints = _resolve_branch_clashes(unit_constraints, confidence_type, hierarchy_policy)
    mined_keys = {_constraint_key(constraint) for constraint in constraints}
    decision_units = []
    measure_cache: dict[tuple, tuple[float, float]] = {}
    template_by_branch: dict[tuple, str] = {}
    for constraint in unit_constraints:
        branch = branch_key(constraint)
        if branch in template_by_branch:
            raise ValueError(
                f"Two decision units share the branch and activity pair {tuple(branch)}, "
                f"one as {template_by_branch[branch]} and one as {constraint['template']}. "
                "Each branch and activity pair must produce exactly one decision unit."
            )
        template_by_branch[branch] = constraint["template"]

        violating_ids = violating_trace_ids(log, constraint, cap=violating_cap)
        relax_options = _relax_options_for(log, constraint, mined_keys, measure_cache)
        stricter_targets = _stricter_targets_for(constraint, unpruned_constraint_lookup)
        _attach_option_violations(log, relax_options)
        _attach_option_violations(log, stricter_targets)
        _check_relax_monotonicity(constraint, relax_options)
        _check_stricter_monotonicity(constraint, stricter_targets, confidence_type)

        decision_units.append({
            "branch": list(branch),
            "decision_unit": constraint,
            "violating_trace_ids": violating_ids,
            "relax_options": relax_options,
            "stricter_targets": stricter_targets,
        })
    return decision_units
