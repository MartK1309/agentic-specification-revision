# Agentic Revision of Declarative Process Specifications

This repository contains the code, data and saved results for a Master's thesis in Business Informatics at Utrecht University. We investigated how AI agents can help process analysts revise declarative process specifications expressed in Declare, both with and without an event log.

- **[Event-log-based revision](src/event_log_based/README.md)** focuses on *near misses*, constraints discovered from an event log with high but imperfect confidence. An agent reviews each constraint using the violating traces and a process description. It recommends whether to keep, relax, strengthen or remove the constraint and can flag its recommendation for further review.
- **[Domain-expert-based revision](src/scenario_based/README.md)** revises a whole specification without an event log. A process analyst agent presents generated scenarios to a domain expert agent, which judges them using a process description. The process analyst agent receives the judgments and explanations, but not the description, and revises the specification over successive rounds.

## Explore the results

Download or clone the repository and open either `index.html` file locally in a browser. Both viewers include their data. You do not need Python, model credentials or the original Sepsis log.

Start with the Fracture process. In one viewer you can see why the agent recommended strengthening a mined constraint to `Response(apply cast, remove cast)`. In the other, you can see how the process analyst agent identified that this constraint was missing.

1. Open [`src/event_log_based/viewer/index.html`](src/event_log_based/viewer/index.html). Select **Fracture** and `RespondedExistence(apply cast, remove cast)`. Inspect the violating traces and process description that led the agent to recommend the stronger constraint in all five repetitions.
2. Open [`src/scenario_based/viewer/index.html`](src/scenario_based/viewer/index.html). Select **Fracture treatment**, starting specification **1** and the first run. In round 1, the domain expert agent rejected two scenarios that ended with `apply cast`. The process analyst agent cited [both judgments](outputs/scenario_dialogue/20261126T084602073566Z/feedback.json) when it [added the missing constraint](outputs/scenario_dialogue/20261126T084602073566Z/changes.json).

## Evaluation

We evaluated both procedures on four [synthetic processes](data/evaluation_collection/README.md) derived from published specifications (Fracture, Municipality, University and Surgery). We also evaluated event-log-based revision on the Sepsis Cases event log.

**Event-log-based revision.** We combined the recommendations for each constraint by majority vote across five repetitions. For the synthetic processes, we compared the recommendations with labels based on the process descriptions. Where a description left the decision unresolved, we evaluated only the uncertainty flag. For Sepsis, we compared the agent’s recommendations with [reference recommendations](src/event_log_based/evaluation/sepsis_reference.py) for 35 constraints.

**Domain-expert-based revision.** Each process has three starting specifications, one under-constrained, one over-constrained and one mixed. We ran each five times, giving [60 runs](outputs/scenario_dialogue/final_batch_2026-11-26/results_by_run.csv). Neither agent saw the reference specification. We measured the overlap between the written constraints using Jaccard similarity. We also checked whether the revised and reference specifications allowed exactly the same behavior.

## Check the saved results

These checks use the saved responses and make no model calls. Set up Python 3.11 from the repository root.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Check the scenario dialogues

