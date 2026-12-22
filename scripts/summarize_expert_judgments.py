"""Count the expert judgments that disagree with the reference for each starting specification of a scenario-dialogue batch."""

from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE_ROOT))

from src.scenario_based.dataset import load_process
from src.scenario_based.read_run_results import (
    DEFAULT_MANIFEST,
    checked_expert_errors,
    manifest_runs,
    read_evaluation,
    run_chain,
)
from src.utils.json_io import read_json

PROCESS_ORDER = ("fracture", "municipality", "surgery", "university")
START_ORDER = ("under-constrained", "over-constrained", "mixed")


def run_errors(run: dict) -> tuple[int, list[dict]]:
    """Recompute the judgment check of one run and confirm it matches the check saved at the end of the run."""
    chain = run_chain(run)
    final = chain[-1]
    _, evaluation = read_evaluation(final)
    settings = read_json(chain[0] / "settings.json")
    process = load_process(run["process"], starting_specification_number=settings.get("starting_specification_number"))
    history = read_json(final / "feedback.json")
    errors = checked_expert_errors(final, history, process, evaluation["expert_errors"])
    return len(history), errors


def judgment_counts(runs: list[dict]) -> list[dict]:
    rows = []
    for process_name in PROCESS_ORDER:
        for start in START_ORDER:
            row = {"process": process_name, "start": start, "runs": 0, "judgments": 0, "incorrect_acceptances": 0,
                   "incorrect_rejections": 0, "runs_with_incorrect_judgment": 0}
            for run in runs:
                if run["process"] != process_name or run["start"] != start:
                    continue
                judgments, errors = run_errors(run)
                row["runs"] += 1
                row["judgments"] += judgments
                row["incorrect_acceptances"] += sum(error["judgment"] == "acceptable" for error in errors)
                row["incorrect_rejections"] += sum(error["judgment"] == "unacceptable" for error in errors)
                row["runs_with_incorrect_judgment"] += bool(errors)
            rows.append(row)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, help="defaults to <manifest name>_expert_judgments.json next to it")
    arguments = parser.parse_args()
    rows = judgment_counts(manifest_runs(arguments.manifest))
    total = {key: sum(row[key] for row in rows) for key in rows[0] if key not in ("process", "start")}
    output = arguments.output or arguments.manifest.with_name(f"{arguments.manifest.stem}_expert_judgments.json")
    manifest = arguments.manifest.resolve()
    if manifest.is_relative_to(SOURCE_ROOT):
        manifest = manifest.relative_to(SOURCE_ROOT)
    output.write_text(json.dumps({"manifest": str(manifest),
                                  "by_starting_specification": rows, "total": total}, indent=2) + "\n")
    print(json.dumps(total))


if __name__ == "__main__":
    main()
