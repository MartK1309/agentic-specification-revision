"""Build viewer/data.js from saved event-log-based review runs and print the agreement and flag counts per process.
Reads saved files only; no model calls."""

import json
import re
from collections import Counter
from pathlib import Path
from src.event_log_based.evaluation.collection_text_agreement import MODEL_ACTION
from src.event_log_based.evaluation.reference_agreement import majority_vote
from src.event_log_based.evaluation.reference_labeling import table17_weaker_forms

ROOT = Path(__file__).resolve().parents[2]
VIEWER = Path(__file__).resolve().parent / "viewer"
OUTPUTS = ROOT / "outputs"
COLLECTION = ROOT / "data" / "evaluation_collection"
METHOD = "prompt_injection"
RUN_COUNT = 5
SYNTHETIC_FOLDERS = {
    "Fracture": OUTPUTS / "collection_review_text" / "final14_repeat5" / "fracture_seed3",
    "Municipality": OUTPUTS / "collection_review_text" / "final14_repeat5_recovered" / "municipality_seed2",
    "University": OUTPUTS / "collection_review_text" / "final14_repeat5" / "university_seed1",
    "Surgery": OUTPUTS / "collection_review_text" / "final14_repeat5" / "surgery_seed1",
}
SEPSIS_FOLDER = OUTPUTS / "sepsis_review"
SEPSIS_RUN_FILES = [SEPSIS_FOLDER / f"repeat_{index}.json" for index in range(5)]
TEMPLATE_NAMES = {"Existence": "AtLeastOne", "AtMost1": "AtMostOne"}
PROMPT_PATTERN = re.compile(
    r"Domain context:\n(?P<description>.+?)\n\n"
    r"Use this domain knowledge to judge whether a violation is a legitimate exception in this process\.\n\n"
    r"Constraint:\n(?P<wording>.+?)\n\n"
    r"Cases the constraint breaks on \(each line is one case, activities in order\):\n(?P<traces>.+?)\n\n"
    r"Available actions: (?P<actions>[a-z, ]+)\n\n"
    r"(?:Relax options:\n(?P<relax>.+?)\n\n)?"
    r"(?:Stricter options:\n(?P<stricter>.+?)\n\n)?"
    r"Return your decision as .+", re.DOTALL)
TRACE_PATTERN = re.compile(r"(?:(\d+)x )?<(.*)>")
HIDDEN_PATTERN = re.compile(r"\(\+(\d+) more distinct variant\(s\) not shown\)")
OPTION_PATTERN = re.compile(r"\[\d+\] (.+)")
RULE_PATTERN = re.compile(r"(.+?)\((.*)\)")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def relative_source(path: Path) -> str:
    return str(path.relative_to(OUTPUTS))


def notation(template: str, activation: str, target: str | None) -> str:
    name = TEMPLATE_NAMES.get(template, template).replace(" ", "")
    return f"{name}({activation})" if target is None else f"{name}({activation}, {target})"


def full_match(pattern: re.Pattern, text: str) -> re.Match:
    match = pattern.fullmatch(text)
    if match is None:
        raise ValueError(f"Unexpected text: {text[:120]!r}")
    return match


def notation_from_rule(rule: str) -> str:
    match = full_match(RULE_PATTERN, rule)
    template, arguments = str(match[1]), str(match[2])
    return f"{TEMPLATE_NAMES.get(template, template).replace(' ', '')}({arguments})"


def traces_from_block(block: str) -> tuple[list[dict], int]:
    traces, hidden_variants = [], 0
    for line in block.splitlines():
        hidden = HIDDEN_PATTERN.fullmatch(line)
        if hidden:
            hidden_variants = int(hidden.group(1))
            continue
        found = full_match(TRACE_PATTERN, line)
        events = found.group(2).split(", ")
        cut = events[-1] == "..."
        traces.append({"count": int(found.group(1) or 1), "events": events[:-1] if cut else events, "cut": cut})
    return traces, hidden_variants


def offered_options(block: str | None, options: list[dict]) -> list[dict]:
    texts = [full_match(OPTION_PATTERN, line).group(1) for line in block.splitlines()] if block else []
    if len(texts) != len(options):
        raise ValueError(f"The prompt offers {len(texts)} options but the unit has {len(options)}")
    return [{"template": option["template"],
             "notation": notation(option["template"], option["activation"], option["target"]),
             "text": text} for option, text in zip(options, texts)]


