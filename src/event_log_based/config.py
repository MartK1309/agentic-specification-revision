"""Central configuration for the discovery and reasoning entry points"""
from __future__ import annotations
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from src.event_log_based.reasoning.prompt_builder import (
    PromptSwitches,
    system_instructions_hash,
)
from src.utils.file_hash import file_sha256
from src.utils.llm_settings import LLMSettings

_REPO_ROOT = Path(__file__).resolve().parents[2]

def git_commit() -> str:
    """Short HEAD commit, suffixed '-dirty' when the tree has uncommitted changes."""
    try:
        return subprocess.check_output(
            ["git", "-C", _REPO_ROOT, "describe", "--always", "--dirty"],
            text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


class DiscoveryConfig(BaseSettings):
    """Parameters for a discovery and near-miss extraction run (discover.py)."""

    model_config = SettingsConfigDict(
        env_prefix="EVENT_LOG_",
        env_file=".env",
        cli_parse_args=True,
        cli_kebab_case=True,
        cli_implicit_flags=True,
        extra="ignore",
    )

    log_path: str = Field(
        default=os.path.join("data", "sepsis", "sepsis.xes"),
        description="Path to the XES event log.")
    coverage_threshold: float = Field(
        default=0.125, ge=0.0, le=1.0,
        description="Minimum fraction of traces that must activate a constraint.")
    confidence_lower: float = Field(
        default=0.95, ge=0.0, le=1.0,
        description="Near-miss confidence band lower bound, inclusive.")
    confidence_upper: float = Field(
        default=1.0, ge=0.0, le=1.0,
        description="Near-miss confidence band upper bound, exclusive.")
    confidence_type: Literal["trace", "event"] = Field(
        default="event",
        description="Confidence field used to gate near-miss membership for "
                    "every decision unit; 'event' falls back to trace confidence "
                    "when ev_confidence is unavailable.")
    hierarchy_policy: Literal["hierarchy-first", "measure-first"] = Field(
        default="hierarchy-first",
        description="MINERful -pruneHier tie-break policy.")
    ground_truth: Literal["table17"] = Field(
        default="table17",
        description="Reference source used to label decision units.")
    prune_mode: Literal["hierarchy", "hierarchyconflict",
                        "hierarchyconflictredundancy",
                        "hierarchyconflictredundancydouble"] = Field(
        default="hierarchy",
        description="MINERful -prune post-processing type. 'hierarchy' applies the "
                    "threshold filter and subsumption pruning. The redundancy variants add "
                    "the automaton check that removes any constraint the rest of the "
                    "specification already entails, which is what eliminates logically "
                    "equivalent template pairs such as Not Response and Not Precedence on "
                    "the same activity pair.")
    violating_cap: int = Field(
        default=50, ge=1,
        description="Maximum violating trace IDs attached per decision unit.")
    exclude_chain_templates: bool = Field(
        default=False,
        description="Drop Chain and Not Chain forms from the candidate set. They say one "
                    "activity never sits immediately next to another, which holds for almost "
                    "every pair in a large alphabet, so they flood the near-miss band.")
    output_dir: str = Field(
        default="outputs",
        description="Directory for all four output files.")
    full_tasks: bool = Field(
        default=False,
        description="Also write the full near-miss task set (every decision unit) "
                    "to reasoning_tasks_full.json. By default only the gradable "
                    "Table 17 overlap units are written, to reasoning_tasks.json.")

    @model_validator(mode="after")
    def _check_band(self) -> "DiscoveryConfig":
        if self.confidence_lower >= self.confidence_upper:
            raise ValueError("confidence_lower must be < confidence_upper")
        return self

    @property
    def decision_units_path(self) -> str:
        return os.path.join(self.output_dir, "decision_units.json")

    @property
    def reference_labels_path(self) -> str:
        return os.path.join(self.output_dir, "gold_labels.json")

    @property
    def reasoning_task_set_path(self) -> str:
        return os.path.join(self.output_dir, "reasoning_tasks.json")

    @property
    def reasoning_task_set_full_path(self) -> str:
        return os.path.join(self.output_dir, "reasoning_tasks_full.json")

    @property
    def mined_model_path(self) -> str:
        return os.path.join(self.output_dir, "mined_model.json")

    @property
    def run_config_path(self) -> str:
        return os.path.join(self.output_dir, "run_config.json")

    def run_config(self, counts: dict | None = None) -> dict:
        """Settings that decide which constraints become decision units, so every output can be traced back to the run that made it."""
        return {
            "stage": "discovery",
            "log_path": self.log_path,
            "coverage_threshold": self.coverage_threshold,
            "confidence_lower": self.confidence_lower,
            "confidence_upper": self.confidence_upper,
            "confidence_type": self.confidence_type,
            "hierarchy_policy": self.hierarchy_policy,
            "ground_truth": self.ground_truth,
            "prune_mode": self.prune_mode,
            "violating_cap": self.violating_cap,
            "exclude_chain_templates": self.exclude_chain_templates,
            "counts": counts or {},
            "git_commit": git_commit(),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

@dataclass(frozen=True)
class ReasoningAgentConfig:
    """One-shot reasoner settings: the model connection plus what goes into each prompt."""
    llm: LLMSettings
    methods: list[str]
    max_traces: int | None = None
    max_events: int | None = None
    switches: PromptSwitches = PromptSwitches()

class ReasoningConfig(LLMSettings):
    """Parameters for an LLM reasoning-stage run (reason.py)."""

    model_config = SettingsConfigDict(
        env_prefix="EVENT_LOG_",
        env_file=".env",
        cli_parse_args=True,
        cli_kebab_case=True,
        cli_implicit_flags=True,
        extra="ignore",
    )

    grounding_methods: list[str] = Field(
        default=["none", "prompt_injection"],
        description="Grounding methods to run per task.")
    temperature: float = Field(
        default=0.0, ge=0.0, le=2.0,
        description="Sampling temperature. Sent only with thinking off, since DeepSeek ignores it "
                    "while thinking; setting it with thinking on is refused.")
    thinking: bool = Field(
        default=True,
        description="Off allows a temperature to be sent. Set reasoning effort separately to control model thinking.")
    max_concurrency: int = Field(default=6, ge=1, description="Model calls at once.")
    max_traces: int = Field(
        default=20, ge=0,
        description="Maximum violating traces rendered into a prompt.")
    max_events: int = Field(
        default=60, ge=0,
        description="Maximum events rendered per trace.")
    show_traces: bool = Field(
        default=True,
        description="Put the cases the constraint breaks on into the prompt. Off leaves the "
                    "model the constraint, the options and (under prompt_injection) the "
                    "document, which measures how much of a decision the observed behavior carries.")
    show_measures: bool = Field(
        default=False,
        description="Put the confidence figures for the rule and every option into the "
                    "prompt. Off reproduces the original design, which withheld them to "
                    "isolate the grounding effect. A rule reading only those figures "
                    "reproduces 87 percent of the Sepsis reference labels, so with them off "
                    "the model is denied most of what solves the task.")
    domain_context_path: str = Field(
        default=os.path.join("docs", "grounding", "care_protocol_table17_v1.md"),
        description="Document injected by the prompt_injection method.")

    limit: int | None = Field(
        default=None,
        description="Run only the first N tasks (smoke testing). Writes to the "
                    "subset output paths so full-run outputs are not overwritten.")
    full: bool = Field(
        default=False,
        description="Read the full near-miss task set (reasoning_tasks_full.json) "
                    "instead of the default gradable-only reasoning_tasks.json. "
                    "Requires a prior 'discover.py --full-tasks' run.")
    gradable_only: bool = Field(
        default=False,
        description="Run only the units with a Table 17 reference label "
                    "(gradable=True), the only units scored against the reference.")
    repeat: int = Field(
        default=1, ge=1,
        description="Repeat the whole run K times to measure run-to-run "
                    "stability and score a majority-vote consensus.")
    stability_checkpoints: list[int] = Field(
        default_factory=list,
        description="Run-count checkpoints (each between 1 and --repeat) to "
                    "compute stability and consensus for, using a prefix of "
                    "the same run batch. Defaults to a single checkpoint at "
                    "--repeat. Example: --repeat 10 "
                    "--stability-checkpoints 5,10 reports both a 5-run and a "
                    "10-run stability estimate from one 10-run batch.")

    log_path: str = Field(
        default=os.path.join("data", "sepsis", "sepsis.xes"),
        description="Path to the XES event log.")
    input_tasks: str = Field(
        default=os.path.join("outputs", "reasoning_tasks.json"),
        description="Gradable-only reasoning task set produced by discover.py.")
    input_tasks_full: str = Field(
        default=os.path.join("outputs", "reasoning_tasks_full.json"),
        description="Full reasoning task set produced by discover.py --full-tasks.")
    output_decisions: str = Field(
        default=os.path.join("outputs", "reasoning_decisions.json"),
        description="Base path for reasoning decisions output.")
    output_evaluation: str = Field(
        default=os.path.join("outputs", "reasoning_eval.json"),
        description="Base path for reasoning evaluation output.")

    @model_validator(mode="after")
    def _check_stability_checkpoints(self) -> ReasoningConfig:
        if self.thinking and self.temperature != 0.0:
            raise ValueError("temperature is only sent with thinking off; add --no-thinking")
        for checkpoint in self.stability_checkpoints:
            if not 1 <= checkpoint <= self.repeat:
                raise ValueError(
                    f"stability_checkpoints entries must be between 1 and "
                    f"repeat ({self.repeat}); got {checkpoint}")
        self.stability_checkpoints = sorted(set(self.stability_checkpoints))
        return self

    @property
    def resolved_stability_checkpoints(self) -> list[int]:
        return self.stability_checkpoints or [self.repeat]

    def run_config(self, task_count: int | None = None) -> dict:
        """Settings that decide what the model saw and how it sampled, so an eval file can be traced back to the run that made it."""
        return {
            "stage": "reasoning",
            **self.run_settings(),
            "grounding_methods": list(self.grounding_methods),
            "repeat": self.repeat,
            "stability_checkpoints": self.resolved_stability_checkpoints,
            "task_set": "full" if self.full else "gradable_only_file",
            "gradable_only": self.gradable_only,
            "limit": self.limit,
            "task_count": task_count,
            "max_traces": self.max_traces,
            "max_events": self.max_events,
            "domain_context_path": self.domain_context_path,
            "system_instructions_sha256": system_instructions_hash(self.prompt_switches),
            "show_traces": self.show_traces,
            "show_measures": self.show_measures,
            "git_commit": git_commit(),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    @property
    def prompt_switches(self) -> PromptSwitches:
        return PromptSwitches(show_traces=self.show_traces, show_measures=self.show_measures)

    def agent_config(self) -> ReasoningAgentConfig:
        return ReasoningAgentConfig(llm=self, methods=self.grounding_methods, max_traces=self.max_traces,
                                    max_events=self.max_events, switches=self.prompt_switches)


class EvaluationConfig(BaseSettings):
    """Parameters for scoring a reasoning decisions file (evaluate.py)."""

    model_config = SettingsConfigDict(
        env_prefix="EVENT_LOG_",
        env_file=".env",
        cli_parse_args=True,
        cli_kebab_case=True,
        cli_implicit_flags=True,
        extra="ignore",
    )

    decisions: str = Field(
        default=os.path.join("outputs", "reasoning_decisions.json"),
        description="Reasoning decisions file written by reason.py.")
    tasks: str = Field(
        default=os.path.join("outputs", "reasoning_tasks.json"),
        description="Task set the decisions were made on; its reference labels are the scoring target.")
    output: str | None = Field(
        default=None,
        description="Evaluation output path. Defaults to the decisions path with "
                    "'reasoning_decisions' replaced by 'reasoning_eval'.")
    stability_checkpoints: list[int] = Field(
        default_factory=list,
        description="Run-count checkpoints for a repeated run. Defaults to all runs in the file.")

    @model_validator(mode="after")
    def _check_output(self) -> EvaluationConfig:
        if self.output is None and "reasoning_decisions" not in os.path.basename(self.decisions):
            raise ValueError("pass --output, the decisions file name has no "
                             "'reasoning_decisions' to derive it from")
        return self

    @property
    def output_path(self) -> str:
        if self.output is not None:
            return self.output
        name = os.path.basename(self.decisions).replace("reasoning_decisions", "reasoning_eval", 1)
        return os.path.join(os.path.dirname(self.decisions), name)

    def run_config(self, run_count: int, task_count: int) -> dict:
        """Inputs the scores came from, so an evaluation file can be traced back to them."""
        return {
            "stage": "evaluation",
            "decisions": self.decisions,
            "decisions_sha256": file_sha256(self.decisions),
            "tasks": self.tasks,
            "tasks_sha256": file_sha256(self.tasks),
            "run_count": run_count,
            "task_count": task_count,
            "git_commit": git_commit(),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
