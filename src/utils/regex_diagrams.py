"""Rule diagrams for the scenario generator built from MINERful's regular expressions.

dk.brics (the library the MINERful checker uses) turns each satisfaction or violation expression into a minimal
complete diagram, written in the dictionary shape that ScenarioGeneration's builders.declare_factory returns. A
wrapper file mounted next to the model hands these diagrams to the stock generator, so its code and image stay
unchanged. Generation and checking then read the same meaning of every rule."""

from __future__ import annotations
import functools
import json
import math
import tempfile
from pathlib import Path
from src.utils.behavior_comparison import (
    MINERFUL_KEYS,
    ROOT,
    character_map,
    compile_java,
    load_expressions,
    placeholders,
    run_java,
    specification_expressions,
)
from src.utils.declare_constraints import Constraint, atoms, normalize_self_not_response
from src.utils.scenario_generator import (
    Preference,
    ScenarioMethod,
    check_finish_action_limit,
    read_generated_traces,
    run_scenario_generator,
    scenario_activity_name,
)

JAVA_SOURCE = Path(__file__).with_name("RegexDiagram.java")
VIOLATIONS_FILE = (
    ROOT
    / "data/logical_negations/regular_expressions.json"
)
VIOLATION_KEYS = {
    **MINERFUL_KEYS,
    "Choice": "Choice(a, b)",
    "ExclusiveChoice": "ExclusiveChoice(a, b)",
    "Succession": "Succession(a, b)",
}
DIAGRAM_TEMPLATE = "regexdiagram"
DIAGRAM_FILE = "diagrams.json"
WRAPPER_FILE = "regex_diagram_tool.py"
DEAD = "dead"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
SHORTEST = ScenarioMethod(planner="topk", plan_count=1)
NONEMPTY = Preference("minlen", ("1",))
# Runs inside the stock image: the generator's own declare_factory, except that a rule named regexdiagram takes its
# diagram from the mounted file. Everything after that step (PDDL, planner, plan reading) is stock.
WRAPPER = """import json
import sys
sys.path.insert(0, "/app")
import tool
stock_factory = tool.declare_factory
DIAGRAMS = json.load(open("/app/model/diagrams.json"))
def factory(constraint, idx, alphabet):
    if constraint["type"] == "regexdiagram":
        definition = DIAGRAMS[constraint["act1"]]
        return {**definition, "transitions": [tuple(step) for step in definition["transitions"]]}
    return stock_factory(constraint, idx, alphabet)
tool.declare_factory = factory
sys.argv = ["tool.py", *sys.argv[1:]]
tool.main()
"""

def minimal_diagrams(
    alphabet: str, expression_groups: list[list[str]]
) -> list[dict]:
    """One minimal complete diagram per group, for the intersection of its expressions, with states numbered from 0."""
    lines = [
        f"{index}\t{alphabet}\t" + "\t".join(expressions)
        for index, expressions in enumerate(expression_groups)
    ]
    output = run_java(compile_java(JAVA_SOURCE), JAVA_SOURCE.stem, "\n".join(lines) + "\n")
    diagrams: dict[str, dict] = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if parts[0] == "A":
            diagrams[parts[1]] = {
                "count": int(parts[2]),
                "initial": parts[3],
                "accepting": [state for state in parts[4].split(",") if state],
                "steps": [],
            }
        elif parts[0] == "T":
            diagrams[parts[1]]["steps"].append((parts[2], parts[3], parts[4]))
    return [diagrams[str(index)] for index in range(len(expression_groups))]

@functools.cache
def violation_expressions() -> dict[str, str]:
    return json.loads(VIOLATIONS_FILE.read_text(encoding="utf-8"))

def violation_expression(constraint: Constraint, characters: dict[str, str]) -> str:
    """Return a regular expression that accepts exactly the traces that violate this constraint."""
    template, *activities = normalize_self_not_response(constraint)
    if len(set(activities)) != len(activities):
        raise ValueError(
            f"MINERful's expressions assume different activities, cannot check {constraint}"
        )
    key = VIOLATION_KEYS[template]
    substitutions = {
        ord(letter): characters[name]
        for letter, name in zip(placeholders(key), activities, strict=True)
    }
    return violation_expressions()[key].translate(substitutions)

