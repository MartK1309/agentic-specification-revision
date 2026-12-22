"""The domain expert judges the shown cases using its process documentation."""

from __future__ import annotations
from dataclasses import dataclass
from functools import cached_property
from typing import Literal
from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry
from pydantic_ai.usage import UsageLimits
from src.scenario_based.prompts import expert_instructions, expert_prompt
from src.utils.llm_settings import LLMSettings

EXPERT_REQUEST_LIMIT = 3
EXPERT_RETRIES = 1

@dataclass(frozen=True)
class ExpertCase:
    scenario_id: str
    activities: tuple[str, ...]

@dataclass(frozen=True)
class ExpertReviewInput:
    brief_context: str
    cases: tuple[ExpertCase, ...]

    @classmethod
    def from_scenarios(cls, brief_context: str, scenarios: list[dict]) -> ExpertReviewInput:
        cases = tuple(ExpertCase(case["id"], tuple(case["activities"])) for case in scenarios)
        return cls(brief_context, cases)

    @cached_property
    def prompt(self) -> str:
        return expert_prompt(self)

class Judgment(BaseModel):
    scenario_id: str
    explanation: str = Field(min_length=1, max_length=400)
    judgment: Literal["acceptable", "unacceptable"]

class ExpertAnswer(BaseModel):
    judgments: list[Judgment]

    def feedback(self, number: int, scenarios: list[dict]) -> list[dict]:
        """Joins each judgment with its case's activities into a feedback record with an ID the analyst can cite."""
        activities = {case["id"]: case["activities"] for case in scenarios}
        return [{
            "feedback_id": f"r{number}_{item.scenario_id}", "round": number,
            "scenario_id": item.scenario_id, "activities": activities[item.scenario_id],
            "judgment": item.judgment, "explanation": item.explanation,
        } for item in self.judgments]

class DomainExpert:
    """Judges every shown case acceptable or unacceptable, with a reason tied to that case."""

    def __init__(self, llm: LLMSettings, process_knowledge: str):
        self.expected_ids: list[str] = []
        self.instructions = expert_instructions(process_knowledge)
        self.agent = Agent(llm.agent_model(), output_type=ExpertAnswer, instructions=self.instructions,
                           model_settings=llm.model_settings())
        self.agent.output_validator(self.check_answer)

    def check_answer(self, answer: ExpertAnswer) -> ExpertAnswer:
        """Accepts only an answer that judges each shown scenario exactly once."""
        given = [judgment.scenario_id for judgment in answer.judgments]
        if sorted(given) != sorted(self.expected_ids):
            raise ModelRetry(f"Judge exactly these scenario IDs once each: {self.expected_ids}")
        return answer

    async def judge(self, review: ExpertReviewInput):
        """Judges each shown case acceptable or unacceptable using the process knowledge."""
        self.expected_ids = [case.scenario_id for case in review.cases]
        return await self.agent.run(review.prompt, usage_limits=UsageLimits(request_limit=EXPERT_REQUEST_LIMIT),
                                    retries=EXPERT_RETRIES)
