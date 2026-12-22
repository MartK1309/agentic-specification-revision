"""Record dialogue steps and rounds, and replay saved steps when resuming a run."""

from __future__ import annotations
import json
import shutil
import time
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar
from pydantic import BaseModel
from pydantic_ai import AgentRunResult
from pydantic_ai.usage import RunUsage
from src.scenario_based.config import MAX_OUTPUT_TOKENS, ScenarioDialogueConfig
from src.scenario_based.dataset import DialogueProcess
from src.scenario_based.domain_expert import EXPERT_REQUEST_LIMIT
from src.scenario_based.process_analyst import (
    REVISION_REQUEST_LIMIT,
    SELECTION_REQUEST_LIMIT,
    ProcessAnalyst,
    Revision,
)
from src.scenario_based.scoring import (
    evaluate_revisions,
    evaluate_rule_tests,
    expert_errors,
)
from src.utils.allowed_cases import ProductAutomaton
from src.utils.declare_constraints import Constraint, written
from src.utils.file_hash import file_sha256
from src.utils.json_io import read_json, write_json

Answer = TypeVar("Answer", bound=BaseModel)

def validate_resume_settings(previous_run_folder: Path, inference_settings: dict) -> None:
    """Require isolated counterexamples and matching inference settings before reusing a run."""
    saved_settings = read_json(previous_run_folder / "settings.json")
    if saved_settings.get("rule_tests") is not True:
        raise ValueError("Cannot resume a run that did not use isolated counterexamples. Start a new run instead.")

    saved_inference_settings = saved_settings.get("inference")
    if isinstance(saved_inference_settings, dict):
        # Older runs recorded a provider label in addition to the actual request settings.
        saved_inference_settings.pop("inference_provider", None)
        if saved_inference_settings == inference_settings:
            return
    raise ValueError("Cannot resume without matching recorded inference settings. Start a new run instead.")

def start_run(config: ScenarioDialogueConfig, process: DialogueProcess) -> RunRecorder:
    """Validate any previous run, then save the settings and starting specification in a new folder."""
    inference_settings = config.run_settings()
    previous_run_folder = config.resume
    if previous_run_folder is not None:
        validate_resume_settings(previous_run_folder, inference_settings)

    run_folder = config.output / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_folder.mkdir(parents=True, exist_ok=False)
    print("OUTPUT", run_folder, flush=True)
    write_json({
        "process": process.folder, "rule_tests": True, "stricter_cases": True,
        "resumed_from": str(previous_run_folder) if previous_run_folder else None, "model": config.model,
        "reasoning_effort": config.reasoning_effort, "thinking": config.thinking, "inference": inference_settings,
        "maximum_rounds": config.maximum_rounds, "scenarios_per_round": config.scenarios_per_round,
        "generation_requests": config.generation_requests, "max_output_tokens": MAX_OUTPUT_TOKENS,
        "token_limit": config.token_limit,
        "rule_test_policy": "a rule is tested again when its earlier test case no longer breaks only that rule; "
                            "a rule whose test is too large for the generator is skipped for that round",
        "rule_test_cases": "scenario generator, the tested rule represented by its corrected MINERful violation "
                           "expression, keeping its next weaker form when the template has one and a case exists",
        "request_limits": {"expert": EXPERT_REQUEST_LIMIT, "revision": REVISION_REQUEST_LIMIT,
                           "selection": SELECTION_REQUEST_LIMIT},
        "stop_rule": "after the revision, the specification agrees with every judgment so far and the analyst says "
                     "behavior is sufficiently shown, and every rule has been tested with its current test case, "
                     "none skipped as too large",
        "starting_source": process.starting_source,
        "starting_specification_number": process.starting_specification_number,
        "starting_label": process.starting_label,
        "starting_description": process.starting_description,
        "source_files_sha256": {path: file_sha256(path) for path in process.source_files},
    }, run_folder / "settings.json")
    starting_rules = [written(constraint) for constraint in process.starting_specification]
    write_json(starting_rules, run_folder / "starting_model.json")
    return RunRecorder(run_folder, previous_run_folder, config.token_limit)

