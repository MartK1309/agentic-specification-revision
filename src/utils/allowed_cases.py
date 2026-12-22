"""Exact checks on small DECLARE specifications through the scenario generator's own automata.

Each constraint becomes a constraint automaton from third_party/scenario_generator/builders.py, and a
specification becomes the product automaton of its constraints, stepped the way the planner steps them (self loops
dropped, an automaton with no move on an activity stays put). Every answer therefore uses the meaning the scenarios
use, and is decided over all finite cases rather than up to a length. The empty case never counts."""

from __future__ import annotations
import collections
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]

sys.path.append(str(ROOT / "third_party/scenario_generator"))

from builders import declare_factory

class ConstraintAutomaton(NamedTuple):
    start: str
    moves: dict[tuple[str, str], str]
    accepting_states: set[str]
    stuck_states: set[str]


def constraint_automaton(
    constraint: tuple, index: int, activities: list[str]
) -> ConstraintAutomaton:
    template, *arguments = constraint
    definition = declare_factory(
        {
            "type": template.lower(),
            "act1": arguments[0],
            "act2": arguments[1] if len(arguments) > 1 else None,
        },
        index,
        activities,
    )
    moves = {}
    for source, activity, target in definition["transitions"]:
        if source != target:
            previous_target = moves.setdefault((source, activity), target)
            if previous_target != target:
                raise ValueError(f"{constraint}: conflicting targets from {source} on {activity}")
    accepting = definition["final"]
    accepting = {accepting} if isinstance(accepting, str) else set(accepting)
    # A state with no move out stays put forever, so a non-accepting one can never accept again.
    states = {source for source, _, _ in definition["transitions"]} | {
        target for _, _, target in definition["transitions"]
    }
    stuck = {
        state
        for state in states - accepting
        if not any(source == state for source, _ in moves)
    }
    return ConstraintAutomaton(definition["init"], moves, accepting, stuck)


class ProductAutomaton:
    """All constraint automata of a specification run side by side; a state holds one state per constraint."""

    def __init__(self, constraints, activities: list[str]):
        self.constraints = sorted(set(map(tuple, constraints)))
        self.activities = activities
        self.constraint_automata = [
            constraint_automaton(constraint, index, activities)
            for index, constraint in enumerate(self.constraints)
        ]

    def start(self) -> tuple:
        return tuple(automaton.start for automaton in self.constraint_automata)

    def step(self, state: tuple, activity: str) -> tuple:
        return tuple(
            automaton.moves.get((current, activity), current)
            for current, automaton in zip(state, self.constraint_automata)
        )

    def accepting(self, state: tuple) -> bool:
        return all(
            current in automaton.accepting_states
            for current, automaton in zip(state, self.constraint_automata)
        )

    def stuck(self, state: tuple) -> bool:
        return any(
            current in automaton.stuck_states
            for current, automaton in zip(state, self.constraint_automata)
        )

    def accepts(self, trace) -> bool:
        state = self.start()
        for activity in trace:
            state = self.step(state, activity)
        return self.accepting(state)


def summarize_reachability(automaton: ProductAutomaton) -> dict:
    """Whether the specification allows a nonempty case, and which activities can occur in an allowed case."""
    start = automaton.start()
    edges, queue = {}, collections.deque([start])
    seen = {start}
    while queue:
        state = queue.popleft()
        edges[state] = {
            activity: following
            for activity in automaton.activities
            if not automaton.stuck(following := automaton.step(state, activity))
        }
        for following in edges[state].values():
            if following not in seen:
                seen.add(following)
                queue.append(following)
    before = collections.defaultdict(list)
    for state, moves in edges.items():
        for following in moves.values():
            before[following].append(state)
    can_reach_acceptance = {state for state in edges if automaton.accepting(state)}
    queue = collections.deque(can_reach_acceptance)
    while queue:
        for earlier in before[queue.popleft()]:
            if earlier not in can_reach_acceptance:
                can_reach_acceptance.add(earlier)
                queue.append(earlier)
    return {
        "satisfiable": any(following in can_reach_acceptance for following in edges[start].values()),
        "can_occur": {
            activity: any(moves.get(activity) in can_reach_acceptance for moves in edges.values())
            for activity in automaton.activities
        },
    }


def shortest_case_only_first_accepts(first: ProductAutomaton, second: ProductAutomaton) -> list[str] | None:
    """Shortest nonempty case the first specification accepts and the second rejects, or None when there is none."""
    start = (first.start(), second.start())
    paths: dict[tuple, list[str]] = {}
    queue = collections.deque([(start, [])])
    while queue:
        state, path = queue.popleft()
        for activity in first.activities:
            following = (first.step(state[0], activity), second.step(state[1], activity))
            if following in paths or first.stuck(following[0]):
                continue
            paths[following] = path + [activity]
            if first.accepting(following[0]) and not second.accepting(following[1]):
                return paths[following]
            queue.append((following, paths[following]))
    return None
