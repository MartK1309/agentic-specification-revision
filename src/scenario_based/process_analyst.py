"""The process analyst selects scenarios and proposes revisions from expert feedback."""

from __future__ import annotations
import asyncio
from typing import Annotated, Literal
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    create_model,
    model_validator,
)
from pydantic_ai import Agent, ModelRetry
from pydantic_ai.usage import UsageLimits
from src.scenario_based.prompts import (
    PLANNER_DESCRIPTION,
    analyst_instructions,
    number_word,
    revision_instructions,
)
from src.scenario_based.scenario_registry import ScenarioRegistry
from src.utils.declare_constraints import TEMPLATES, Constraint, generator_model
from src.utils.llm_settings import LLMSettings
from src.utils.scenario_generator import (
    Preference,
    ScenarioMethod,
    generate_traces,
)

REVISION_REQUEST_LIMIT = 3
SELECTION_REQUEST_LIMIT = 10
REVISION_RETRIES = 1
SELECTION_RETRIES = 2
GENERATOR_TIMEOUT_SECONDS = 1200

def known_template(template: str) -> str:
    if template not in TEMPLATES:
        raise ValueError(f"Use one of these templates: {', '.join(TEMPLATES)}")
    return template

ConstraintTemplate = Annotated[str, AfterValidator(known_template)]
ConstraintActivities = Annotated[list[str], Field(min_length=1, max_length=2)]

class ProposedChange(BaseModel):
    feedback_ids: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=400)

class ConstraintChange(ProposedChange):
    """Adds a constraint to the current specification or removes one from it."""
    action: Literal["add", "remove"]
    template: ConstraintTemplate
    activities: ConstraintActivities

    @property
    def constraint(self) -> Constraint:
        return (self.template, *self.activities)

class ConstraintReplacement(ProposedChange):
    """Changes one constraint of the current specification into a stricter or weaker form on the same activities."""
    action: Literal["change"]
    current_template: ConstraintTemplate
    current_activities: ConstraintActivities
    new_template: ConstraintTemplate
    new_activities: ConstraintActivities

    @property
    def current_constraint(self) -> Constraint:
        return (self.current_template, *self.current_activities)

    @property
    def new_constraint(self) -> Constraint:
        return (self.new_template, *self.new_activities)

class Revision(BaseModel):
    changes: list[Annotated[ConstraintChange | ConstraintReplacement, Field(discriminator="action")]]
    sufficiency_reason: str = Field(min_length=1)
    behavior_sufficiently_shown: bool

class ScenarioSelection(BaseModel):
    explanation: str
    scenario_ids: list[str] = Field(min_length=1)

def scenario_selection_type(scenarios_per_round: int) -> type[ScenarioSelection]:
    """The selection answer with at most scenarios_per_round IDs."""
    # Build the answer class once the round size is known. For a round size of five,
    # the class allows one to five IDs in the final list, regardless of how many cases were generated.
    return create_model("ScenarioSelection", __base__=ScenarioSelection,
                        scenario_ids=(list[str], Field(min_length=1, max_length=scenarios_per_round)))

class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: str = Field(min_length=1, description="Briefly state which behavior this request explores.")
    include_activities: list[str] = Field(default_factory=list, description="Activities that must occur in these examples.")
    ordered_activities: list[str] = Field(
        default_factory=list,
        description="Activities occurring in this order, with other events allowed between. Repeat a name to explore repetition.",
    )
    minimum_events: int | None = Field(default=None, ge=1, le=25,
                                       description="The least number of events each returned case must have.")
    planner: Literal["topk", "topq", "diverse"] = Field(default="topk", description=PLANNER_DESCRIPTION)
    plan_count: int = Field(default=5, ge=1, le=10, description="How many cases to return.")
    bound: float | None = Field(
        default=None, gt=1, allow_inf_nan=False,
        description="For topq only: the highest allowed cost as a factor of the cost of the cheapest matching case.",
    )

    @model_validator(mode="after")
    def bound_only_for_topq(self) -> GenerationRequest:
        if (self.planner == "topq") != (self.bound is not None):
            raise ValueError("set a bound for topq, and only for topq")
        return self

    def generator_arguments(self, activities: list[str]) -> tuple[ScenarioMethod, tuple[Preference, ...]]:
        unknown = set(self.include_activities + self.ordered_activities) - set(activities)
        if unknown:
            raise ValueError(f"Unknown activities {sorted(unknown)}")
        preferences = [Preference("pattern", (activity,)) for activity in dict.fromkeys(self.include_activities)]
        if self.ordered_activities:
            preferences.append(Preference("patterngap", tuple(self.ordered_activities)))
        if self.minimum_events is not None:
            preferences.append(Preference("minlen", (str(self.minimum_events),)))
        return ScenarioMethod(self.planner, self.plan_count, self.bound), tuple(preferences)

