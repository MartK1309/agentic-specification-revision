"""Plot reference rules matched as written and too strict rules with the analyst's edits per round for one scenario-dialogue run of each starting specification."""

from __future__ import annotations
import argparse
import sys
from collections import Counter
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

SOURCE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE_ROOT))

from src.scenario_based.read_run_results import (
    DEFAULT_MANIFEST,
    manifest_runs,
    read_evaluation,
    run_chain,
)
from src.utils.json_io import read_json
from src.utils.subsumption import is_subsumed_by, safe_normalize

DEFAULT_OUTPUT_FOLDER = SOURCE_ROOT / "outputs" / "figures"
STARTS = {"under-constrained": "Underconstraining", "over-constrained": "Overconstraining", "mixed": "Mixed"}
ACTIONS = {"Added": "#e8892b", "Removed": "#8c8c8c", "Strengthened": "#786499", "Relaxed": "#408676",
           "Changed": "#c9b458"}
CHANGE_LABELS = {"stricter": "Strengthened", "weaker": "Relaxed", "neither": "Changed", "same behavior": "Changed"}
MATCHED_COLOR = "#2166ac"
TOO_STRICT_COLOR = "#b2182b"
PRECEDENCE_FAMILY = {"Precedence", "Alternate Precedence", "Chain Precedence"}
BEHAVIOR_STATES = {
    (True, True): ("o", "Behaviorally equivalent"),
    (False, True): ("^", "Complete, not sound"),
    (True, False): ("v", "Sound, not complete"),
    (False, False): ("x", "Neither sound nor complete"),
}
BAR_WIDTH = 0.56
STANDALONE_WIDTH = 453.5
PLOT_LEFT = 61
PLOT_WIDTH = 170
EDIT_BOTTOM = 27
PANEL_GAP = 16
BEHAVIOR_HEIGHT = 10
STATE_HEIGHT = 88.55056
TOP_MARGIN = 18.04944
LEGEND_LEFT = 256
LEGEND_HEADING_GAP = 14
REFERENCE_LINE_WIDTH = 1.4
MINIMUM_LEGEND_GAP = 5
LEGEND_HEADING_SIZE = 7
LEGEND_ENTRY_SIZE = 6
BEHAVIOR_MARKER_SIZE = 3.8
INK_DPI = 600
INK_THRESHOLD = 250
plt.rcParams.update({"font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8, "pdf.fonttype": 42, "svg.fonttype": "none"})


def change_direction(removed: dict, added: dict) -> str | None:
    old, new = safe_normalize(removed["template"]), safe_normalize(added["template"])
    if old is None or new is None:
        return None
    old_activities, new_activities = list(removed["activities"]), list(added["activities"])
    if old_activities == new_activities:
        if is_subsumed_by(new, old):
            return "Strengthened"
        if is_subsumed_by(old, new):
            return "Relaxed"
        return None
    if len(old_activities) == 2 and old_activities == new_activities[::-1]:
        if old == "Responded Existence" and new in PRECEDENCE_FAMILY:
            return "Strengthened"
        if old in PRECEDENCE_FAMILY and new == "Responded Existence":
            return "Relaxed"
    return None


def counted_actions(changes: list[dict], infer_replacements: bool = False) -> tuple[Counter, list[tuple[dict, dict, str]]]:
    """Edits per round and kind. A saved change carries its own direction; runs saved before the change action
    existed pair a removal and an addition of the same round instead."""
    applied = [change for change in changes if change["status"] == "applied"]
    counts = Counter((change["round"], CHANGE_LABELS[change["direction"]])
                     for change in applied if change["action"] == "change")
    removals = [change for change in applied if change["action"] == "remove"]
    additions = [change for change in applied if change["action"] == "add"]
    if not infer_replacements:
        counts.update((change["round"], "Removed") for change in removals)
        counts.update((change["round"], "Added") for change in additions)
        return counts, []
    candidates = [(removal_index, addition_index, direction)
                  for removal_index, removal in enumerate(removals)
                  for addition_index, addition in enumerate(additions)
                  if removal["round"] == addition["round"]
                  and (direction := change_direction(removal, addition)) is not None]
    removal_counts = Counter(removal_index for removal_index, _, _ in candidates)
    addition_counts = Counter(addition_index for _, addition_index, _ in candidates)
    pairs = [(removals[removal_index], additions[addition_index], direction)
             for removal_index, addition_index, direction in candidates
             if removal_counts[removal_index] == 1 and addition_counts[addition_index] == 1]
    paired = {id(change) for removal, addition, _ in pairs for change in (removal, addition)}
    counts.update((removal["round"], direction) for removal, _, direction in pairs)
    for change in applied:
        if id(change) not in paired and change["action"] != "change":
            counts[change["round"], "Added" if change["action"] == "add" else "Removed"] += 1
    return counts, pairs


def completed_rounds(run: dict) -> int:
    summary = read_json(run_chain(run)[-1] / "summary.json")
    return summary["completed_rounds"]


def run_data(run: dict, infer_replacements: bool = False) -> dict:
    chain = run_chain(run)
    folder = chain[-1]
    _, evaluation = read_evaluation(folder)
    revisions = evaluation["revisions"]
    settings = read_json(chain[0] / "settings.json")
    rounds = [revision["after_round"] for revision in revisions]
    changes = read_json(folder / "changes.json")
    counts, pairs = counted_actions(changes, infer_replacements)
    if sum(counts.values()) != sum(change["status"] == "applied" for change in changes) - len(pairs):
        raise ValueError(f"{folder.name}: counted edits do not add up to the applied changes")
    reference_size = revisions[0]["gold_total"]
    return {"folder": folder.name, "rounds": rounds, "counts": counts, "pairs": pairs,
            "reference_size": reference_size, "maximum_rounds": settings["maximum_rounds"],
            "behavior": [(revision["sound"], revision["complete"]) for revision in revisions],
            "matched": [revision["set_overlap"]["shared"] for revision in revisions],
            "too_strict": [len(revision["outside_gold"]) for revision in revisions]}


def style_axes(axes, maximum_round: int, top: int, label: str) -> None:
    axes.set_xlim(-0.6, maximum_round + 0.6)
    axes.set_xticks(range(maximum_round + 1))
    axes.set_ylim(-0.5, top + 0.7)
    axes.set_yticks(range(0, top + 1, 2 if top > 8 else 1))
    axes.set_ylabel(label)
    axes.grid(axis="y", alpha=0.22)
    axes.set_axisbelow(True)
    axes.spines[["top", "right"]].set_visible(False)
    axes.tick_params(labelsize=7)


def draw_line(axes, data: dict, key: str, color: str, dashed: bool) -> None:
    axes.plot(data["rounds"], data[key], color=color, linestyle="--" if dashed else "-", linewidth=1.5,
              marker="s" if dashed else "o", markersize=3.5, markerfacecolor="white", zorder=3)



def edit_top(runs: dict[str, dict]) -> int:
    return max(sum(value for (number, _), value in data["counts"].items() if number == round_number)
               for data in runs.values() for round_number in data["rounds"])


def shared_top(runs: dict[str, dict]) -> int:
    return max(max(data["reference_size"] for data in runs.values()), edit_top(runs))


def standalone_axes(figure, left: float, bottom: float, axes_width: float, axes_height: float, sharex=None):
    width, height = figure.get_figwidth() * 72, figure.get_figheight() * 72
    return figure.add_axes((left / width, bottom / height, axes_width / width, axes_height / height), sharex=sharex)


def legend_group(figure, heading: str, handles: list, top: float) -> tuple:
    width, height = figure.get_figwidth() * 72, figure.get_figheight() * 72
    text = figure.text(LEGEND_LEFT / width, top / height, heading, ha="left", va="top",
                       fontsize=LEGEND_HEADING_SIZE, fontweight="semibold")
    legend = figure.legend(handles=handles, loc="upper left",
                           bbox_to_anchor=(LEGEND_LEFT / width, (top - LEGEND_HEADING_GAP) / height), ncol=1,
                           frameon=False, borderaxespad=0, borderpad=0, handlelength=1.8, handletextpad=0.8,
                           labelspacing=0.8, fontsize=LEGEND_ENTRY_SIZE)
    return text, legend


def legend_ink(figure) -> tuple[float, float]:
    original_dpi = figure.dpi
    figure.set_dpi(INK_DPI)
    figure.canvas.draw()
    pixels = numpy.asarray(figure.canvas.buffer_rgba())[:, round(LEGEND_LEFT * INK_DPI / 72) - 2:, :3]
    figure.set_dpi(original_dpi)
    rows = numpy.flatnonzero((pixels < INK_THRESHOLD).any(axis=(1, 2)))
    height = figure.get_figheight() * 72
    return height - rows[0] * 72 / INK_DPI, height - (rows[-1] + 1) * 72 / INK_DPI


def ink_below_anchor(figure, heading: str, handles: list) -> tuple[float, float]:
    anchor = figure.get_figheight() * 72 - 1
    text, legend = legend_group(figure, heading, handles, anchor)
    ink_top, ink_bottom = legend_ink(figure)
    text.remove()
    legend.remove()
    return anchor - ink_top, anchor - ink_bottom


def write_start_figure(data: dict, maximum_round: int, top: int, bar_top: int, output_path: Path) -> float:
    if any(action == "Changed" and count for (_, action), count in data["counts"].items()):
        raise ValueError(f"{data['folder']}: the standalone key has no Changed entry")
    rule_height = STATE_HEIGHT / (top + 1.2)
    edit_height = rule_height * (bar_top + 0.7)
    behavior_bottom = EDIT_BOTTOM + edit_height + PANEL_GAP
    state_bottom = behavior_bottom + BEHAVIOR_HEIGHT + PANEL_GAP
    height = state_bottom + STATE_HEIGHT + TOP_MARGIN
    figure = plt.figure(figsize=(STANDALONE_WIDTH / 72, height / 72))
    state_axes = standalone_axes(figure, PLOT_LEFT, state_bottom, PLOT_WIDTH, STATE_HEIGHT)
    behavior_axes = standalone_axes(figure, PLOT_LEFT, behavior_bottom, PLOT_WIDTH, BEHAVIOR_HEIGHT, sharex=state_axes)
    edit_axes = standalone_axes(figure, PLOT_LEFT, EDIT_BOTTOM, PLOT_WIDTH, edit_height, sharex=state_axes)
    style_axes(state_axes, maximum_round, top, "Rules")
    style_axes(edit_axes, maximum_round, bar_top, "Rules changed")
    edit_axes.set_ylim(bottom=0)
    edit_axes.set_xlabel("Round")
    state_axes.axhline(data["reference_size"], color="black", linewidth=REFERENCE_LINE_WIDTH, zorder=2)
    draw_line(state_axes, data, "matched", MATCHED_COLOR, dashed=False)
    draw_line(state_axes, data, "too_strict", TOO_STRICT_COLOR, dashed=True)
    behavior_axes.set_axis_off()
    behavior_axes.set_ylim(-1, 1)
    for number, state in zip(data["rounds"], data["behavior"], strict=True):
        marker, _ = BEHAVIOR_STATES[state]
        behavior_axes.plot(number, 0, marker=marker, color="black", linestyle="none", markersize=BEHAVIOR_MARKER_SIZE,
                           markerfacecolor="black" if marker == "o" else "white")
    base = [0] * len(data["rounds"])
    for action, color in ACTIONS.items():
        values = [data["counts"][number, action] for number in data["rounds"]]
        edit_axes.bar(data["rounds"], values, width=BAR_WIDTH, bottom=base, color=color, linewidth=0)
        base = [below + value for below, value in zip(base, values)]
    line_handles = [Line2D([], [], color=MATCHED_COLOR, linewidth=1.5, marker="o", markersize=3.5,
                           markerfacecolor="white", label="Reference rules matched\nas written"),
                    Line2D([], [], color=TOO_STRICT_COLOR, linewidth=1.5, linestyle="--", marker="s",
                           markersize=3.5, markerfacecolor="white", label="Rules that are too strict"),
                    Line2D([], [], color="black", linewidth=1.4, label="Rules in reference\nspecification")]
    state_handles = [Line2D([], [], color="black", marker=marker, linestyle="none", markersize=BEHAVIOR_MARKER_SIZE,
                            label=label,
                            markerfacecolor="black" if marker == "o" else "white")
                     for marker, label in BEHAVIOR_STATES.values()]
    edit_handles = [Patch(color=color, label=action) for action, color in ACTIONS.items() if action != "Changed"]
    overlap_ink = ink_below_anchor(figure, "Rule overlap", line_handles)
    reference_line_top = state_bottom + (data["reference_size"] + 0.5) * rule_height + REFERENCE_LINE_WIDTH / 2
    overlap_top = reference_line_top + overlap_ink[0]
    behavior_ink = ink_below_anchor(figure, "Behavioral Similarity", state_handles)
    edit_ink = ink_below_anchor(figure, "Rule changes", edit_handles)
    overlap_ink_bottom = overlap_top - overlap_ink[1]
    edit_key_top = EDIT_BOTTOM + edit_height / 2 + (edit_ink[0] + edit_ink[1]) / 2
    behavior_ink_height = behavior_ink[1] - behavior_ink[0]
    group_gap = (overlap_ink_bottom - (edit_key_top - edit_ink[0]) - behavior_ink_height) / 2
    if group_gap < MINIMUM_LEGEND_GAP:
        raise ValueError(f"{data['folder']}: legend groups are {group_gap:.1f} pt apart")
    legend_group(figure, "Rule overlap", line_handles, overlap_top)
    legend_group(figure, "Behavioral Similarity", state_handles, overlap_ink_bottom - group_gap + behavior_ink[0])
    legend_group(figure, "Rule changes", edit_handles, edit_key_top)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, format="pdf", bbox_inches="tight", pad_inches=0.02)
    figure.savefig(output_path.with_suffix(".svg"), format="svg", bbox_inches="tight", pad_inches=0.02)
    plt.close(figure)
    return group_gap


def write_figure(runs: dict[str, dict], maximum_round: int, output_path: Path) -> None:
    top = shared_top(runs)
    figure = plt.figure(figsize=(7.2, 4.35))
    grid = figure.add_gridspec(3, len(STARTS), height_ratios=[1.6, 0.17, 1], left=0.08, right=0.99, bottom=0.32,
                               top=0.94, hspace=0.40, wspace=0.12)
    for column, (start, title) in enumerate(STARTS.items()):
        data = runs[start]
        state_axes = figure.add_subplot(grid[0, column])
        behavior_axes = figure.add_subplot(grid[1, column], sharex=state_axes)
        edit_axes = figure.add_subplot(grid[2, column], sharex=state_axes)
        figure_height = figure.get_figheight() * 72
        behavior_axes.set_position(behavior_axes.get_position().translated(0, 4 / figure_height))
        edit_axes.set_position(edit_axes.get_position().translated(0, 9 / figure_height))
        behavior_axes.set_axis_off()
        behavior_axes.set_ylim(-1, 1)
        for number, state in zip(data["rounds"], data["behavior"], strict=True):
            marker, _ = BEHAVIOR_STATES[state]
            behavior_axes.plot(number, 0, marker=marker, color="black", linestyle="none", markersize=3.8,
                               markerfacecolor="black" if marker == "o" else "white")
        style_axes(state_axes, maximum_round, top, "Rules" if column == 0 else "")
        state_axes.axhline(data["reference_size"], color="black", linewidth=1.4, zorder=2)
        draw_line(state_axes, data, "matched", MATCHED_COLOR, dashed=False)
        draw_line(state_axes, data, "too_strict", TOO_STRICT_COLOR, dashed=True)
        state_axes.set_title(title)
        style_axes(edit_axes, maximum_round, top, "Rules changed" if column == 0 else "")
        edit_axes.set_ylim(bottom=0)
        edit_axes.set_xlabel("Round")
        if column:
            state_axes.tick_params(labelleft=False)
            edit_axes.tick_params(labelleft=False)
        base = [0] * len(data["rounds"])
        for action, color in ACTIONS.items():
            values = [data["counts"][number, action] for number in data["rounds"]]
            edit_axes.bar(data["rounds"], values, width=BAR_WIDTH, bottom=base, color=color, linewidth=0)
            base = [below + value for below, value in zip(base, values)]
    line_handles = [Line2D([], [], color=MATCHED_COLOR, marker="o", markersize=3.5,
                           markerfacecolor="white", label="Reference rules matched as written"),
                    Line2D([], [], color=TOO_STRICT_COLOR, linestyle="--", marker="s", markersize=3.5,
                           markerfacecolor="white", label="Rules that are too strict"),
                    Line2D([], [], color="black", label="Rules in reference specification")]
    state_handles = [Line2D([], [], color="black", marker=marker, linestyle="none", label=label,
                            markerfacecolor="black" if marker == "o" else "white")
                     for marker, label in BEHAVIOR_STATES.values()]
    plotted_actions = {action for data in runs.values() for (_, action), count in data["counts"].items() if count}
    edit_handles = [Patch(color=color, label=action) for action, color in ACTIONS.items() if action in plotted_actions]
    for height, handles in [(0.14, line_handles), (0.085, state_handles), (0.03, edit_handles)]:
        figure.legend(handles=handles, loc="center", bbox_to_anchor=(0.5, height), ncol=len(handles),
                      columnspacing=1.4, handlelength=1.6, frameon=False)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, format="pdf", bbox_inches="tight", pad_inches=0.02)
    figure.savefig(output_path.with_suffix(".svg"), format="svg", bbox_inches="tight", pad_inches=0.02)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--process", default="surgery")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--infer-replacements", action="store_true", help="Pair removals and additions for legacy batches without explicit changes")
    parser.add_argument("--start", choices=list(STARTS), help="Draw one starting specification as a standalone figure")
    parser.add_argument("--output", type=Path, help="PDF path; defaults to outputs/figures")
    args = parser.parse_args()
    process_runs = [run for run in manifest_runs(args.manifest) if run["process"] == args.process]
    runs = {run["start"]: run_data(run, args.infer_replacements) for run in process_runs if run["repeat"] == args.repeat}
    missing_starts = set(STARTS) - set(runs)
    if missing_starts:
        raise ValueError(f"no repeat {args.repeat} run for {sorted(missing_starts)} in {args.manifest.name}")
    maximum_round = min(max(completed_rounds(run) for run in process_runs) + 1,
                        max(data["maximum_rounds"] for data in runs.values()))
    if args.start:
        output = args.output or DEFAULT_OUTPUT_FOLDER / f"scenario-{args.process}-{args.start}.pdf"
        gap = write_start_figure(runs[args.start], maximum_round, shared_top(runs), edit_top(runs), output)
        print(f"legend groups {gap:.1f} pt apart")
    else:
        output = args.output or DEFAULT_OUTPUT_FOLDER / f"scenario-{args.process}-rounds.pdf"
        write_figure(runs, maximum_round, output)
    for start, data in runs.items():
        print(f"{start} {data['folder']}: matched {data['matched']}, too strict {data['too_strict']}")
        print(f"  edits {sorted((key, value) for key, value in data['counts'].items() if value)}")
        for removal, addition, direction in data["pairs"]:
            print(f"  {direction} in round {removal['round']}: {removal['constraint']} -> {addition['constraint']}")
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