class TokenLimitExceeded(RuntimeError):
    """The run has spent more than its token limit before a new call."""

class RunRecorder:
    """Record one dialogue, reusing saved answers where possible and counting only new requests."""

    def __init__(self, output: Path, resume: Path | None, token_limit: int):
        """Start a separate usage record even when replaying steps from a previous run."""
        self.output = output
        self.resume = resume
        self.token_limit = token_limit
        self.usage: list[dict] = []
        self.completed_rounds = 0

    @property
    def usage_totals(self) -> dict[str, int]:
        """Sum token and request counts across all recorded steps in this run."""
        return {metric: sum(step_usage.get(metric, 0) for step_usage in self.usage)
                for metric in ("input_tokens", "output_tokens", "requests")}

    @property
    def tokens_spent(self) -> int:
        """Count both input and output tokens against the run's token limit."""
        totals = self.usage_totals
        return totals["input_tokens"] + totals["output_tokens"]

    def replay_saved_step(
        self, previous_step_folder: Path, step_folder: Path, step_name: str, answer_schema: type[Answer],
        prompt: str, selecting_analyst: ProcessAnalyst | None,
    ) -> Answer:
        """Check the prompt, reuse the saved answer and instructions, and restore scenario IDs for selection."""
        saved_prompt = (previous_step_folder / f"{step_name}_prompt.txt").read_text(encoding="utf-8")
        if saved_prompt != prompt:
            raise RuntimeError("Resume prompt differs from the saved input")
        saved_output = (previous_step_folder / f"{step_name}_output.json").read_bytes()
        answer = answer_schema.model_validate_json(saved_output)

        if selecting_analyst is not None:
            saved_scenarios = read_json(previous_step_folder / "scenarios.json")
            selecting_analyst.scenario_registry.restore(saved_scenarios)
            for filename in ("generation.json", "scenarios.json", "selection_messages.json"):
                shutil.copy2(previous_step_folder / filename, step_folder / filename)

        instructions_file = f"{step_name}_instructions.txt"
        shutil.copy2(previous_step_folder / instructions_file, step_folder / instructions_file)
        write_json({"from": str(previous_step_folder), "new_requests": 0}, step_folder / f"{step_name}_reused.json")
        return answer

    async def run_agent_step(
        self, step_folder: Path, step_name: str, instructions: str,
        call_agent: Callable[[], Awaitable[AgentRunResult[Answer]]], selecting_analyst: ProcessAnalyst | None,
    ) -> AgentRunResult[Answer]:
        """Check the token budget before calling the agent, then save its instructions and any selection records."""
        if self.tokens_spent > self.token_limit:
            raise TokenLimitExceeded(f"token limit {self.token_limit:,} reached before {step_folder.name}/{step_name}")

        result = await call_agent()
        if selecting_analyst is not None:
            (step_folder / "selection_messages.json").write_bytes(result.all_messages_json())
            write_json(selecting_analyst.generation_log, step_folder / "generation.json")
            write_json(selecting_analyst.scenario_registry.scenarios, step_folder / "scenarios.json")
        (step_folder / f"{step_name}_instructions.txt").write_text(instructions, encoding="utf-8")
        return result

    async def run_or_replay_step(
        self, step_folder: Path, step_name: str, answer_schema: type[Answer], instructions: str, prompt: str,
        call_agent: Callable[[], Awaitable[AgentRunResult[Answer]]], *, selecting_analyst: ProcessAnalyst | None = None,
    ) -> Answer:
        """Replay a saved answer or request a new one, then record the prompt, answer and usage for this step."""
        previous_step_folder = self.resume / step_folder.name if self.resume else None
        if previous_step_folder is not None and (previous_step_folder / f"{step_name}_output.json").exists():
            answer = self.replay_saved_step(
                previous_step_folder, step_folder, step_name, answer_schema, prompt, selecting_analyst)
            step_usage = RunUsage()
        else:
            result = await self.run_agent_step(step_folder, step_name, instructions, call_agent, selecting_analyst)
            answer, step_usage = result.output, result.usage

        (step_folder / f"{step_name}_prompt.txt").write_text(prompt, encoding="utf-8")
        write_json(answer.model_dump(), step_folder / f"{step_name}_output.json")
        self.usage.append({"step": f"{step_folder.name}/{step_name}", **asdict(step_usage)})
        write_json(self.usage, self.output / "usage.json")
        return answer

    def save_shown_scenarios(self, round_folder: Path, specification: list[Constraint],
                             pre_revision_automaton: ProductAutomaton, cases: list[dict],
                             counterexample_ids: set[str]) -> None:
        """Record which cases were counterexamples and which the specification allowed before revision."""
        write_json({
            "model": [written(constraint) for constraint in specification],
            "scenarios": [{**case, "allowed_by_current_model": pre_revision_automaton.accepts(case["activities"]),
                           "rule_test": case["id"] in counterexample_ids} for case in cases],
        }, round_folder / "shown_scenarios.json")

    def save_round(
        self, round_folder: Path, revision: Revision, accepted_changes: list[dict], rejected_changes: list[dict],
        specification: list[Constraint], contradictions_after_revision: list[dict],
        pending_counterexamples: dict[Constraint, list[str]], constraints_exceeding_generation_limit: list[Constraint],
    ) -> None:
        """Save the changes, revised specification and stopping checks before counting the round as complete."""
        write_json({
            "applied_changes": accepted_changes, "rejected_changes": rejected_changes,
            "model_after": [written(constraint) for constraint in specification],
            "behavior_sufficiently_shown": revision.behavior_sufficiently_shown,
            "sufficiency_reason": revision.sufficiency_reason,
            "contradicted_judgments": contradictions_after_revision,
            "untested_rules_after": [written(constraint) for constraint in pending_counterexamples],
            "too_large_rules_after": [written(constraint) for constraint in constraints_exceeding_generation_limit],
        }, round_folder / "round.json")
        self.completed_rounds += 1
        print(f"round {self.completed_rounds}: applied {len(accepted_changes)}, rejected {len(rejected_changes)}, "
              f"contradictions {len(contradictions_after_revision)}, untested {len(pending_counterexamples)}, "
              f"too large {len(constraints_exceeding_generation_limit)}, sufficient {revision.behavior_sufficiently_shown}",
              flush=True)

    def save_error(self, error: Exception) -> str:
        """Save the traceback and distinguish the run's token limit from other failures."""
        write_json({"type": type(error).__name__, "message": str(error),
                    "traceback": "".join(traceback.format_exception(error))}, self.output / "error.json")
        return "token_limit" if isinstance(error, TokenLimitExceeded) else "error"

    def save_results(self, process: DialogueProcess, specification_versions: list[list[Constraint]],
                     judgment_history: list[dict], edit_log: list[dict], rule_tests: list[dict]) -> None:
        """Save the dialogue history and score the starting specification and each revision offline."""
        scores = evaluate_revisions(specification_versions, process)
        write_json(judgment_history, self.output / "feedback.json")
        write_json(edit_log, self.output / "changes.json")
        write_json(evaluate_rule_tests(rule_tests, judgment_history, process), self.output / "rule_tests.json")
        write_json({
            "note": "Offline only. Not shown to either agent.",
            "revisions": [{"after_round": round_number, **score} for round_number, score in enumerate(scores)],
            "expert_errors": expert_errors(judgment_history, process),
        }, self.output / "evaluation.json")

    def save_summary(self, judgment_history: list[dict], stop_reason: str, start_time: float) -> None:
        """Record why the run stopped, how far it progressed and how many tokens it used."""
        write_json({
            "stop_reason": stop_reason, "completed_rounds": self.completed_rounds,
            "distinct_scenarios_shown": len({feedback["scenario_id"] for feedback in judgment_history}),
            "runtime_seconds": round(time.monotonic() - start_time, 1),
            "usage_totals": self.usage_totals, "tokens_spent": self.tokens_spent, "token_limit": self.token_limit,
        }, self.output / "summary.json")
        print(json.dumps({"output": str(self.output), "stop_reason": stop_reason, "rounds": self.completed_rounds},
                         indent=2, ensure_ascii=False), flush=True)
