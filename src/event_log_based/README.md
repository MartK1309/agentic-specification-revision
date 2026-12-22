# Event-log-based revision

An AI agent reviews one near-miss constraint at a time. It recommends whether to keep, relax, strengthen or remove the constraint. The mined specification stays unchanged.

- For an XES log, run [`discover.py`](../../discover.py) to [prepare the tasks](discovery/README.md), then [`reason.py`](../../reason.py) to review them.
- For a synthetic process, [`run_collection_review.py`](../../run_collection_review.py) uses the prepared near misses in the [evaluation collection](../../data/evaluation_collection/README.md).

See the [root README](../../README.md#run-new-experiments) for setup and commands.

## How the agent reviews a constraint

Both review scripts use the same [agent](reasoning/constraint_reasoner.py). The [prompt](reasoning/prompt_builder.py) includes the constraint, violating traces and available actions. In the reported experiments, the agent also receives a process description. The prompt omits confidence measures and the reference recommendation.

To relax or strengthen a constraint, the agent must select an offered replacement. If the evidence leaves the decision unresolved, the instructions ask the agent to keep the constraint provisionally, set `uncertain` to `true` and explain what information is missing.

In the [Fracture review](../../outputs/collection_review_text/final14_repeat5/fracture_seed3/), the agent recommended replacing `RespondedExistence(apply cast, remove cast)` with `Response(apply cast, remove cast)`. The saved response calls this action `stricter`, while the [documentation label](../../data/evaluation_collection/fracture/labels.json) calls it `strengthen`. Inspect the five responses in the [viewer](viewer/index.html) or see [how they are scored](evaluation/README.md).
