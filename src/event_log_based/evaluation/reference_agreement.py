"""Score reasoning decisions against the reference labels carried in the task set."""

from __future__ import annotations
from collections import Counter
from src.event_log_based.evaluation import reference_labeling
from src.event_log_based.reasoning.reasoning_decision import ActionType

_ACTION_ORDER = {action: index for index, action in enumerate(ActionType)}
_REVISION_ACTIONS = ("relax", "stricter")
_ACCURACY_METRICS = ("accuracy", "relax_target_accuracy", "stricter_target_accuracy", "selective_accuracy")

def tied_modes(values: list) -> list:
    """Every value sharing the top count, None dropped, in a fixed order.

    Actions sort in ActionType order and templates alphabetically, so the first entry is the
    one pick a caller that needs a single answer takes. Scoring never uses that pick alone.
    """
    counts = Counter(value for value in values if value is not None)
    top = max(counts.values(), default=0)
    return sorted((value for value, count in counts.items() if count == top),
                  key=lambda value: (_ACTION_ORDER.get(value, 0), value))

def match_share(modes: list, label) -> float:
    """Chance that a fair draw among the tied modes lands on label."""
    return modes.count(label) / len(modes)

def _actions_to_score(decision: dict) -> list:
    """Score all tied actions for a vote, or the single action for an individual answer."""
    return decision.get("tied_actions") or [decision["action"]]

def _target_credit(decision: dict, reference_action: str, reference_templates: list) -> float:
    """Split credit across tied actions and, within the reference action, tied templates."""
    templates = decision.get(f"{reference_action}_templates")
    if templates is None:
        chosen = decision.get(f"chosen_{reference_action}") or {}
        templates = [chosen.get("template")]
    if not templates:
        return 0.0
    matching_templates = sum(template in reference_templates for template in templates)
    action_credit = match_share(_actions_to_score(decision), reference_action)
    return action_credit * (matching_templates / len(templates))

def _reference_index(tasks: list[dict]) -> dict[str, dict]:
    """Index each task's reference label, polarity, gradability, and reference targets by unit_id."""
    index = {}
    for task in tasks:
        evaluation = task["evaluation"]
        constraint = task["prompt"]["constraint"]
        # gradable is False only for a closed-world remove, which carries no expert verdict to score against.
        gradable = evaluation.get("gradable", evaluation["gold_label"] != "remove")
        index[task["unit_id"]] = {
            "reference_label": evaluation["gold_label"],
            "polarity": evaluation["polarity"],
            "gradable": gradable,
            "reference_relax_templates": reference_labeling.table17_weaker_forms(
                constraint["template"], constraint.get("activation"), constraint.get("target")),
            "reference_stricter_templates": reference_labeling.table17_stricter_forms(
                constraint["template"], constraint.get("activation"), constraint.get("target")),
        }
    return index

def _empty_confusion() -> dict[str, dict[str, int]]:
    """Return a zeroed reference-by-predicted confusion matrix over keep / relax / stricter / remove."""
    return {reference_label: {predicted: 0 for predicted in ActionType} for reference_label in ActionType}

def _empty_method_metrics() -> dict:
    """Return a zeroed per-method metrics accumulator."""
    return {
        "gradable_count": 0, "null": 0, "correct": 0,
        "uncertain": 0, "selective_correct": 0,
        "selective_accuracy": None, "selective_coverage": None,
        "accuracy": None,
        "coverage": None,
        "confusion": _empty_confusion(),
        "polarity": {"pos": {"n": 0, "correct": 0},
                     "neg": {"n": 0, "correct": 0}},
        "relax_target_total": 0, "relax_target_correct": 0,
        "relax_target_accuracy": None,
        "stricter_target_total": 0, "stricter_target_correct": 0,
        "stricter_target_accuracy": None,
        # Non-gradable (closed-world remove) units — reported, never scored.
        "nongradable": {"n": 0, "null": 0,
                        "predictions": {action: 0 for action in ActionType}},
    }