def replacement_notation(decision: dict) -> str | None:
    chosen = decision.get(f"chosen_{decision['action']}") if decision.get("action") else None
    return notation(chosen["template"], chosen["activation"], chosen["target"]) if chosen else None


def vote_summary(majority: dict, decisions: list[dict], options: dict) -> dict:
    valid = [decision for decision in decisions if decision["action"] is not None]
    replacements = []
    for action in majority["tied_actions"]:
        by_template = {option["template"]: option["notation"] for option in options.get(action, [])}
        replacements += [by_template[template] for template in majority.get(f"{action}_templates", [])]
    return {"tied": majority["tied_actions"], "replacements": replacements,
            "counts": dict(Counter(decision["action"] for decision in valid)),
            "valid": len(valid), "flagged": sum(bool(decision.get("uncertain")) for decision in valid),
            "flag": bool(majority["uncertain"])}


def match_share(majority: dict, expected_action: str, expected_targets: list[str], options: dict) -> float:
    modes = majority["tied_actions"]
    share = 0.0
    for action in modes:
        if action != expected_action:
            continue
        if action in ("relax", "stricter"):
            by_template = {option["template"]: option["notation"] for option in options[action]}
            templates = majority.get(f"{action}_templates", [])
            share += sum(by_template[template] in expected_targets for template in templates) / len(templates)
        else:
            share += 1
    return share / len(modes)


def constraint_entry(constraint_notation: str, prompt: str, total_traces: int, relax_options: list[dict],
                     stricter_options: list[dict], decisions: list[dict], sources: list[Path], majority: dict,
                     reference: dict) -> tuple[str, dict]:
    match = full_match(PROMPT_PATTERN, prompt)
    traces, hidden_variants = traces_from_block(match["traces"])
    options = {"relax": offered_options(match["relax"], relax_options),
               "stricter": offered_options(match["stricter"], stricter_options)}
    if reference["settled"]:
        expected_action = MODEL_ACTION[reference["action"]]
        reference["match"] = match_share(majority, expected_action, reference["replacements"], options)
        reference["keep_all_match"] = expected_action == "keep"
    runs = [{"label": f"Run {index + 1}", "source": relative_source(source), "action": decision["action"],
             "replacement": replacement_notation(decision), "uncertain": decision.get("uncertain"),
             "rationale": decision.get("rationale") or ""}
            for index, (decision, source) in enumerate(zip(decisions, sources))]
    return match["description"], {
        "notation": constraint_notation, "wording": match["wording"], "total_traces": total_traces,
        "traces": traces, "hidden_variants": hidden_variants, "actions": match["actions"].split(", "),
        "options": options, "runs": runs, "vote": vote_summary(majority, decisions, options), "reference": reference,
    }


def decisions_by_unit(run_files: list[Path]) -> tuple[dict[str, list[dict]], dict[str, dict]]:
    runs = [[decision for decision in read_json(path) if decision["method"] == METHOD] for path in run_files]
    grouped: dict[str, list[dict]] = {}
    for run in runs:
        for decision in run:
            grouped.setdefault(decision["unit_id"], []).append(decision)
    if any(len(decisions) != len(run_files) for decisions in grouped.values()):
        raise ValueError("Every unit needs one decision per run")
    return grouped, {record["unit_id"]: record for record in majority_vote(runs)}


def process_entry(name: str, description: str, event_limit: int, constraints: list[dict]) -> dict:
    return {"name": name, "description": description, "event_limit": event_limit,
            "constraints": sorted(constraints, key=lambda constraint: constraint["notation"])}