def build_generator_diagrams(
    *, satisfy: list[Constraint], violate: Constraint, activities: list[str]
) -> list[dict]:
    """Build one diagram for each constraint to satisfy and one for the constraint to violate."""
    characters = character_map(activities)
    satisfaction_expressions = load_expressions()
    expression_groups = [
        specification_expressions(atoms(constraint), characters, satisfaction_expressions)
        for constraint in satisfy
    ]
    expression_groups.append([violation_expression(violate, characters)])
    diagrams = minimal_diagrams("".join(characters.values()), expression_groups)

    activity_names = {character: scenario_activity_name(activity) for activity, character in characters.items()}
    definitions = []
    for index, diagram in enumerate(diagrams):
        if not diagram["accepting"]:
            if index == len(satisfy):
                raise ValueError(f"No trace violates {violate}")
            raise ValueError(f"No trace satisfies {satisfy[index]}")
        definitions.append(to_generator_diagram(diagram, index, activity_names))
    return definitions

def to_generator_diagram(diagram: dict, index: int, activity_names: dict[str, str]) -> dict:
    """Convert one minimal diagram to ScenarioGeneration's state and transition format."""
    def state_name(number: int | str) -> str:
        return f"rx{index}_s{number}"

    states = [state_name(number) for number in range(diagram["count"])]
    transitions = [
        (state_name(source), activity_names[character], state_name(target))
        for source, character, target in diagram["steps"]
    ]
    if any(target == DEAD for _, _, target in diagram["steps"]):
        dead_state = state_name(DEAD)
        states.append(dead_state)
        transitions.extend((dead_state, name, dead_state) for name in activity_names.values())

    accepting = [state_name(number) for number in diagram["accepting"]]
    definition = {
        "name": f"regexdiagram_{index}",
        "states": states,
        "init": state_name(diagram["initial"]),
        "transitions": transitions,
        "final": accepting[0] if len(accepting) == 1 else accepting,
    }
    if len(accepting) > 1:
        definition["abstract"] = f"rx{index}_abstract"
        states.append(definition["abstract"])
    return definition

def diagram_name(index: int) -> str:
    # The generator's parser keeps only lowercase letters and underscores in activity names, so no digits.
    return "diagram_" + "".join(LETTERS[int(digit)] for digit in str(index))

def shortest_breaking_case(
    specification: list[Constraint],
    constraint: Constraint,
    activities: list[str],
    kept: tuple[Constraint, ...] = (),
) -> list[str] | None:
    """Find a shortest nonempty trace that violates constraint, satisfies every other constraint in the specification,
    and satisfies every constraint in kept. Return None if the generator finds no such trace."""
    other_constraints = [other for other in specification if other != constraint]
    definitions = build_generator_diagrams(satisfy=other_constraints + list(kept), violate=constraint, activities=activities)
    finish_actions = math.prod(
        1 if isinstance(item["final"], str) else len(item["final"])
        for item in definitions
    )
    check_finish_action_limit(finish_actions)
    diagrams = {
        diagram_name(index): definition for index, definition in enumerate(definitions)
    }
    model = {
        "name": "model",
        "tasks": activities,
        "constraints": [
            {"template": DIAGRAM_TEMPLATE, "parameters": [[name]]} for name in diagrams
        ],
    }
    with tempfile.TemporaryDirectory(prefix="counterexample-") as directory:
        folder = Path(directory)
        (folder / DIAGRAM_FILE).write_text(json.dumps(diagrams), encoding="utf-8")
        (folder / WRAPPER_FILE).write_text(WRAPPER, encoding="utf-8")
        path = run_scenario_generator(model, directory, SHORTEST, (NONEMPTY,), wrapper_file=WRAPPER_FILE)
        cases = read_generated_traces(path, activities)
    return cases[0] if cases else None
