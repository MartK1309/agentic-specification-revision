"""Entry point for the Discovery phase of the framework.

This script runs DECLARE discovery and near-miss extraction, builds decision units,
assigns reference labels, and writes the reasoning task set.
"""
import os
from src.event_log_based.config import DiscoveryConfig
from src.event_log_based.discovery.build_decision_units import build_decision_units
from src.event_log_based.discovery.log_loader import load_log
from src.event_log_based.discovery.minerful_discovery import (
    build_component_lookup,
    discover,
    discover_unpruned,
)
from src.event_log_based.evaluation import reference_labeling
from src.event_log_based.reasoning.reasoning_task_set import build_reasoning_tasks
from src.utils.json_io import write_json
from src.utils.subsumption import _NEGATIVE_COUPLINGS, _POSITIVE_COUPLINGS

ALL_COUPLINGS = _POSITIVE_COUPLINGS | _NEGATIVE_COUPLINGS


def _reporting_confidence(constraint: dict) -> float:
    if constraint["template"] in ALL_COUPLINGS or "ev_confidence" not in constraint:
        return constraint["tr_confidence"]
    return constraint["ev_confidence"]


def main():
    config = DiscoveryConfig()

    print("=== Loading event log ===")
    log = load_log(config.log_path)

    # Mine the DECLARE constraints with pruning on
    print(f"\n=== Running DECLARE discovery (MINERful, prune=on, {config.hierarchy_policy}) ===")
    pruned_constraints = discover(
        config.log_path, config.coverage_threshold,
        hierarchy_policy=config.hierarchy_policy,
        confidence_threshold=config.confidence_lower,
        prune_mode=config.prune_mode,
    )

    # Mine again without pruning so we can later lookup atomic constraints
    print("\n=== Running unpruned MINERful pass (component measure lookup) ===")
    unpruned_constraints = discover_unpruned(config.log_path)
    # Look up an unpruned constraint by (template, activation, target), e.g. ("Response", "A", "B")
    unpruned_constraint_lookup = build_component_lookup(unpruned_constraints)
    print(f"Unpruned constraints: {len(unpruned_constraints)} records")

    os.makedirs(config.output_dir, exist_ok=True)

    # Report the count before splitting combined rules. Selection happens in build_decision_units.
    pre_split_near_miss_count = sum(
        config.confidence_lower <= _reporting_confidence(constraint) < config.confidence_upper
        for constraint in pruned_constraints
    )
    print(f"\nTotal constraints (coverage >= {config.coverage_threshold}): {len(pruned_constraints)}")

    write_json(pruned_constraints, config.mined_model_path)
    print(f"Mined model ({len(pruned_constraints)} constraints) -> {config.mined_model_path}")

    # Build decision units: turn each near-miss constraint into an object containing the constraint, violating trace IDs, and relax targets
    print("\n=== Building decision units ===")
    decision_units = build_decision_units(
        log=log,
        constraints=pruned_constraints,
        confidence_lower=config.confidence_lower,
        confidence_upper=config.confidence_upper,
        violating_cap=config.violating_cap,
        hierarchy_policy=config.hierarchy_policy,
        unpruned_constraint_lookup=unpruned_constraint_lookup,
        confidence_type=config.confidence_type,
        exclude_chain_templates=config.exclude_chain_templates,
    )
    average_relax_options = (
        sum(len(decision_unit["relax_options"]) for decision_unit in decision_units) / len(decision_units)
        if decision_units else 0.0
    )
    print(f"Decision units:              {len(decision_units)}")
    print(f"Avg relax targets per unit:  {average_relax_options:.1f}")

    write_json(decision_units, config.decision_units_path)
    print(f"Decision units → {config.decision_units_path}")

    # Label against the Table 17 reference
    print("\n=== Reference labeling ===")
    rule_count = reference_labeling.set_reference_source(config.ground_truth)
    print(f"Reference source: {config.ground_truth} ({rule_count} atoms)")

    reference_records = []
    reference_label_counts = {"keep": 0, "relax": 0, "stricter": 0, "remove": 0}
    gradable_count = 0
    # Compare every mined decision unit against the reference table one by one
    for decision_unit in decision_units:
        constraint = decision_unit["decision_unit"]
        template = constraint["template"]
        activation = constraint.get("activation")
        target = constraint.get("target")
        # Label (keep/relax/stricter/remove) and whether the table covers this unit, from one lookup
        raw_label, reference_label, gradable = reference_labeling.label_unit_with_reference(
            template, activation, target)
        reference_label_counts[reference_label] += 1
        gradable_count += int(gradable)
        reference_records.append({
            "branch": decision_unit.get("branch"),
            "template": template,
            "activation": activation,
            "target": target,
            "raw_label": raw_label,
            "gold_label": reference_label,
            "gradable": gradable,
            "polarity": reference_labeling.polarity(template),
        })

    # Write every unit's reference label to disk, gradable or not
    write_json(reference_records, config.reference_labels_path)
    print(f"Reference label distribution: {reference_label_counts['keep']} keep, "
          f"{reference_label_counts['relax']} relax, {reference_label_counts['stricter']} stricter, "
          f"{reference_label_counts['remove']} remove, {gradable_count} gradable")
    print(f"Reference overlap (gradable Table 17 units): {gradable_count} of {len(decision_units)}")
    # Print only the gradable units as a readable table, skip the rest
    for record in reference_records:
        if not record["gradable"]:
            continue
        pair = record["activation"]
        if record["target"]:
            pair = f"{record['activation']} -> {record['target']}"
        print(f"  [{record['gold_label']:6}] {record['template']}({pair})")
    print(f"Reference labels → {config.reference_labels_path}")

    # Reasoning task set. Every decision unit becomes a task, but by default only
    # the gradable Table 17 overlap units are written; the full task set is written
    # to a separate file only when --full-tasks is passed.
    print("\n=== Building reasoning task set ===")
    tasks = build_reasoning_tasks(decision_units)
    gradable_tasks = [task for task in tasks if task["evaluation"]["gradable"]]
    write_json(gradable_tasks, config.reasoning_task_set_path)
    # Count which optional actions each gradable task can actually offer the LLM
    relaxable_task_count = sum(1 for task in gradable_tasks if task["evaluation"]["relaxable"])
    stricter_task_count = sum(1 for task in gradable_tasks if task["evaluation"]["strictenable"])
    keep_or_remove_task_count = sum(1 for task in gradable_tasks
                                    if not task["evaluation"]["relaxable"] and not task["evaluation"]["strictenable"])
    print(f"Reasoning tasks (gradable): {len(gradable_tasks)} of {len(tasks)} near-miss units "
          f"({relaxable_task_count} relaxable, {stricter_task_count} strictenable, "
          f"{keep_or_remove_task_count} keep/remove only)")
    print(f"Reasoning task set → {config.reasoning_task_set_path}")

    if config.full_tasks:
        write_json(tasks, config.reasoning_task_set_full_path)
        print(f"Full reasoning task set ({len(tasks)} units) → {config.reasoning_task_set_full_path}")

    counts = {
        "pruned_constraints": len(pruned_constraints),
        "unpruned_constraints": len(unpruned_constraints),
        "near_miss_constraints": pre_split_near_miss_count,
        "decision_units": len(decision_units),
        "gradable_units": gradable_count,
        "gold_distribution": dict(reference_label_counts),
        "stricter_available": sum(1 for unit in decision_units if unit.get("stricter_targets")),
    }
    write_json(config.run_config(counts=counts), config.run_config_path)
    print(f"Run config → {config.run_config_path}")


if __name__ == "__main__":
    main()
