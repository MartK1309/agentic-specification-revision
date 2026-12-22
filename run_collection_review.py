"""Run the near-miss review on one process of the evaluation collection.

Run from the repository root, for example
  python run_collection_review.py --process fracture --repeat 5 --label pilot
Each repeat is saved on its own, so a stopped run resumes from the repeats already on disk.
"""

from __future__ import annotations
import argparse
import asyncio
from pathlib import Path
from dotenv import load_dotenv
from pydantic_ai.models.test import TestModel
from pydantic_settings import SettingsConfigDict
from src.event_log_based.config import ReasoningConfig
from src.event_log_based.discovery.log_loader import load_log
from src.event_log_based.evaluation import collection_text_agreement
from src.event_log_based.reasoning import (
    collection_inputs,
    collection_tasks,
    domain_context,
    trace_rendering,
)
from src.event_log_based.reasoning.constraint_reasoner import ConstraintReasoner
from src.event_log_based.reasoning.reasoning_decision import RecommendationDecision
from src.utils.evaluation_collection import COLLECTION as COLLECTION_FOLDER
from src.utils.evaluation_collection import PROCESSES
from src.utils.json_io import read_json, write_json
from src.utils.llm_settings import check_model_access

ROOT = Path(__file__).resolve().parent
COLLECTION = ROOT / COLLECTION_FOLDER
OUTPUT_ROOT = ROOT / "outputs" / "collection_review_text"
TEXT_POLICY_VERSION = 1
EVALUATION_FILE_NAME = "text_evaluation.json"
OUTPUT_SCHEMA = RecommendationDecision.model_json_schema()

class CollectionReviewConfig(ReasoningConfig):
    """The reasoning settings, read from the environment but not from this script's arguments."""
    model_config = SettingsConfigDict(cli_parse_args=False, env_file=ROOT / ".env")


def prepare_tasks(units: list[dict], rows: list[dict], process: str,
                  arguments: argparse.Namespace) -> list[dict]:
    collection_text_agreement.validate_rows(units, rows)
    tasks = collection_tasks.build_collection_tasks(units, rows, process)
    return collection_text_agreement.select_tasks(tasks, arguments.include_unresolved)


def load_tasks(process: str, arguments: argparse.Namespace) -> list[dict]:
    folder = COLLECTION / process
    units = read_json(folder / "near_misses.json")
    rows = read_json(folder / "labels.json")
    return prepare_tasks(units, rows, process, arguments)


def policy_settings(arguments: argparse.Namespace) -> dict:
    """Record the extra settings that affect scoring and task selection."""
    return {"evaluation_policy": "text", "policy_version": TEXT_POLICY_VERSION,
            "include_unresolved": arguments.include_unresolved}


def output_folder(arguments: argparse.Namespace) -> Path:
    root = Path(arguments.output_root) if arguments.output_root else OUTPUT_ROOT
    return root / arguments.label / arguments.process


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--process", required=True, choices=PROCESSES)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--methods", nargs="+", default=["none", "prompt_injection"])
    parser.add_argument("--limit", type=int, default=None, help="Only the first N units.")
    parser.add_argument("--label", default="run", help="Folder name under outputs/collection_review_text.")
    parser.add_argument("--repeat-timeout", type=float, default=1200.0,
                        help="Seconds one repeat may take before the run stops.")
    parser.add_argument("--stub", action="store_true", help="Answer keep from a stub model, no paid call.")
    parser.add_argument("--include-unresolved", action="store_true",
                        help="Also run unresolved rows, scored for the flag alone.")
    parser.add_argument("--output-root", default=None,
                        help="Folder that replaces the default output root, for example a scratch folder.")
    return parser.parse_args()


def check_saved_instructions(folder: Path, instructions: str) -> None:
    """Refuse to resume a folder whose saved repeats were asked under other instructions or answer schema."""
    path = folder / "prompts.json"
    if not path.exists():
        return
    saved = read_json(path)
    if saved["system_instructions"] != instructions or saved.get("output_schema") != OUTPUT_SCHEMA:
        raise SystemExit(f"{folder} holds repeats run under other system instructions or answer schema; "
                         f"use a new --label")


