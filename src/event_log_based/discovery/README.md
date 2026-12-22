# Discovery

[`discover.py`](../../../discover.py) prepares review tasks from an XES event log without generating traces or calling a model. Use a [separate output directory](../../../README.md#discover-and-review-constraints-from-sepsis) to preserve the saved results.

## From an event log to a review task

1. [`minerful_discovery.py`](minerful_discovery.py) runs MINERful twice. The first run applies thresholds and pruning. The second supplies measures for constraints missing from the pruned specification.
2. [`build_decision_units.py`](build_decision_units.py) splits combined constraints such as `Succession(a, b)` into `Response(a, b)` and `Precedence(a, b)` and checks each separately. By default, event-based confidence must be at least 95% but below 100%, and trace-based confidence must reach 95%. At most one constraint remains per [hierarchy branch](../../utils/subsumption.py) and activity pair.
3. [`find_violating_traces.py`](find_violating_traces.py) uses Declare4Py to identify violating cases. A decision unit groups the selected constraint with its violating case IDs and the available weaker and stronger alternatives.
4. [`reasoning_task_set.py`](../reasoning/reasoning_task_set.py) separates prompt inputs from evaluation data. At review time, [`trace_rendering.py`](../reasoning/trace_rendering.py) converts case IDs into activity sequences.

## Output files

| File | Contents |
|---|---|
| `mined_model.json` | Pruned specification before splitting |
| `decision_units.json` | Selected constraints, violating case IDs and revision options |
| `gold_labels.json` | Reference labels and which constraints can be scored |
| `reasoning_tasks.json` | Tasks with a reference recommendation |
| `reasoning_tasks_full.json` | All tasks, only written with `--full-tasks` |
| `run_config.json` | Settings and counts, including `near_miss_constraints` before splitting |
