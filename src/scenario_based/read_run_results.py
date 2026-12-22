"""Read scenario-dialogue batches and saved evaluations without running the agents."""

from __future__ import annotations
from pathlib import Path
from src.scenario_based.dataset import DialogueProcess
from src.scenario_based.scoring import expert_errors
from src.utils.json_io import read_json

SOURCE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = SOURCE_ROOT / "outputs" / "scenario_dialogue" / "final_batch_2026-11-26.json"

def _normalize_run(run: dict) -> dict:
    return run if "repeat" in run else {**run, "repeat": run["run"]}

def _normalize_expert_error(error: dict) -> dict:
    return {key: value for key, value in error.items() if key != "matches_flagged_reading"}

def manifest_runs(path: Path) -> list[dict]:
    """One entry per repetition, including older batches that called the repeat number 'run'."""
    runs = [_normalize_run(run) for run in read_json(path)["runs"]]
    seen = set()
    for run in runs:
        key = (run["process"], run.get("start"), run["repeat"])
        if key in seen:
            raise ValueError(f"{path.name}: duplicate repetition {key}")
        seen.add(key)
    return runs

def run_chain(run: dict) -> list[Path]:
    return [SOURCE_ROOT / folder for folder in run["chain"]]

def method_chains(roots: tuple[Path, ...]) -> dict[str, list[list[Path]]]:
    """Find complete runs with counterexamples and stricter cases, including resumes across folders."""
    folders = {path.parent.name: path.parent for root in roots for path in root.glob("*/settings.json")}
    starts = {}
    resumes = {}
    for name, folder in folders.items():
        settings = read_json(folder / "settings.json")
        if not (settings.get("rule_tests") and settings.get("stricter_cases")):
            continue
        process = settings["process"]
        if parent := settings.get("resumed_from"):
            parent_name = Path(parent).name
            if (process, parent_name) in resumes:
                raise ValueError(f"{process}: multiple resumes of {parent_name}")
            resumes[process, parent_name] = folder
        else:
            starts[name] = process

    chains: dict[str, list[list[Path]]] = {}
    for name, process in starts.items():
        chain = [folders[name]]
        while resumed := resumes.get((process, chain[-1].name)):
            chain.append(resumed)
        final = chain[-1]
        if (final / "evaluation.json").exists() and not (final / "error.json").exists():
            chains.setdefault(process, []).append(chain)
    return chains

def read_evaluation(folder: Path) -> tuple[dict, dict]:
    summary = read_json(folder / "summary.json")
    evaluation = read_json(folder / "evaluation.json")
    rounds = [revision["after_round"] for revision in evaluation["revisions"]]
    if rounds != list(range(summary["completed_rounds"] + 1)):
        raise ValueError(f"{folder.name}: saved rounds do not run from 0 to the completed round")
    return summary, evaluation

def checked_expert_errors(folder: Path, history: list[dict], process: DialogueProcess, saved: list[dict]) -> list[dict]:
    errors = expert_errors(history, process)
    recorded = [_normalize_expert_error(error) for error in saved]
    if errors != recorded:
        raise ValueError(f"{folder.name}: recomputed judgment check differs from the saved one")
    return errors