class ProcessAnalyst:
    """Selects scenarios and proposes revisions based on the domain expert's judgments."""

    def __init__(self, llm: LLMSettings, activities: list[str], scenarios_per_round: int,
                 generation_requests: int):
        self.activities = activities
        self.scenarios_per_round = scenarios_per_round
        self.generation_request_limit = generation_requests
        self.scenario_registry = ScenarioRegistry()
        self.specification: list[Constraint] = []
        self.generation_log: list[dict] = []
        self.generated_scenario_ids: set[str] = set()

        self.selection_instructions = analyst_instructions(scenarios_per_round)
        self.revision_instructions = revision_instructions(scenarios_per_round)
        self.selection_type = scenario_selection_type(scenarios_per_round)

        # The model calls generate_scenarios to get candidate cases. To submit its picks, it calls
        # final_result, which Pydantic AI builds from output_type with the list limit as maxItems.
        self.selector = Agent(llm.agent_model(), output_type=self.selection_type, instructions=self.selection_instructions,
                              model_settings=llm.model_settings())
        self.selector.tool_plain(sequential=True)(self.generate_scenarios)
        self.selector.output_validator(self.check_selection)
        self.reviser = Agent(llm.agent_model(), output_type=Revision, instructions=self.revision_instructions,
                             model_settings=llm.model_settings())

    @property
    def requests_remaining(self) -> int:
        return self.generation_request_limit - len(self.generation_log)

    async def select(self, prompt: str, specification: list[Constraint]):
        """Generates scenarios from the current specification and selects the ones to show the expert."""
        self.specification = specification
        self.generation_log.clear()
        self.generated_scenario_ids.clear()
        return await self.selector.run(prompt, usage_limits=UsageLimits(request_limit=SELECTION_REQUEST_LIMIT),
                                       retries=SELECTION_RETRIES)

    async def generate_scenarios(self, request: GenerationRequest) -> dict:
        """Generate examples from the current specification using preferences."""
        if self.requests_remaining <= 0:
            return {"error": "Generation request budget exhausted. Select from existing scenario IDs."}
        record = {"request": request.model_dump()}
        self.generation_log.append(record)
        model = generator_model(self.specification, self.activities)
        try:
            method, preferences = request.generator_arguments(self.activities)
            traces = await asyncio.to_thread(generate_traces, model, method, preferences,
                                             timeout=GENERATOR_TIMEOUT_SECONDS)
            response = self.register_generated_scenarios(traces)
        except (ValueError, RuntimeError) as error:
            response = {"error": str(error)}
        result = {**response, "requests_remaining": self.requests_remaining}
        record["result"] = result
        return result

    def register_generated_scenarios(self, traces: list[list[str]]) -> dict:
        registry = self.scenario_registry
        returned_ids = dict.fromkeys(registry.register(trace) for trace in traces)
        self.generated_scenario_ids.update(returned_ids)
        return {
            "scenarios": [{**registry.case(identifier), "already_judged": identifier in registry.shown_ids}
                          for identifier in returned_ids],
            "activities_not_yet_generated": [activity for activity in self.activities
                                             if activity not in registry.generated_activities],
        }

    def check_selection(self, selection: ScenarioSelection) -> ScenarioSelection:
        """Accepts only distinct, unjudged IDs generated in this step, in the number the round needs."""
        eligible = self.generated_scenario_ids - self.scenario_registry.shown_ids
        expected = min(self.scenarios_per_round, len(eligible))
        if len(set(selection.scenario_ids)) != len(selection.scenario_ids):
            raise ModelRetry("Select distinct scenario IDs.")
        if any(identifier not in eligible for identifier in selection.scenario_ids):
            raise ModelRetry("Select only IDs generated in this step that the expert has not judged yet.")
        if expected < self.scenarios_per_round and self.requests_remaining > 0:
            raise ModelRetry(f"Fewer than {number_word(self.scenarios_per_round)} new scenarios are available. "
                             "Make another generation request.")
        if len(selection.scenario_ids) != expected:
            raise ModelRetry(f"Select {expected} scenarios.")
        return selection

    async def revise(self, prompt: str):
        """Proposes constraint changes from the expert feedback and says whether enough behavior was shown."""
        return await self.reviser.run(prompt, usage_limits=UsageLimits(request_limit=REVISION_REQUEST_LIMIT),
                                      retries=REVISION_RETRIES)