def synthetic_process(name: str, folder: Path) -> dict:
    evaluation = read_json(folder / "text_evaluation.json")
    prompts = read_json(folder / "prompts.json")["prompts"]
    units = {unit["constraint"]: unit for unit in read_json(COLLECTION / name.lower() / "near_misses.json")}
    run_files = [folder / f"repeat_{index}.json" for index in range(RUN_COUNT)]
    grouped, majorities = decisions_by_unit(run_files)
    descriptions, constraints = set(), []
    for record in evaluation["units"]:
        if record["method"] != METHOD:
            continue
        unit_id = record["unit_id"]
        unit = units[unit_id]
        settled = record["determinate"]
        reference = {"source": "description", "settled": settled,
                     "action": record["document_action"] if settled else None,
                     "replacements": [notation_from_rule(target) for target in record["document_targets"]]
                     if settled and record["document_action"] in ("strengthen", "relax") else []}
        description, constraint = constraint_entry(
            notation_from_rule(unit_id), prompts[f"{unit_id} | {METHOD}"], len(unit["violating_trace_ids"]),
            unit["relax_options"], unit["stricter_targets"], grouped[unit_id], run_files, majorities[unit_id],
            reference)
        descriptions.add(description)
        constraints.append(constraint)
    if len(descriptions) != 1 or len(constraints) != len(grouped):
        raise ValueError(f"{name}: expected one description and one prompt per reviewed unit")
    return process_entry(name, descriptions.pop(), evaluation["run_config"]["max_events"], constraints)


def sepsis_process() -> dict:
    tasks = read_json(SEPSIS_FOLDER / "tasks.json")
    prompts = {record["unit_id"]: record["user_prompt"]
               for record in read_json(SEPSIS_FOLDER / "prompts.json")["prompts"] if record["method"] == METHOD}
    grouped, majorities = decisions_by_unit(SEPSIS_RUN_FILES)
    descriptions, constraints = set(), []
    for task in tasks:
        unit_id, prompt, evaluation = task["unit_id"], task["prompt"], task["evaluation"]
        constraint = prompt["constraint"]
        replacements = []
        if evaluation["gold_label"] == "relax":
            weaker = table17_weaker_forms(constraint["template"], constraint["activation"], constraint["target"])
            replacements = [notation(option["template"], option["activation"], option["target"])
                            for option in prompt["relax_options"] if option["template"] in weaker]
            if not replacements:
                raise ValueError(f"{unit_id}: no offered option matches the reference table")
        reference = {"source": "reference table", "settled": True, "action": evaluation["gold_label"],
                     "replacements": replacements}
        description, entry = constraint_entry(
            notation(constraint["template"], constraint["activation"], constraint["target"]), prompts[unit_id],
            len(prompt["violating_trace_ids"]), prompt["relax_options"], prompt["stricter_options"],
            grouped[unit_id], SEPSIS_RUN_FILES, majorities[unit_id], reference)
        descriptions.add(description)
        constraints.append(entry)
    if len(descriptions) != 1:
        raise ValueError("Sepsis: expected one description")
    max_events = read_json(SEPSIS_FOLDER / "evaluation.json")["run_config"]["max_events"]
    return process_entry("Sepsis", descriptions.pop(), max_events, constraints)


def summary_line(process: dict) -> str:
    settled = [constraint for constraint in process["constraints"] if constraint["reference"]["settled"]]
    unresolved = [constraint for constraint in process["constraints"] if not constraint["reference"]["settled"]]
    keep_all = sum(constraint["reference"]["keep_all_match"] for constraint in settled)
    agent = sum(constraint["reference"]["match"] for constraint in settled)
    flagged_settled = sum(constraint["vote"]["flag"] for constraint in settled)
    flagged_unresolved = sum(constraint["vote"]["flag"] for constraint in unresolved)
    unflagged_removals = sum(not constraint["vote"]["flag"] and constraint["vote"]["tied"] == ["remove"]
                             for constraint in unresolved)
    return (f"{process['name']}: settled {len(settled)}, keep all {keep_all}, agent {agent:g}, "
            f"settled flagged {flagged_settled}, unresolved flagged {flagged_unresolved}/{len(unresolved)}, "
            f"unflagged removals {unflagged_removals}")


def main() -> None:
    processes = [synthetic_process(name, folder) for name, folder in SYNTHETIC_FOLDERS.items()] + [sepsis_process()]
    output = VIEWER / "data.js"
    payload = json.dumps({"processes": processes}, ensure_ascii=False, indent=1)
    output.write_text(f"window.REPORT_DATA = {payload};\n", encoding="utf-8")
    for process in processes:
        print(summary_line(process))
    print(f"Wrote {output.name}.")


if __name__ == "__main__":
    main()
