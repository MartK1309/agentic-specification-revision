"""LLM reasoning-stage entry point, separate from the discovery stage in discover.py."""

import asyncio
import os
from dotenv import load_dotenv
from src.event_log_based.config import ReasoningConfig
from src.event_log_based.discovery.log_loader import load_log
from src.event_log_based.evaluation import reference_agreement
from src.event_log_based.reasoning import domain_context, trace_rendering
from src.event_log_based.reasoning.constraint_reasoner import ConstraintReasoner
from src.event_log_based.reasoning.prompt_builder import system_instructions_hash
from src.utils.json_io import read_json, write_json
from src.utils.llm_settings import check_model_access

def resolve_output_paths(config: ReasoningConfig) -> tuple[str, str]:
    """Decisions and evaluation paths for one run.

    Every setting that changes what a run produces adds a suffix, so two runs that differ in
    any of them cannot overwrite each other. The injected document is one of those settings,
    and it only names the file when a method actually reads it.
    """
    parts = [f"instructions-{system_instructions_hash(config.prompt_switches)[:12]}"]
    if "prompt_injection" in config.grounding_methods:
        parts.append(os.path.splitext(os.path.basename(config.domain_context_path))[0])
    if config.full:
        parts.append("full")
    if config.gradable_only:
        parts.append("gradable")
    if config.limit is not None:
        parts.append(f"subset{config.limit}")
    if config.repeat > 1:
        parts.append(f"repeat{config.repeat}")
    if config.temperature != 0.0:
        parts.append(f"temp{config.temperature:g}")
    if config.show_measures:
        parts.append("measures")
    if not config.show_traces:
        parts.append("notraces")
    if not config.thinking:
        parts.append("nothinking")
    suffix = "".join(f".{part}" for part in parts)
    return (str(config.output_decisions).replace(".json", f"{suffix}.json"),
            str(config.output_evaluation).replace(".json", f"{suffix}.json"))


def main():
    config = ReasoningConfig()
    check_model_access(config)
    load_dotenv()

    print("=== Loading event log ===")
    log = load_log(config.log_path)
    # Map each case id to its events so traces can be rendered later
    case_activities = trace_rendering.build_case_activities(log)

    # Load the reasoning tasks that the discovery part produced. Default input is
    # the gradable-only task set; --full reads the full near-miss task set instead.
    tasks_path = config.input_tasks_full if config.full else config.input_tasks
    if not os.path.exists(tasks_path):
        raise SystemExit(
            f"{tasks_path} not found; run discover.py"
            + (" --full-tasks" if config.full else "") + " first")
    tasks = read_json(tasks_path)

    # Pick which tasks to run and where to write, based on the CLI flags
    decisions_path, evaluation_path = resolve_output_paths(config)
    if config.full:
        print(f"FULL-TASK-SET RUN: {len(tasks)} near-miss units -> {decisions_path}")
    if config.gradable_only:
        tasks = [task for task in tasks if task["evaluation"]["gradable"]]
        print(f"GRADABLE-ONLY RUN: {len(tasks)} Table 17 units -> {decisions_path}")
    if config.limit is not None:
        tasks = tasks[: config.limit]
        print(f"SUBSET RUN: first {len(tasks)} tasks -> {decisions_path}")
    print(f"Reasoning tasks: {len(tasks)}")

    domain_context.set_path(config.domain_context_path)

    print(f"\n=== Running reasoning ({config.model}, methods={config.grounding_methods}, "
          f"repeat={config.repeat}) ===")
    constraint_reasoner = ConstraintReasoner(case_activities, config.agent_config())
    decisions_by_run = asyncio.run(constraint_reasoner.run_async(tasks, repeats=config.repeat))

    # Write every decision once; K=1 is just the single run flattened
    all_decisions = [decision for run_decisions in decisions_by_run for decision in run_decisions]

    # Dump the exact prompt sent to the model, one entry per (unit, method).
    task_by_unit = {task["unit_id"]: task for task in tasks}
    prompts = []
    seen_unit_methods = set()
    for decision in all_decisions:
        user_prompt = decision.pop("user_prompt", None)
        unit_and_method = (decision["unit_id"], decision["method"])
        if unit_and_method in seen_unit_methods:
            continue
        seen_unit_methods.add(unit_and_method)
        task_prompt = task_by_unit[decision["unit_id"]]["prompt"]
        violating_ids = task_prompt["violating_trace_ids"]
        rendered_trace_count = len(violating_ids)
        if config.max_traces is not None:
            rendered_trace_count = min(rendered_trace_count, config.max_traces)
        prompts.append({
            "unit_id": decision["unit_id"],
            "method": decision["method"],
            "constraint_text": task_prompt["constraint_text"],
            "violating_trace_ids": violating_ids,
            "n_traces_rendered": rendered_trace_count,
            "user_prompt": user_prompt,
        })
    prompts_path = decisions_path.replace("reasoning_decisions", "reasoning_prompts")
    write_json(
        {
            "system_instructions": constraint_reasoner.instructions,
            "model": config.model,
            "temperature": constraint_reasoner.llm.sent_temperature,
            "max_traces": config.max_traces,
            "max_events": config.max_events,
            "prompts": prompts,
        },
        prompts_path,
    )
    print(f"Prompts ({len(prompts)} unique pairs) -> {prompts_path}")

    write_json(all_decisions, decisions_path)
    print(f"Decisions ({len(all_decisions)}, {config.repeat} run(s)) -> {decisions_path}")
    run_config = config.run_config(task_count=len(tasks))

    evaluation = reference_agreement.score_runs(decisions_by_run, tasks, config.resolved_stability_checkpoints)
    write_json({"run_config": run_config, **evaluation}, evaluation_path)
    reference_agreement.print_report(evaluation)
    print(f"Evaluation -> {evaluation_path}")

if __name__ == "__main__":
    main()