def _record_ungraded_prediction(counts: dict, action: str | None) -> None:
    """Count predictions for units without an expert verdict, without assigning credit."""
    counts["n"] += 1
    if action is None:
        counts["null"] += 1
    else:
        counts["predictions"][action] += 1

def _score_gradable_decision(metrics: dict, decision: dict, reference: dict) -> None:
    """Count an unanswered unit for coverage, or score its action and any revision target."""
    metrics["gradable_count"] += 1
    if decision["action"] is None:
        metrics["null"] += 1
        return

    reference_label = reference["reference_label"]
    actions = _actions_to_score(decision)
    for action in actions:
        metrics["confusion"][reference_label][action] += 1 / len(actions)

    credit = match_share(actions, reference_label)
    metrics["correct"] += credit
    polarity_counts = metrics["polarity"][reference["polarity"]]
    polarity_counts["n"] += 1
    polarity_counts["correct"] += credit
    if decision.get("uncertain"):
        metrics["uncertain"] += 1
    else:
        metrics["selective_correct"] += credit

    if reference_label in _REVISION_ACTIONS:
        templates = reference[f"reference_{reference_label}_templates"]
        if templates:
            metrics[f"{reference_label}_target_total"] += 1
            metrics[f"{reference_label}_target_correct"] += _target_credit(decision, reference_label, templates)

def _rate(count: float, total: int) -> float | None:
    """Distinguish a zero rate from an undefined rate when there are no observations."""
    return count / total if total else None

def _calculate_rates(metrics: dict) -> None:
    """Compute accuracy among answers and coverage among gradable units, excluding flags only for selective rates."""
    gradable = metrics["gradable_count"]
    answered = gradable - metrics["null"]
    unflagged = answered - metrics["uncertain"]
    metrics["accuracy"] = _rate(metrics["correct"], answered)
    metrics["coverage"] = _rate(answered, gradable)
    metrics["selective_accuracy"] = _rate(metrics["selective_correct"], unflagged)
    metrics["selective_coverage"] = _rate(unflagged, gradable)
    for counts in metrics["polarity"].values():
        counts["accuracy"] = _rate(counts["correct"], counts["n"])
    for action in _REVISION_ACTIONS:
        metrics[f"{action}_target_accuracy"] = _rate(
            metrics[f"{action}_target_correct"], metrics[f"{action}_target_total"])

def evaluate(decisions: list[dict], tasks: list[dict]) -> dict:
    """Score each method against the reference and report ungraded predictions separately."""
    reference_by_unit = _reference_index(tasks)
    metrics_by_method: dict[str, dict] = {}
    for decision in decisions:
        reference = reference_by_unit.get(decision["unit_id"])
        if reference is None:
            continue
        method = decision["method"]
        if method not in metrics_by_method:
            metrics_by_method[method] = _empty_method_metrics()
        metrics = metrics_by_method[method]
        if reference["gradable"]:
            _score_gradable_decision(metrics, decision, reference)
        else:
            _record_ungraded_prediction(metrics["nongradable"], decision["action"])

    for metrics in metrics_by_method.values():
        _calculate_rates(metrics)
    return metrics_by_method

def _mean_std(values: list[float]) -> dict:
    """Return the mean, population variance, and population standard deviation of a list of numbers."""
    present = [value for value in values if value is not None]
    if not present:
        return {"mean": None, "std": None, "variance": None, "n": 0}
    mean = sum(present) / len(present)
    variance = sum((value - mean) ** 2 for value in present) / len(present)
    return {"mean": mean, "std": variance ** 0.5, "variance": variance, "n": len(present)}

def _group_votes(runs: list[list[dict]]) -> dict[tuple, list[dict]]:
    """Collect repeated decisions for each unit and method, including unanswered calls."""
    grouped: dict[tuple, list[dict]] = {}
    for run in runs:
        for decision in run:
            grouped.setdefault((decision["unit_id"], decision["method"]), []).append(decision)
    return grouped