Fetch the [scenario generator](#scenario-generator) source first. These checks do not require Docker. The first command checks 2,629 judgments across 60 runs against the reference specifications. The second plots revisions by round for University in `outputs/figures/`.

```bash
mkdir -p outputs/checks
python scripts/summarize_expert_judgments.py --output outputs/checks/expert_judgments.json
python scripts/plot_scenario_actions.py --process university
```

## Run new experiments

Use the [Python environment](#check-the-saved-results) above. For model calls, copy [`.env.example`](.env.example) to `.env` and set `INFERENCE_BASE_URL`, `INFERENCE_MODEL` and, if required, `INFERENCE_API_KEY`. Use an OpenAI-compatible endpoint that supports tool calls. The example file includes settings for OpenAI, OpenCode and a local Ollama model.

We used DeepSeek V4.1 Flash (`ocg/deepseek-v4.1-flash`) with high reasoning effort. New model calls may incur costs and produce different responses.

### Review constraints from a synthetic process

The [evaluation collection](data/evaluation_collection/README.md) includes the logs, near misses and labels, so you can try a single Fracture constraint without running discovery.

```bash
python run_collection_review.py --process fracture --methods prompt_injection \
  --include-unresolved --limit 1 --repeat 1 --label example
```

For the full review, use a new label because the runner reuses completed repetitions under the same label.

```bash
python run_collection_review.py --process fracture --methods prompt_injection \
  --include-unresolved --repeat 5 --label full_review
```

The other processes are `municipality`, `university` and `surgery`. `--include-unresolved` includes constraints for which only the uncertainty flag is scored.

### Discover and review constraints from Sepsis

Download the [Sepsis event log](#sepsis-event-log) and install a Java 21 JDK. Set `JAVA_HOME` to the JDK root or put `java` and `javac` on `PATH`.

`discover.py` uses MINERful to discover constraints. By default, near misses have event-based confidence of at least 95% but below 100% and trace-based confidence of at least 95%. Discovery makes no model calls. **Always specify a new output directory** because the default is `outputs/`, which contains the saved discovery results.

```bash
python discover.py --output-dir outputs/new_sepsis
python reason.py --input-tasks outputs/new_sepsis/reasoning_tasks.json \
  --grounding-methods '["prompt_injection"]' --repeat 5 \
  --output-decisions outputs/new_sepsis/reasoning_decisions.json \
  --output-evaluation outputs/new_sepsis/reasoning_eval.json
```

By default, the task file contains only constraints with a Sepsis reference recommendation. `reason.py` uses the [Sepsis process description](docs/grounding/care_protocol_table17_v1.md). Omit `--grounding-methods` to run both conditions.

<details>
<summary>Use your own XES event log and process description</summary>

Replace `my_log.xes` and `description.txt` with your own paths. Request the full task set because the Sepsis reference recommendations do not apply to other processes.

```bash
python discover.py --log-path my_log.xes --output-dir outputs/my_log --full-tasks
python reason.py --log-path my_log.xes --full \
  --input-tasks-full outputs/my_log/reasoning_tasks_full.json \
  --domain-context-path description.txt --grounding-methods '["prompt_injection"]' \
  --output-decisions outputs/my_log/reasoning_decisions.json \
  --output-evaluation outputs/my_log/reasoning_eval.json
```

</details>

### Revise a specification through a scenario dialogue

With the [scenario generator](#scenario-generator) source in place, list the processes and starting specifications without calling a model.

```bash
python run_scenario_dialogue.py --command preview
```

To start a dialogue, install a Java 21 JDK and build the Docker image described below. This example starts from the under-constrained Fracture specification. Use `2` for the over-constrained specification or `3` for the mixed specification.

```bash
python run_scenario_dialogue.py --command run --process fracture \
  --starting-specification-number 1 --output outputs/new_dialogues
```

See the [dialogue guide](src/scenario_based/README.md) for resuming a run and interpreting its scores.

## Additional setup

### Sepsis event log

The original [Sepsis Cases event log](https://doi.org/10.4121/uuid:915d2bfb-7e84-49ad-a286-dc35f063a460) is distributed separately by 4TU.ResearchData. You need it only for new Sepsis discovery or review runs.

```bash
mkdir -p data/sepsis
curl -fL https://data.4tu.nl/file/33632f3c-5c48-40cf-8d8f-2db57f5a6ce7/643dccf2-985a-459e-835c-a82bce1c0339 | gunzip > data/sepsis/sepsis.xes
```

The SHA-256 checksum of the unpacked file is `b501d2063678b9471e3cb1be04d961f924ae5be6ecc8154701bb57a24c7ae0ab`.

### Scenario generator

The dialogue code imports `builders.py` from [ScenarioGeneration](https://github.com/AlessandraGiovannetti/ScenarioGeneration). Use Git to fetch the source into a fresh directory, even if you already have the Docker image.

```bash
git clone --no-checkout https://github.com/AlessandraGiovannetti/ScenarioGeneration.git third_party/scenario_generator
git -C third_party/scenario_generator checkout --detach 452ac0a9f8c60d0d41abab0043a2e575d677e5e0
```

Only new dialogues need the Docker image. The runner uses the active Docker context unless you set `SCENARIO_GENERATOR_DOCKER_CONTEXT`.

```bash
docker build -t scenario-gen:452ac0a third_party/scenario_generator
```

<details>
<summary>Environment used for the reported dialogues</summary>

We built the image with ScenarioGeneration's `dockerfile` at `452ac0a`. It contained Python 3.11.16, pandas 3.0.6 and [ForbidIterative](https://github.com/IBM/forbiditerative) at `050970b56c95fd5c25b8cf81c8fa95b51dd59bdd`. The `dockerfile` does not pin these versions, so a new build can differ.

</details>

## Saved results

| Experiment | Where to start |
|---|---|
| Sepsis discovery | [Discovery settings](outputs/run_config.json), [mined specification](outputs/mined_model.json), [decision units](outputs/decision_units.json) and [reference labels](outputs/gold_labels.json) |
| Sepsis review | [Tasks, prompts, five repetitions and scores](outputs/sepsis_review/) |
| Synthetic processes | [Reviews of all four processes](outputs/collection_review_text/final14_repeat5/). For Municipality, use the [recovered results](outputs/collection_review_text/final14_repeat5_recovered/municipality_seed2/), which replace 14 failed responses without adding repetitions. |
| Scenario dialogues | [Run index](outputs/scenario_dialogue/final_batch_2026-11-26.json), [per-run scores](outputs/scenario_dialogue/final_batch_2026-11-26/results_by_run.csv) and [judgments that disagree with the reference specification](outputs/scenario_dialogue/final_batch_2026-11-26_expert_judgments.json) |

<details>
<summary>How to read the original batches and resumed runs</summary>

The [Sepsis source batches](outputs/sepsis_review/sources/) include call records and `combine_runs.py`, which combines the batches into the saved review. We collected the 11 `NotPrecedence` constraints separately using the current wording. The original `batch_driver.py` files refer to modules that have since moved and are kept as records only.

In the dialogue index, each `chain` lists the folders for one repetition, including any resumes. The final folder contains `evaluation.json`, `summary.json` and one `round_NN/` folder per completed round. The reporting scripts use this index. The dialogue viewer builder scans run folders instead, so rebuilding it after adding runs to `outputs/scenario_dialogue/` can include additional runs.

</details>

## Repository layout

| Path | Contents |
|---|---|
| [`src/event_log_based/`](src/event_log_based/README.md) | Source code for **event-log-based revision**: [discovery](src/event_log_based/discovery/README.md), agent recommendations, [evaluation](src/event_log_based/evaluation/README.md) and results viewer |
| [`src/scenario_based/`](src/scenario_based/README.md) | Source code for **domain-expert-based revision**: agent dialogue, scenario selection, revision checks, scoring and results viewer |
| [`src/utils/`](src/utils/) | Source code shared by both procedures: Declare templates, constraint relationships, model settings and interfaces to external tools |
| [`data/evaluation_collection/`](data/evaluation_collection/README.md) | Synthetic event logs, process descriptions, labels, starting specifications and reference specifications |
| [`data/logical_negations/`](data/logical_negations/README.md) | Logical negations of Declare templates used to generate counterexamples |
| [`scripts/`](scripts/) | Figures and summaries of the saved dialogues |
| [`outputs/`](outputs/) | [Saved results](#saved-results) reported in the thesis |

## Third-party code

- [`third_party/minerful/`](third_party/minerful/) contains [MINERful](https://github.com/cdc08x/MINERful) at commit `a5c5054e91c77d6b6525a63faa7ee3e7576067c8`, unchanged under GPL-3.0. Discovery runs its JAR. The scenario dialogue uses `lib/automaton.jar` and MINERful's regular expressions for satisfied constraints.
- [ScenarioGeneration](#scenario-generator) has no license file, so this repository does not include a copy. The Python checker and Docker build use the same revision from the author's repository.

## Data sources

- **Sepsis event log.** Mannhardt, F. (2016). [*Sepsis Cases - Event Log*](https://doi.org/10.4121/uuid:915d2bfb-7e84-49ad-a286-dc35f063a460). Version 1. 4TU.ResearchData. Dataset. The saved results and viewer data contain traces from this log. These traces fall under the [4TU General Terms of Use](https://doi.org/10.4121/resource:terms_of_use), for non-commercial use only. Anyone who distributes them further must include this acknowledgment.
- **Sepsis reference recommendations.** We derived the recommendations from Table 17 of Cecconi, A., De Giacomo, G., Di Ciccio, C., Maggi, F. M., & Mendling, J. (2022). [Measuring the interestingness of temporal logic behavioral specifications in process mining](https://doi.org/10.1016/j.is.2021.101920). *Information Systems*, 107, 101920.
- **Synthetic processes.** The [evaluation collection](data/evaluation_collection/README.md#references) lists the published specifications for all four processes.

## License

This repository is licensed under [GPL-3.0](LICENSE), with two exceptions. The Sepsis traces in the saved results and viewer data remain subject to the [4TU terms](#data-sources). MINERful's bundled libraries retain their [own licenses](third_party/minerful/licenses/).
