# Domain-expert-based revision

A process analyst agent revises a specification without an event log. It sees the specification but not the process description. A domain expert agent uses the description to judge generated scenarios without seeing the specification. Neither agent sees the reference specification.

## One round

1. The [process analyst agent](process_analyst.py) requests and selects scenarios that the current specification allows. The framework adds [counterexamples](counterexamples.py) that each violate one constraint.
2. The [domain expert agent](domain_expert.py) judges each scenario as acceptable or unacceptable and explains why.
3. The process analyst agent proposes changes and cites the judgments behind them. [`specification_checks.py`](specification_checks.py) checks each change before applying it, then compares the revised specification with all judgments so far.

The [dialogue runner](dialogue_runner.py) ends a run normally when the revised specification agrees with all judgments and the process analyst agent considers the scenarios sufficient. Pending counterexample checks and checks skipped because of the generation limit block normal completion. A run can also end at the round or token limit, or on an error.

## Running and resuming

Follow the [setup and run instructions](../../README.md#revise-a-specification-through-a-scenario-dialogue). To resume an interrupted run, repeat the command with the same process and starting specification number and add `--resume` followed by the previous run folder. The [recorder](run_recorder.py) checks that the inference settings and prompts match before reusing saved answers in a new run folder.

## Scoring and reports

Open the [results viewer](viewer/index.html) to follow a run, or use the [run index](../../outputs/scenario_dialogue/final_batch_2026-11-26.json). Each `chain` counts as one repetition. Its last folder contains the judgments in `feedback.json`, applied and rejected changes in `changes.json` and the stop reason in `summary.json`.

[`scoring.py`](scoring.py) compares the starting specification (round zero) and each revision with the reference specification. In `evaluation.json`, Jaccard similarity measures the overlap in written constraints, while behavioral equivalence means the specifications allow exactly the same behavior.

The reporting scripts [plot edits](../../scripts/plot_scenario_actions.py), [show progress across rounds](../../scripts/plot_scenario_progress.py) and [summarize judgments](../../scripts/summarize_expert_judgments.py). The progress script splits combined constraints before computing Jaccard similarity, so its values can differ from `set_overlap.jaccard` in `evaluation.json`.
