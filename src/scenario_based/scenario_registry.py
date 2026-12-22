"""Gives each distinct scenario one stable scenario ID, shared by the analyst's selected cases and the counterexamples, and records which scenarios the domain expert has already seen."""

from collections.abc import Iterable

class ScenarioRegistry:
    def __init__(self):
        self.scenarios: dict[str, list[str]] = {}
        self.shown_ids: set[str] = set()
        self.generated_activities: set[str] = set()

    def register(self, trace: list[str]) -> str:
        for identifier, activities in self.scenarios.items():
            if activities == trace:
                return identifier
        identifier = f"scenario_{len(self.scenarios) + 1}"
        self.scenarios[identifier] = trace
        self.generated_activities.update(trace)
        return identifier

    def case(self, identifier: str) -> dict:
        return {"id": identifier, "activities": self.scenarios[identifier]}

    def mark_shown(self, identifiers: Iterable[str]) -> None:
        self.shown_ids.update(identifiers)

    def restore(self, scenarios: dict[str, list[str]]) -> None:
        self.scenarios.update(scenarios)
        self.generated_activities = {activity for trace in self.scenarios.values() for activity in trace}
