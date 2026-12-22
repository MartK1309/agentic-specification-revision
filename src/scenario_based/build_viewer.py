"""Build viewer/data.js from saved scenario-dialogue runs. Reads saved files only; no model or
generator calls. Scans both the probe runs under outputs/probes/scenario_dialogue and the runs of
this stage under outputs/scenario_dialogue, so a chain may continue from a probe run."""

from __future__ import annotations
import json
from pathlib import Path
from src.scenario_based.dataset import (
    DialogueProcess,
    load_process_variants,
    load_processes,
)
from src.scenario_based.read_run_results import (
    SOURCE_ROOT,
    checked_expert_errors,
    method_chains,
    read_evaluation,
)
from src.scenario_based.scoring import evaluate_revisions
from src.utils.declare_constraints import REFERENCE_TEMPLATES, read_written, written
from src.utils.json_io import read_json

OUTPUT_ROOTS = (SOURCE_ROOT / "outputs" / "probes" / "scenario_dialogue", SOURCE_ROOT / "outputs" / "scenario_dialogue")
VIEWER = Path(__file__).resolve().parent / "viewer"
CHECKED_FIELDS = ("sound", "complete", "equivalent", "gold_missing", "outside_gold")
SETTINGS_FIELDS = ("model", "reasoning_effort", "maximum_rounds", "scenarios_per_round", "token_limit", "rule_tests",
                   "stricter_cases")