def _consensus_decision(unit_id: str, method: str, votes: list[dict]) -> dict:
    """Keep every tied winner for scoring and the first winner for callers that need one choice."""
    decision = {"unit_id": unit_id, "method": method, "action": None,
                "chosen_relax": None, "chosen_stricter": None}
    answers = [vote for vote in votes if vote["action"] is not None]
    if not answers:
        return decision

    actions = [answer["action"] for answer in answers]
    winning_actions = tied_modes(actions)
    decision["action"] = winning_actions[0]
    decision["tied_actions"] = winning_actions
    for action in _REVISION_ACTIONS:
        if action not in winning_actions:
            continue
        choices = [answer.get(f"chosen_{action}") or {} for answer in answers if answer["action"] == action]
        templates = tied_modes([choice.get("template") for choice in choices])
        decision[f"{action}_templates"] = templates
        if action == decision["action"] and templates:
            decision[f"chosen_{action}"] = {"template": templates[0]}

    flags = [bool(answer["uncertain"]) for answer in answers if answer.get("uncertain") is not None]
    uncertain_share = _rate(sum(flags), len(flags))
    decision["agreement"] = actions.count(decision["action"]) / len(actions)
    decision["uncertain_share"] = uncertain_share
    decision["uncertain"] = uncertain_share >= 0.5 if uncertain_share is not None else None
    return decision

def majority_vote(runs: list[list[dict]]) -> list[dict]:
    """Combine the successful votes for each unit and method, retaining ties for fractional credit."""
    return [_consensus_decision(unit_id, method, votes)
            for (unit_id, method), votes in _group_votes(runs).items()]

def _voting_effect(majority: dict, credit: float | None) -> str:
    """Describe how voting affects agreement with the reference for one unit."""
    if credit is None:
        return "no answer"
    if majority["agreement"] == 1.0:
        return "no variation, always correct" if credit else "no variation, always wrong"
    if len(majority["tied_actions"]) > 1:
        return "tied vote, scored as a fair draw"
    return "voting fixes the wobble" if credit else "voting locks the error"

def _per_unit_records(runs: list[list[dict]], tasks: list[dict], consensus: list[dict]) -> list[dict]:
    """Compare each gradable unit's individual answers with its majority vote."""
    reference_by_unit = _reference_index(tasks)
    votes_by_unit = _group_votes(runs)
    records = []
    for majority in consensus:
        unit_id, method = majority["unit_id"], majority["method"]
        entry = reference_by_unit.get(unit_id)
        if entry is None or not entry["gradable"]:
            continue
        reference_label = entry["reference_label"]
        votes = votes_by_unit[unit_id, method]
        answers = [vote for vote in votes if vote["action"] is not None]
        action_counts = Counter(answer["action"] for answer in answers)
        correct_runs = action_counts[reference_label]
        majority_credit = match_share(majority["tied_actions"], reference_label) if answers else None

        records.append({
            "unit_id": unit_id,
            "method": method,
            "gold_label": reference_label,
            "runs": len(votes),
            "null_runs": len(votes) - len(answers),
            "uncertain_runs": sum(bool(answer.get("uncertain")) for answer in answers),
            "uncertain_share": majority.get("uncertain_share"),
            "correct_runs": correct_runs,
            "correct_run_percentage": _rate(100.0 * correct_runs, len(answers)),
            "agreement": majority.get("agreement"),
            "majority_action": majority["action"],
            "majority_matches_gold": majority_credit,
            "action_counts": dict(action_counts),
            "voting_effect": _voting_effect(majority, majority_credit),
        })
    return sorted(records,
                  key=lambda record: (record["method"], record["correct_run_percentage"] or 0.0))

def stability(per_run_metrics: list[dict]) -> dict:
    """Summarize variation in each accuracy measure across runs of the same method."""
    methods = sorted({method for run_metrics in per_run_metrics for method in run_metrics})
    result = {}
    for method in methods:
        method_runs = [run[method] for run in per_run_metrics if method in run]
        result[method] = {metric: _mean_std([run[metric] for run in method_runs])
                          for metric in _ACCURACY_METRICS}
        result[method]["runs"] = [run["accuracy"] for run in method_runs]
    return result

