# Evaluating event-log-based revision

A recommendation matches the reference if the agent chooses the expected action and, for a relaxation or strengthening, an accepted replacement.

- **Sepsis.** [`reference_labeling.py`](reference_labeling.py) derives reference recommendations from [Table 17 of Cecconi et al. (2022)](../../../README.md#data-sources), as recorded in [`sepsis_reference.py`](sepsis_reference.py). The [saved review](../../../outputs/sepsis_review/) covers 35 constraints.
- **Synthetic processes.** [`call_score()`](collection_text_agreement.py) compares each response with its [documentation label](../../../data/evaluation_collection/README.md). For `explicit` and `implied` labels, it distinguishes action agreement from an exact match. For unresolved constraints (`flag`), we evaluated only the uncertainty flag.

## Combining five repetitions

The thesis and [viewer](../viewer/index.html) use the responses with a process description (`prompt_injection`). The saved files also contain responses without it (`none`), scored separately.

[`majority_vote()`](reference_agreement.py) counts votes for each action. For a relaxation or strengthening, only votes for that action count toward the replacement. Tied choices receive equal weight. The uncertainty flag is decided separately. With five valid responses, three flags are enough to flag the recommendation.

[`build_viewer.py`](../build_viewer.py) prints the agreement and flag counts. To rescore saved Sepsis decisions without calling a model, use [`evaluate.py`](../../../evaluate.py).