def text(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""

def saved_artifact(path: Path, filename: str, step: str, visited: set[Path] | None = None) -> Path | None:
    target = path / filename
    if target.exists():
        return target
    visited = set() if visited is None else visited
    if path in visited:
        return None
    visited.add(path)
    reused = path / f"{step}_reused.json"
    origin = read_json(reused).get("from") if reused.exists() else None
    if not origin and (path / f"{step}_output.json").exists():
        settings = path.parent / "settings.json"
        parent = read_json(settings).get("resumed_from") if settings.exists() else None
        origin = str(Path(parent) / path.name) if parent else None
    if not origin:
        return None
    previous = Path(origin)
    candidates = [previous if previous.is_absolute() else SOURCE_ROOT / previous]
    archive = SOURCE_ROOT / "outputs" / "archive" / "scenario_dialogue_development"
    if archive.exists():
        candidates += sorted(archive.glob(f"*/{previous.parent.name}/{previous.name}"))
    for candidate in candidates:
        if candidate.is_dir():
            found = saved_artifact(candidate, filename, step, visited)
            if found is not None:
                return found
    return None

def prompt_view(path: Path) -> dict:
    """The two steps the analyst runs, and the expert judgment step, as they were sent."""
    analyst, expert = [], []
    for name, label, target in (("selection", "Selection step", analyst), ("revision", "Revision step", analyst),
                                ("expert", "Judgment step", expert)):
        prompt = saved_artifact(path, f"{name}_prompt.txt", name)
        instructions = saved_artifact(path, f"{name}_instructions.txt", name)
        if prompt is not None:
            target.append({"label": label, "prompt": text(prompt),
                           "instructions": text(instructions) if instructions is not None else ""})
    return {"analyst": analyst, "expert": expert}

def initial_selection_view(folder: Path) -> dict:
    path = folder / "initial_selection"
    return {"prompt": next(iter(prompt_view(path)["analyst"]), None), "generation_calls": generation_calls(path)}

def generation_result_key(result):
    if isinstance(result, dict):
        return {key: generation_result_key(value) for key, value in result.items() if key != "already_judged"}
    if isinstance(result, list):
        return [generation_result_key(value) for value in result]
    return result

def generation_calls(path: Path) -> list[dict] | None:
    generation = saved_artifact(path, "generation.json", "selection")
    saved = read_json(generation) if generation is not None else None
    messages_path = saved_artifact(path, "selection_messages.json", "selection")
    if messages_path is None:
        return saved
    parts = [part for message in read_json(messages_path) for part in message.get("parts", [])
             if part.get("tool_name") == "generate_scenarios"]
    replies = {part.get("tool_call_id"): part for part in parts
               if part.get("part_kind") in ("tool-return", "retry-prompt")}
    remaining = list(saved or [])
    calls = []
    for part in parts:
        if part.get("part_kind") != "tool-call":
            continue
        arguments = part.get("args") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {"raw_arguments": arguments}
        request = arguments.get("request", arguments) if isinstance(arguments, dict) else {"raw_arguments": arguments}
        reply = replies.get(part.get("tool_call_id"), {})
        result = reply.get("content")
        if reply.get("part_kind") == "retry-prompt":
            result = {"error": result}
        matching = next((index for index, entry in enumerate(remaining)
                         if generation_result_key(entry.get("result")) == generation_result_key(result) and isinstance(request, dict)
                         and all(entry.get("request", {}).get(key) == value for key, value in request.items())), None)
        if matching is not None:
            calls.append(remaining.pop(matching))
        else:
            calls.append({"request": request, "result": result})
    return calls + remaining

def change_text(change: dict) -> str:
    if "replaced_constraint" in change:
        return f"{change['replaced_constraint']} → {change['constraint']}"
    return change["constraint"]

def round_view(folder: Path, number: int, feedback: dict, tests: list[dict]) -> dict:
    path = folder / f"round_{number:02d}"
    shown, record = read_json(path / "shown_scenarios.json"), read_json(path / "round.json")
    cases = []
    for scenario in shown["scenarios"]:
        item = feedback[f"r{number}_{scenario['id']}"]
        cases.append({"id": item["feedback_id"], "activities": scenario["activities"],
                      "judgment": item["judgment"], "explanation": item["explanation"],
                      "tests": [entry["rule"] for entry in tests
                                if entry["shown"] and entry["round"] == number and entry["scenario_id"] == scenario["id"]]})
    changes = [{"action": change["action"], "rule": change_text(change), "feedback_ids": change["feedback_ids"],
                "reason": change["reason"], "applied": True} for change in record["applied_changes"]]
    changes += [{"action": change["action"], "rule": change_text(change), "feedback_ids": change["feedback_ids"],
                 "reason": change["reason"], "applied": False, "rejection": change.get("rejection", "")}
                for change in record["rejected_changes"]]
    return {"round": number, "model_before": shown["model"], "model_after": record["model_after"],
            "cases": cases, "changes": changes, "prompts": prompt_view(path),
            "generation_calls": generation_calls(path),
            "sufficient": record["behavior_sufficiently_shown"], "sufficiency_reason": record["sufficiency_reason"]}

def run_view(chain: list[Path], process: DialogueProcess) -> dict:
    final = chain[-1]
    summary, saved = read_evaluation(final)
    history, tests = read_json(final / "feedback.json"), read_json(final / "rule_tests.json")
    feedback = {item["feedback_id"]: item for item in history}
    rounds = [round_view(final, number, feedback, tests) for number in range(1, summary["completed_rounds"] + 1)]
    start = read_json(final / "starting_model.json")
    revisions = [[read_written(item, REFERENCE_TEMPLATES) for item in model]
                 for model in [start] + [item["model_after"] for item in rounds]]
    scores = evaluate_revisions(revisions, process)
    saved_revisions: list[dict] = saved["revisions"]
    if len(scores) != len(saved_revisions):
        raise ValueError(f"{final.name}: recomputed {len(scores)} scores, saved {len(saved_revisions)}")
    for index, actual in enumerate(scores):
        stored = saved_revisions[index]
        for field in CHECKED_FIELDS:
            if actual.get(field) != stored.get(field):
                raise ValueError(f"{final.name}: {field} differs from the saved evaluation")
    last = scores[-1]
    counterexamples = []
    for field, kind in (("shortest_case_model_allows_gold_forbids", "allows"),
                        ("shortest_case_gold_allows_model_forbids", "forbids")):
        if last.get(field) is not None:
            counterexamples.append({"kind": kind, "activities": last[field]})
    usage = [read_json(folder / "summary.json")["usage_totals"] for folder in chain
             if (folder / "summary.json").exists()]
    settings = read_json(chain[0] / "settings.json")
    return {"folders": [folder.name for folder in chain], "start": start, "rounds": rounds,
            "settings": {key: settings.get(key) for key in SETTINGS_FIELDS},
            "initial_selection": initial_selection_view(final),
            "stop_reason": summary["stop_reason"],
            "scores": [{key: score.get(key) for key in ("satisfiable", "sound", "complete", "equivalent",
                                                        "gold_missing", "outside_gold", "rules")} for score in scores],
            "counterexamples": counterexamples,
            "expert_errors": checked_expert_errors(final, history, process, saved["expert_errors"]),
            "totals": {"rounds": len(rounds), "cases": len(history),
                       "rule_tests": sum(entry["shown"] for entry in tests),
                       "requests": sum(item["requests"] for item in usage),
                       "output_tokens": sum(item["output_tokens"] for item in usage)}}

def process_view(process: DialogueProcess, chains: list[list[Path]]) -> dict:
    starts = {variant.starting_specification_number: variant for variant in load_process_variants(process.folder)}
    groups: dict[str, dict] = {}
    for chain in chains:
        settings = read_json(chain[0] / "settings.json")
        number = settings.get("starting_specification_number")
        if number is not None:
            start = starts[number]
            if sorted(read_json(chain[0] / "starting_model.json")) != sorted(written(rule) for rule in start.starting_specification):
                raise ValueError(f"{chain[0].name}: start differs from starting specification {number}")
            key, description = str(number), start.starting_description
            label = f"{number} ({start.starting_label})" if start.starting_label else str(number)
            types = {entry["rule"]: entry for entry in start.starting_constraint_types}
        else:
            source = (settings.get("starting_source") or "unknown").split(",")[0]
            key, label, description, types = f"earlier: {source}", f"Earlier start ({source})", "", {}
        group = groups.setdefault(key, {"key": key, "label": label, "description": description,
                                        "rule_types": types, "runs": []})
        group["runs"].append(run_view(chain, process))
    for group in groups.values():
        group["runs"].sort(key=lambda run: run["folders"][0])
    ordered = sorted(groups.values(), key=lambda group: (not group["key"].isdigit(),
                                                         int(group["key"]) if group["key"].isdigit() else 0,
                                                         group["key"]))
    print(process.folder, {group["key"]: [run["folders"] for run in group["runs"]] for group in ordered})
    return {"key": process.folder, "name": process.name, "documentation": process.documentation,
            "activities": process.activities, "gold": [written(rule) for rule in process.reference_specification], "starts": ordered}

def main() -> None:
    chains = method_chains(OUTPUT_ROOTS)
    data = {"processes": [process_view(process, chains[process.folder]) for process in load_processes()
                          if process.folder in chains]}
    VIEWER.mkdir(exist_ok=True)
    (VIEWER / "data.js").write_text("window.REPORT_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n",
                                    encoding="utf-8")
    print("wrote", VIEWER / "data.js")

if __name__ == "__main__":
    main()