async def run_repeat(reasoner: ConstraintReasoner, tasks: list[dict], stub: bool) -> list[dict]:
    if stub:
        forced = TestModel(custom_output_args={"action": "keep", "rationale": "stub", "uncertain": False})
        with reasoner.agent.override(model=forced):
            runs = await reasoner.run_async(tasks, repeats=1)
    else:
        runs = await reasoner.run_async(tasks, repeats=1)
    return runs[0]


async def run_all_repeats(reasoner: ConstraintReasoner, tasks: list[dict],
                          arguments: argparse.Namespace, folder: Path) -> list[list[dict]]:
    """Every repeat shares one event loop, since the agent's HTTP client cannot outlive its loop."""
    repeats = []
    for index in range(arguments.repeat):
        path = folder / f"repeat_{index}.json"
        if path.exists():
            decisions = read_json(path)
            print(f"repeat {index}: loaded {len(decisions)} saved decisions")
        else:
            try:
                decisions = await asyncio.wait_for(
                    run_repeat(reasoner, tasks, arguments.stub), arguments.repeat_timeout)
            except TimeoutError:
                raise SystemExit(f"repeat {index} did not finish within {arguments.repeat_timeout:.0f} s; "
                                 f"saved repeats stay in {folder}, rerun to continue")
            for decision in decisions:
                decision["run"] = index
            if index == 0:
                prompts = {f"{decision['unit_id']} | {decision['method']}": decision["user_prompt"]
                           for decision in decisions}
                write_json({"system_instructions": reasoner.instructions, "output_schema": OUTPUT_SCHEMA,
                            "prompts": prompts},
                           folder / "prompts.json")
            for decision in decisions:
                decision.pop("user_prompt", None)
            write_json(decisions, path)
            print(f"repeat {index}: {len(decisions)} decisions")
        repeats.append(decisions)
    return repeats


def main() -> None:
    arguments = parse_arguments()
    tasks = load_tasks(arguments.process, arguments)
    folder = output_folder(arguments)
    folder.mkdir(parents=True, exist_ok=True)
    if arguments.limit is not None:
        tasks = tasks[:arguments.limit]
    config = CollectionReviewConfig(
        grounding_methods=arguments.methods, repeat=arguments.repeat,
        log_path=str(COLLECTION / arguments.process / "event_log.xes"),
        domain_context_path=str(COLLECTION / arguments.process / "documentation.txt"),
        full=True, limit=arguments.limit)
    load_dotenv(ROOT / ".env")
    if not arguments.stub:
        check_model_access(config)
    domain_context.set_path(config.domain_context_path)
    case_activities = trace_rendering.build_case_activities(load_log(config.log_path))
    reasoner = ConstraintReasoner(case_activities, config.agent_config())
    check_saved_instructions(folder, reasoner.instructions)
    inputs = collection_inputs.run_inputs(
        COLLECTION, arguments.process,
        {"config": config.run_config(task_count=len(tasks)), "stub": arguments.stub,
         **policy_settings(arguments)})
    collection_inputs.check_saved_inputs(folder, inputs)

    repeats = asyncio.run(run_all_repeats(reasoner, tasks, arguments, folder))

    records = collection_text_agreement.unit_records(repeats, tasks)
    result = {"run_config": config.run_config(task_count=len(tasks)), "inputs": inputs,
              "repeats_completed": len(repeats),
              "answer_counts": collection_text_agreement.answer_counts(repeats),
              "evaluation_policy": policy_settings(arguments),
              "summary": collection_text_agreement.summarize(records), "units": records}
    path = folder / EVALUATION_FILE_NAME
    write_json(result, path)
    print(f"evaluation -> {path} ({len(repeats)} repeats)")


if __name__ == "__main__":
    main()
