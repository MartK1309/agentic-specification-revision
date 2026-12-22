"""Counterexamples violate one constraint of the current specification and satisfy all others."""

from __future__ import annotations
from src.scenario_based.scenario_registry import ScenarioRegistry
from src.scenario_based.specification_checks import violates_only_target_constraint
from src.utils.behavior_comparison import (
    WITHOUT_EMPTY_CASE,
    compare_specification_behavior,
)
from src.utils.declare_constraints import Constraint, decouple_constraints, written
from src.utils.regex_diagrams import shortest_breaking_case
from src.utils.scenario_generator import ModelTooLarge
from src.utils.subsumption import (
    ALL_COUPLINGS,
    branch_of,
    mirrored_weaker_forms,
    safe_normalize,
    weaker_forms,
)

def has_isolated_counterexample(specification: list[Constraint], constraint: Constraint, activities: list[str]) -> bool:
    """Check with MINERful whether removing the target constraint allows any new nonempty case."""
    remaining_constraints = [other for other in specification if other != constraint]
    specification_with_target = decouple_constraints(specification)
    specification_without_target = decouple_constraints(remaining_constraints)
    comparison = compare_specification_behavior([
        (activities, specification_with_target, specification_without_target)
    ])[0]
    return comparison[WITHOUT_EMPTY_CASE]["case_gold_allows_model_forbids"] is not None

def next_weaker_form(constraint: Constraint) -> Constraint | None:
    """Return the next weaker constraint in the subsumption hierarchy, or None if there is none."""
    template, *activities = constraint
    template_name = safe_normalize(template)
    if template_name is None or template_name in ALL_COUPLINGS or branch_of(template_name) is None:
        return None
    if len(activities) == 2:
        mirrored_forms = mirrored_weaker_forms(template_name, activities[0], activities[1])
        if mirrored_forms:
            weaker_template, first_activity, second_activity = mirrored_forms[0]
            return (compact_template_name(weaker_template), first_activity, second_activity)
    weaker_templates = weaker_forms(template_name)
    if not weaker_templates:
        return None
    return (compact_template_name(weaker_templates[0]), *activities)

def compact_template_name(template_name: str) -> str:
    """Convert a hierarchy name such as 'Chain Response' to the specification's 'ChainResponse'."""
    return template_name.replace(" ", "").replace("-", "")

def isolated_counterexample(specification: list[Constraint], constraint: Constraint, activities: list[str]) -> list[str] | None:
    """Break only the given constraint, while keeping its next weaker form when possible."""
    weaker_constraint = next_weaker_form(constraint)
    if weaker_constraint is not None and weaker_constraint not in specification:
        try:
            case = shortest_breaking_case(specification, constraint, activities, kept=(weaker_constraint,))
        except ModelTooLarge:
            case = None
        if case is not None:
            return case

    case = shortest_breaking_case(specification, constraint, activities)
    if case is None and has_isolated_counterexample(specification, constraint, activities):
        raise RuntimeError(f"the generator found no case breaking only {written(constraint)}, but one exists")
    return case

class CounterexampleTracker:
    """Track which constraints still need an isolated counterexample as the specification changes."""
    def __init__(self, activities: list[str]):
        self.activities = activities
        self.judged_counterexamples: dict[Constraint, list[str]] = {}
        self.generation_cache: dict[tuple[tuple[Constraint, ...], Constraint], list[str] | None] = {}
        self._pending_specification: tuple[Constraint, ...] | None = None
        self._pending_counterexamples: dict[Constraint, list[str]] = {}
        self.test_log: list[dict] = []

    def has_valid_judged_counterexample(self, specification: list[Constraint], constraint: Constraint) -> bool:
        """Check whether the earlier case still violates only this constraint after revision."""
        judged_case = self.judged_counterexamples.get(constraint)
        if judged_case is None:
            return False
        return violates_only_target_constraint(judged_case, constraint, specification, self.activities)

    def generate_counterexample(self, specification: list[Constraint], constraint: Constraint) -> list[str] | None:
        """Reuse a case or confirmed absence only for the same specification and target constraint."""
        cache_key = (tuple(specification), constraint)
        if cache_key not in self.generation_cache:
            self.generation_cache[cache_key] = isolated_counterexample(specification, constraint, self.activities)
        return self.generation_cache[cache_key]

    def find_counterexamples_for_review(
        self, specification: list[Constraint]
    ) -> tuple[dict[Constraint, list[str]], list[Constraint]]:
        """Return pending counterexamples by constraint and a separate list of tests too large to generate."""
        counterexamples_by_constraint = {}
        constraints_exceeding_generation_limit = []
        for constraint in specification:
            if self.has_valid_judged_counterexample(specification, constraint):
                continue
            try:
                case = self.generate_counterexample(specification, constraint)
            except ModelTooLarge:
                constraints_exceeding_generation_limit.append(constraint)
                continue
            if case is not None:
                counterexamples_by_constraint[constraint] = case

        # Reuse a complete review next round, but retry any tests that hit the generator limit.
        self._pending_specification = None if constraints_exceeding_generation_limit else tuple(specification)
        self._pending_counterexamples = counterexamples_by_constraint
        return counterexamples_by_constraint, constraints_exceeding_generation_limit

    def prepare_counterexamples(self, round_number: int, specification: list[Constraint],
                                scenario_registry: ScenarioRegistry) -> list[dict]:
        """Log the constraint tests and return only counterexamples the expert has not seen before."""
        if self._pending_specification == tuple(specification):
            counterexamples_by_constraint = self._pending_counterexamples
            constraints_exceeding_generation_limit = []
        else:
            counterexamples_by_constraint, constraints_exceeding_generation_limit = self.find_counterexamples_for_review(
                specification)
        self._pending_specification = None

        for constraint in constraints_exceeding_generation_limit:
            self.test_log.append({"round": round_number, "rule": written(constraint), "shown": False,
                                  "note": "test too large for the generator, tried again next round"})

        counterexamples_to_show = []
        for constraint, case in counterexamples_by_constraint.items():
            if not violates_only_target_constraint(case, constraint, specification, self.activities):
                raise RuntimeError(f"Counterexample for {written(constraint)} does not break only that constraint")
            retest = constraint in self.judged_counterexamples
            self.judged_counterexamples[constraint] = case
            scenario_id = scenario_registry.register(case)
            test_record = {"round": round_number, "rule": written(constraint), "scenario_id": scenario_id,
                           "activities": case, "retest": retest}
            if scenario_id in scenario_registry.shown_ids:
                self.test_log.append({**test_record, "shown": False, "note": "already judged in an earlier round"})
                continue
            self.test_log.append({**test_record, "shown": True})
            counterexamples_to_show.append(scenario_registry.case(scenario_id))
        return counterexamples_to_show