def checkpoint_results(runs: list[list[dict]], tasks: list[dict], checkpoints: list[int]) -> dict:
    """Score the first requested number of runs at each checkpoint, including their majority vote."""
    results = {}
    for checkpoint in checkpoints:
        subset_runs = runs[:checkpoint]
        per_run = [evaluate(run, tasks) for run in subset_runs]
        consensus = majority_vote(subset_runs)
        results[str(checkpoint)] = {
            "per_run": per_run,
            "stability": stability(per_run),
            "consensus": evaluate(consensus, tasks),
            "consensus_decisions": consensus,
            "per_unit": _per_unit_records(subset_runs, tasks, consensus),
        }
    return results

def _format_metric(value: float | None) -> str:
    """Display an undefined metric as n/a rather than zero."""
    return "n/a" if value is None else f"{value:.3f}"

def print_summary(metrics: dict) -> None:
    """Print a per-method summary; accuracy is over answered gradable units, non-gradable units show only a prediction distribution."""
    for method, method_metrics in metrics.items():
        answered = method_metrics["gradable_count"] - method_metrics["null"]
        accuracy = _format_metric(method_metrics["accuracy"])
        coverage = _format_metric(method_metrics["coverage"])
        relax_target_accuracy = _format_metric(method_metrics["relax_target_accuracy"])
        stricter_target_accuracy = _format_metric(method_metrics["stricter_target_accuracy"])
        nongradable = method_metrics["nongradable"]
        predictions = nongradable["predictions"]
        print(f"[{method}] answered={answered}/{method_metrics['gradable_count']} "
              f"coverage={coverage} accuracy={accuracy} "
              f"(correct {method_metrics['correct']:g}/{answered}), "
              f"relax-target={relax_target_accuracy} "
              f"({method_metrics['relax_target_correct']:g}/{method_metrics['relax_target_total']}), "
              f"stricter-target={stricter_target_accuracy} "
              f"({method_metrics['stricter_target_correct']:g}/{method_metrics['stricter_target_total']}), "
              f"null={method_metrics['null']}")
        print(f"    non-gradable (unscored, n={nongradable['n']}): "
              f"keep={predictions['keep']} relax={predictions['relax']} "
              f"stricter={predictions['stricter']} remove={predictions['remove']} "
              f"null={nongradable['null']}")

def group_runs(decisions: list[dict]) -> list[list[dict]]:
    """Split a flat decisions file into one list per run index."""
    by_run: dict[int, list[dict]] = {}
    for decision in decisions:
        by_run.setdefault(decision.get("run", 0), []).append(decision)
    return [by_run[index] for index in sorted(by_run)]

def score_runs(decisions_by_run: list[list[dict]], tasks: list[dict], checkpoints: list[int]) -> dict:
    """Score one run directly, or several runs per checkpoint with stability and consensus."""
    if len(decisions_by_run) == 1:
        return {"methods": evaluate(decisions_by_run[0], tasks)}
    return {"checkpoints": checkpoint_results(decisions_by_run, tasks, checkpoints)}

def print_report(result: dict) -> None:
    """Print a single evaluation or the stability and consensus at each checkpoint."""
    if "methods" in result:
        print("\n=== Evaluation ===")
        print_summary(result["methods"])
        return
    for checkpoint, checkpoint_result in result["checkpoints"].items():
        print(f"\n=== Stability across {checkpoint} runs (gradable accuracy) ===")
        for method, method_stability in checkpoint_result["stability"].items():
            accuracy = method_stability["accuracy"]
            relax_target = method_stability["relax_target_accuracy"]
            runs_text = ", ".join(_format_metric(run_accuracy) for run_accuracy in method_stability["runs"])
            print(f"[{method}] accuracy mean={_format_metric(accuracy['mean'])} "
                  f"std={_format_metric(accuracy['std'])} "
                  f"(runs: {runs_text}); relax-target mean="
                  f"{_format_metric(relax_target['mean'])} std={_format_metric(relax_target['std'])}")
        print(f"\n=== Majority-vote consensus ({checkpoint} runs) ===")
        print_summary(checkpoint_result["consensus"])
