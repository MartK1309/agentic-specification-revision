"""Run the constraint reasoner over every (task, method) pair with bounded concurrency."""

from __future__ import annotations
import asyncio
import logging
from pydantic_ai import Agent
from pydantic_ai.messages import ThinkingPart
from src.event_log_based.config import ReasoningAgentConfig
from src.event_log_based.reasoning import prompt_builder
from src.event_log_based.reasoning.reasoning_decision import (
    ActionType,
    RecommendationDecision,
)

logger = logging.getLogger(__name__)

def _validate(decision: RecommendationDecision, task: dict) -> str | None:
    """Return an error if the decision does not use an offered action and option."""
    actions = task["prompt"]["available_actions"]
    if decision.action not in actions:
        return f"action {decision.action!r} not in available_actions {actions}"
    if decision.action == ActionType.RELAX:
        options = task["prompt"]["relax_options"]
        if not 0 <= (decision.chosen_relax_index or 0) < len(options):
            return "chosen_relax_index out of range"
    if decision.action == ActionType.STRICTER:
        options = task["prompt"].get("stricter_options", [])
        if not 0 <= (decision.chosen_stricter_index or 0) < len(options):
            return "chosen_stricter_index out of range"
    return None


def _reasoning_content_length(result) -> int:
    """Total character length of the 'thinking' part of the response."""
    return sum(
        len(part.content)
        for message in result.all_messages()
        for part in message.parts
        if isinstance(part, ThinkingPart)
    )


def _record(task: dict, method: str, decision: RecommendationDecision, model: str, usage, user_prompt: str,
            temperature: float | None, reasoning_content_length: int) -> dict:
    chosen_relax = None
    chosen_stricter = None
    if decision.action == ActionType.RELAX:
        chosen_relax = task["prompt"]["relax_options"][decision.chosen_relax_index]
    elif decision.action == ActionType.STRICTER:
        chosen_stricter = task["prompt"]["stricter_options"][decision.chosen_stricter_index]
    return {
        "unit_id": task["unit_id"],
        "method": method,
        "action": decision.action,
        "uncertain": decision.uncertain,
        "chosen_relax_index": decision.chosen_relax_index,
        "chosen_relax": chosen_relax,
        "chosen_stricter_index": decision.chosen_stricter_index,
        "chosen_stricter": chosen_stricter,
        "rationale": decision.rationale,
        "model": model,
        "temperature": temperature,
        "user_prompt": user_prompt,
        "usage": {
            "input_tokens": getattr(usage, "input_tokens", 0) or 0,
            "output_tokens": getattr(usage, "output_tokens", 0) or 0,
            # Reasoning_content_length is in characters, not tokens.
            "reasoning_tokens": (getattr(usage, "details", None) or {}).get("reasoning_tokens", 0)
                                or reasoning_content_length,
        },
    }


def _null_record(task: dict, method: str, model: str, error: str, user_prompt: str,
                 temperature: float | None) -> dict:
    """Build a null result for a (task, method) that failed."""
    return {
        "unit_id": task["unit_id"],
        "method": method,
        "action": None,
        "uncertain": None,
        "chosen_relax_index": None,
        "chosen_relax": None,
        "chosen_stricter_index": None,
        "chosen_stricter": None,
        "rationale": None,
        "model": model,
        "temperature": temperature,
        "user_prompt": user_prompt,
        "usage": {"input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0},
        "error": error,
    }


class ConstraintReasoner:
    """Show one near-miss constraint and record one recommendation."""

    def __init__(self, case_activities: dict, config: ReasoningAgentConfig):
        self.llm = config.llm
        self.instructions = prompt_builder.build_system_instructions(config.switches)
        self.agent = Agent(self.llm.agent_model(), output_type=RecommendationDecision,
                           instructions=self.instructions, model_settings=self.llm.model_settings())
        self._limit: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None
        self.case_activities = case_activities
        self.config = config

    def _call_limit(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._limit is None or self._limit[0] is not loop:
            self._limit = (loop, asyncio.Semaphore(self.llm.max_concurrency))
        return self._limit[1]

    async def run_async(self, tasks: list[dict], repeats: int = 1) -> list[list[dict]]:
        """Run every (task, method, run) job and return one list of records per run.
        Every repeat is queued against the same semaphore, so a small task set still
        fills the concurrency budget instead of running one narrow wave per repeat.
        Async only: the caller drives its own event loop (see reason.py), since the
        agent's cached HTTP client cannot be reused across a closed one."""
        jobs = [self._run_one(task, method) for _ in range(repeats) for task in tasks
                for method in self.config.methods]
        per_run = len(tasks) * len(self.config.methods)
        runs: list[list[dict]] = [[] for _ in range(repeats)]
        for index, records in enumerate(await asyncio.gather(*jobs)):
            for record in records:
                record["run"] = index // per_run
            runs[index // per_run].extend(records)
        return runs

    async def _run_one(self, task: dict, method: str) -> list[dict]:
        """Run one (task, method); on failure or invalid decision, log and record a null."""
        config = self.config
        model, temp = config.llm.model, config.llm.sent_temperature
        user_prompt = prompt_builder.build_user_prompt(
            task, self.case_activities, method,
            max_traces=config.max_traces, max_events=config.max_events,
            switches=config.switches)
        try:
            async with self._call_limit():
                result = await self.agent.run(user_prompt)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            logger.warning("%s/%s failed: %s", task["unit_id"], method, error)
            return [_null_record(task, method, model, error, user_prompt, temp)]

        decision = result.output
        error = _validate(decision, task)
        if error:
            logger.warning("%s/%s: %s", task["unit_id"], method, error)
            return [_null_record(task, method, model, error, user_prompt, temp)]
        return [_record(task, method, decision, model, result.usage, user_prompt,
                        temp, _reasoning_content_length(result))]
