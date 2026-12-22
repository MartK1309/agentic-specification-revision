"""Plot written-rule Jaccard and reference rules enforced by round for the first repetition per process and start.

Coupling rules (Succession, ExclusiveChoice) are split into their component rules on both sides before comparing,
so a model that writes Response plus Precedence matches a reference that writes Succession. The script also prints
the mean and sample standard deviation of the final Jaccard across repetitions of each process and start.

The second figure shows the share of reference rules the specification enforces (gold_forced / gold_total in
evaluation.json), with filled markers where the specification has the same behavior as the reference."""

from __future__ import annotations
import argparse
import statistics
import sys
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

SOURCE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE_ROOT))

from src.scenario_based.dataset import load_process
from src.scenario_based.read_run_results import (
    DEFAULT_MANIFEST,
    manifest_runs,
    read_evaluation,
    run_chain,
)
from src.utils.declare_constraints import (
    REFERENCE_TEMPLATES,
    atoms,
    read_written,
    written,
)

FIGURE_FOLDER = SOURCE_ROOT / "outputs" / "figures"
DEFAULT_OUTPUT = FIGURE_FOLDER / "scenario-jaccard-progress.pdf"
DEFAULT_BEHAVIOR_OUTPUT = FIGURE_FOLDER / "scenario-behavior-progress.pdf"
PROCESS_LABELS = {
    "fracture": "Fracture treatment",
    "municipality": "Municipality",
    "university": "University admission",
}
PROCESS_COLORS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728"]
PROCESS_LINE_STYLES = ["-", "--", ":", "-."]
MAXIMUM_ROUND = 10


def split_rules(rules) -> set[str]:
    """The rules written out with every coupling split into its component rules."""
    return {written(part) for rule in rules for part in atoms(rule)}


def jaccard(ours: set[str], theirs: set[str]) -> float:
    return len(ours & theirs) / len(ours | theirs) if ours | theirs else 1.0


def run_scores(manifest_path: Path) -> list[dict]:
    runs = manifest_runs(manifest_path)
    references = {name: split_rules(load_process(name).reference_specification) for name in {run["process"] for run in runs}}
    scores = []
    for run in runs:
        folder = run_chain(run)[-1]
        _, evaluation = read_evaluation(folder)
        revisions = evaluation["revisions"]
        rounds = [revision["after_round"] for revision in revisions]
        reference = references[run["process"]]
        values = [jaccard(split_rules([read_written(text, REFERENCE_TEMPLATES) for text in revision["rules"]]), reference)
                  for revision in revisions]
        scores.append({"process": run["process"], "run": run["repeat"], "rounds": rounds, "jaccard": values,
                       "enforced": [revision["gold_forced"] / revision["gold_total"] for revision in revisions],
                       "equivalent": [revision["equivalent"] for revision in revisions]})
        if "start" in run:
            scores[-1]["start"] = run["start"]
    return scores


def label(process: str) -> str:
    return PROCESS_LABELS.get(process, process.replace("_", " ").title())


def new_axes(y_label: str):
    figure, axes = plt.subplots(figsize=(4.8, 4.8))
    axes.set_xlim(-0.2, MAXIMUM_ROUND + 0.2)
    axes.set_ylim(0.0, 1.03)
    axes.set_xticks(range(MAXIMUM_ROUND + 1))
    axes.set_xlabel("Round")
    axes.set_ylabel(y_label)
    axes.grid(alpha=0.25)
    return figure, axes


def save(figure, output_path: Path) -> None:
    figure.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, format="pdf")
    plt.close(figure)


def write_figure(scores: list[dict], output_path: Path) -> None:
    figure, axes = new_axes("Written-rule Jaccard similarity")
    for index, score in enumerate(scores):
        color = PROCESS_COLORS[index % len(PROCESS_COLORS)]
        axes.plot(score["rounds"], score["jaccard"], marker="o", markersize=3.5, linewidth=1.8,
                  linestyle=PROCESS_LINE_STYLES[index % len(PROCESS_LINE_STYLES)], color=color,
                  label=label(score["process"]))
        axes.scatter(score["rounds"][-1], score["jaccard"][-1], s=55, color=color, edgecolor="black",
                     linewidth=0.6, zorder=3)
    axes.legend(loc="lower right", frameon=False)
    save(figure, output_path)


def write_behavior_figure(scores: list[dict], output_path: Path) -> None:
    figure, axes = new_axes("Share of reference rules enforced")
    for index, score in enumerate(scores):
        color = PROCESS_COLORS[index % len(PROCESS_COLORS)]
        axes.plot(score["rounds"], score["enforced"], linewidth=1.8, color=color, label=label(score["process"]),
                  linestyle=PROCESS_LINE_STYLES[index % len(PROCESS_LINE_STYLES)])
        for round_number, value, equivalent in zip(score["rounds"], score["enforced"], score["equivalent"]):
            last = round_number == score["rounds"][-1]
            axes.scatter(round_number, value, s=55 if last else 22, color=color if equivalent else "white",
                         edgecolor="black" if last else color, linewidth=1.2 if equivalent and not last else 1.0,
                         zorder=3)
    process_legend = axes.legend(loc="lower right", frameon=False)
    axes.add_artist(process_legend)
    marker_handles = [
        Line2D([], [], marker="o", linestyle="", markersize=5, color="gray", markeredgecolor="dimgray",
               label="Same behavior as reference"),
        Line2D([], [], marker="o", linestyle="", markersize=5, color="gray", markerfacecolor="white",
               markeredgecolor="dimgray", label="Different behavior"),
    ]
    axes.legend(handles=marker_handles, loc="center right", frameon=False)
    save(figure, output_path)


def write_progress(scores: list[dict], start: str, output: Path, behavior_output: Path) -> None:
    if start:
        output = output.with_stem(f"{output.stem}-{start}")
        behavior_output = behavior_output.with_stem(f"{behavior_output.stem}-{start}")
    suffix = f" {start}" if start else ""
    first_runs = sorted((score for score in scores if score["run"] == 1), key=lambda score: score["process"])
    write_figure(first_runs, output)
    write_behavior_figure(first_runs, behavior_output)
    for score in first_runs:
        values = ", ".join(f"{value:.3f}" for value in score["jaccard"])
        enforced = ", ".join(f"{value:.3f}{'' if same else '*'}" for value, same in zip(score["enforced"], score["equivalent"]))
        print(f"{score['process']}{suffix} run 1: rounds 0-{score['rounds'][-1]}, Jaccard {values}")
        print(f"  reference rules enforced (* = different behavior) {enforced}")
    for process in sorted({score["process"] for score in scores}):
        finals = [score["jaccard"][-1] for score in scores if score["process"] == process]
        deviation = f"{statistics.stdev(finals):.3f}" if len(finals) > 1 else "n/a"
        print(f"{process}{suffix}: {len(finals)} runs, mean final Jaccard {statistics.mean(finals):.3f}, "
              f"standard deviation {deviation}")
    print(f"wrote {output}")
    print(f"wrote {behavior_output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--behavior-output", type=Path, default=DEFAULT_BEHAVIOR_OUTPUT)
    args = parser.parse_args()
    groups: dict[str, list[dict]] = {}
    for score in run_scores(args.manifest):
        groups.setdefault(score.get("start", ""), []).append(score)
    for start, scores in groups.items():
        write_progress(scores, start, args.output, args.behavior_output)

if __name__ == "__main__":
    main()
