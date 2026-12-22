# Evaluation collection

Four synthetic processes built from published Declare specifications. Both revision procedures use them.

| Folder | Source specification |
|---|---|
| `fracture/` | Di Ciccio et al. (2015), Section 2.1 |
| `municipality/` | Giovannetti et al. (2026), Section 2 |
| `university/` | Di Ciccio and Montali (2022), Example 1 and Table 3 |
| `surgery/` | Vespa et al. (2024), Section 5 (ERAS model) |

## Files per process

| File | Contents | Used in |
|---|---|---|
| `reference_model.json` | Published specification in MINERful JSON, never shown to an agent. For Surgery, only the 14 strongly recommended constraints. | Both, for evaluation |
| `documentation.txt` | Process description that restates the published constraints and describes allowed behavior, such as repetition and optional steps | Both. In domain-expert-based revision, only the domain expert agent sees it. |
| `event_log.xes` | 1,000 generated traces with noise | Event-log-based |
| `near_misses.json` | Near-miss constraints mined from the log, with their measures, violating trace IDs and weaker and stronger options | Event-log-based |
| `labels.json` | For each near miss, whether the description settles the decision and, if so, the supported action and replacement | Event-log-based, for evaluation |
| `starting_specifications/` | `1.json` is under-constrained, `2.json` over-constrained and `3.json` mixed | Domain-expert-based |

In a starting specification, the `type` of each constraint shows how it relates to the reference. `unchanged` constraints come from the reference, `weaker` and `stricter` ones replace the constraint in `gold_rule`, and `extra` ones have no counterpart.

## Event logs

We generated the logs from the full published specifications with MINERful's log maker and added 3% random insertions and deletions. Of three noisy logs per process, we kept the one with the most near misses (Fracture seed 3, Municipality seed 2, University seed 1 and Surgery seed 1). The folder names in `outputs/collection_review_text/` include these seeds.

Near misses have confidence in [0.95, 1.0). We mined them with hierarchy pruning and a coverage threshold of 0.125.

## Data versions

`manifest.json` lists the SHA-256 hash of each file, and saved runs record the hashes of their inputs. The four `labels.json` files and the Surgery `reference_model.json` changed after the runs, so their recorded hashes differ. The final scores use the current files.

## References
- Di Ciccio, C., Bernardi, M. L., Cimitile, M., & Maggi, F. M. (2015). Generating Event Logs Through the Simulation of Declare Models. In *Enterprise and Organizational Modeling and Simulation* (pp. 20-36). Springer. https://doi.org/10.1007/978-3-319-24626-0_2
- Di Ciccio, C., & Montali, M. (2022). Declarative Process Specifications: Reasoning, Discovery, Monitoring. In *Process Mining Handbook* (pp. 108-152). Springer. https://doi.org/10.1007/978-3-031-08848-3_4
- Giovannetti, A., Acitelli, G., Casciani, A., Di Ciccio, C., & Marrella, A. (2026). Customizable Declarative Process Specification Scenarios via Automated Planning. In *Business Process Management* (pp. 128-147). Springer. https://doi.org/10.1007/978-3-032-37777-7_10
- Vespa, M., Bellodi, E., Chesani, F., Loreti, D., Mello, P., Lamma, E., & Ciampolini, A. (2024). Probabilistic Compliance in Declarative Process Mining. In *PMAI 2024*, CEUR Workshop Proceedings 3779 (pp. 11-22). https://ceur-ws.org/Vol-3779/paper1.pdf
