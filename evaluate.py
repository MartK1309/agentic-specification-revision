"""Evaluation entry point: score a reasoning decisions file against the task set reference labels.

reason.py scores its own run on the way out. This entry point scores a decisions file
again from disk, so a result can be rebuilt without a model call.
"""
import os
from src.event_log_based.config import EvaluationConfig
from src.event_log_based.evaluation import reference_agreement
from src.utils.json_io import read_json, write_json

def main():
    config = EvaluationConfig()
    for path in (config.decisions, config.tasks):
        if not os.path.exists(path):
            raise SystemExit(f"{path} not found; run reason.py first or pass --decisions")
    tasks = read_json(config.tasks)
    decisions_by_run = reference_agreement.group_runs(read_json(config.decisions))
    task_unit_ids = {task["unit_id"] for task in tasks}
    unknown_unit_ids = {decision["unit_id"] for run_decisions in decisions_by_run
                        for decision in run_decisions} - task_unit_ids
    if unknown_unit_ids:
        raise SystemExit(f"{len(unknown_unit_ids)} decided units are not in {config.tasks}, "
                         f"for example {min(unknown_unit_ids)[0]}")
    print(f"Decisions: {config.decisions} ({len(decisions_by_run)} run(s))")
    print(f"Tasks: {config.tasks} ({len(tasks)} units)")

    checkpoints = config.stability_checkpoints or [len(decisions_by_run)]
    if any(not 1 <= checkpoint <= len(decisions_by_run) for checkpoint in checkpoints):
        raise SystemExit(f"stability checkpoints must lie between 1 and {len(decisions_by_run)}")
    evaluation = reference_agreement.score_runs(decisions_by_run, tasks, sorted(set(checkpoints)))
    write_json({"run_config": config.run_config(len(decisions_by_run), len(tasks)), **evaluation},
               config.output_path)
    reference_agreement.print_report(evaluation)
    print(f"Evaluation -> {config.output_path}")


if __name__ == "__main__":
    main()
