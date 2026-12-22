"""Write the Sepsis review in outputs/sepsis_review from the batches in this folder, and score it.
Repetitions 1-2 come from final14_table17_v1_repeat2 and 3-5 from final14_table17_v1_topup3, except for the 11 Not
Precedence constraints, whose five repetitions come from not_precedence_rerun. Run from the repository root:
  python outputs/sepsis_review/sources/combine_runs.py"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
SOURCES = Path(__file__).resolve().parent
OUTPUT = SOURCES.parent
FIRST, SECOND, RERUN = SOURCES / "final14_table17_v1_repeat2", SOURCES / "final14_table17_v1_topup3", SOURCES / "not_precedence_rerun"
METHODS = ("none", "prompt_injection")
REPEATS = 5
RECORD_FIELDS = ("unit_id", "method", "run", "action", "uncertain", "chosen_relax_index", "chosen_relax",
                 "chosen_stricter_index", "chosen_stricter", "rationale", "model", "temperature", "user_prompt", "usage")
SETTINGS_DROPPED = ("base_url", "domain_context_path", "git_commit", "generated_at", "inference_provider", "prompt_revision",
                    "defer_guidance", "show_scenarios")

def read(path):
    return json.loads(Path(path).read_text())

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n")

def without_defer(task: dict) -> dict:
    actions = [action for action in task["prompt"]["available_actions"] if action != "defer"]
    return {**task, "prompt": {**task["prompt"], "available_actions": actions}}

def combined_runs() -> tuple[list[list[dict]], list[dict]]:
    earlier = [read(FIRST / f"repeat_{index}.json") for index in range(2)] + [read(SECOND / f"repeat_{index}.json") for index in range(3)]
    rerun = [read(RERUN / f"repeat_{index}.json") for index in range(REPEATS)]
    rerun_tasks = {task["unit_id"]: task for task in read(RERUN / "tasks.json")}
    tasks = [rerun_tasks.get(task["unit_id"], without_defer(task)) for task in read(FIRST / "tasks.json")]
    runs = []
    for index, (old, new) in enumerate(zip(earlier, rerun)):
        records = [record for record in old if record["unit_id"] not in rerun_tasks] + new
        assert not any(record["action"] is None for record in records), "a repetition has failed calls"
        assert Counter((record["unit_id"], record["method"]) for record in records) == Counter(
            (task["unit_id"], method) for task in tasks for method in METHODS)
        runs.append([{field: {**record, "run": index}[field] for field in RECORD_FIELDS} for record in records])
    return runs, tasks

def main() -> None:
    from src.event_log_based.evaluation import reference_agreement
    runs, tasks = combined_runs()
    for index, records in enumerate(runs):
        write(OUTPUT / f"repeat_{index}.json", records)
    write(OUTPUT / "tasks.json", tasks)
    earlier_prompts, rerun_prompts = read(FIRST / "prompts.json"), read(RERUN / "prompts.json")
    assert earlier_prompts["system_instructions"] == rerun_prompts["system_instructions"]
    replaced = {(prompt["unit_id"], prompt["method"]): prompt for prompt in rerun_prompts["prompts"]}
    prompts = [replaced.get((prompt["unit_id"], prompt["method"]), prompt) for prompt in earlier_prompts["prompts"]]
    by_job = {(prompt["unit_id"], prompt["method"]): prompt["user_prompt"] for prompt in prompts}
    assert all(record["user_prompt"] == by_job[(record["unit_id"], record["method"])] for records in runs for record in records)
    write(OUTPUT / "prompts.json", {"system_instructions": earlier_prompts["system_instructions"], "prompts": prompts})
    settings = {key: value for key, value in read(FIRST / "inputs.json")["settings"].items() if key not in SETTINGS_DROPPED}
    settings |= {"repeat": REPEATS, "stability_checkpoints": list(range(1, REPEATS + 1)), "task_count": len(tasks),
                 "domain_context": "docs/grounding/care_protocol_table17_v1.md", "log": "data/sepsis/sepsis.xes"}
    result = reference_agreement.score_runs(runs, tasks, list(range(1, REPEATS + 1)))
    write(OUTPUT / "evaluation.json", {"run_config": settings, **result})
    write(OUTPUT / "summary.json", {"repeats": REPEATS, "records": sum(map(len, runs)), "failed_calls": 0,
          "keep_everything": sum(task["evaluation"]["gold_label"] == "keep" for task in tasks) / len(tasks),
          "answer_counts": {method: dict(Counter(record["action"] for records in runs for record in records
                                                 if record["method"] == method)) for method in METHODS}})
    reference_agreement.print_report(result)

if __name__ == "__main__":
    main()
