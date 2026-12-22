"""DECLARE constraints written as text, such as Response(a, b), and read back as tuples, such as ("Response", "a", "b").

A constraint is a tuple of its template and its activities. The templates are the atomic ones the checkers in
allowed_cases and behavior_comparison both define. Reference specifications may also hold a coupling (Succession,
ExclusiveChoice), which atoms splits into its atomic parts."""

from __future__ import annotations
import re
from src.utils.verbalizer import verbalize

Constraint = tuple[str, ...]

UNARY = ("Init", "End", "Existence", "Absence", "AtMost1")
BINARY = ("RespondedExistence", "Response", "AlternateResponse", "ChainResponse", "Precedence",
          "AlternatePrecedence", "ChainPrecedence", "Choice", "NotCoExistence", "NotResponse", "NotPrecedence",
          "NotChainResponse")
TEMPLATES = UNARY + BINARY
COUPLINGS = {"Succession": ("Response", "Precedence"), "ExclusiveChoice": ("Choice", "NotCoExistence")}
REFERENCE_TEMPLATES = TEMPLATES + tuple(COUPLINGS)

SPOKEN_TEMPLATE_NAMES = {"RespondedExistence": "Responded Existence", "AlternateResponse": "Alternate Response",
          "ChainResponse": "Chain Response", "AlternatePrecedence": "Alternate Precedence",
          "ChainPrecedence": "Chain Precedence", "NotCoExistence": "Not Co-Existence",
          "NotResponse": "Not Response", "NotPrecedence": "Not Precedence",
          "NotChainResponse": "Not Chain Response", "Succession": "Succession"}
WRITTEN_CONSTRAINT = re.compile(r"\s*([A-Za-z0-9 \-]+?)\s*\((.*)\)\s*\.?\s*$")


def template_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def normalize_self_not_response(constraint: Constraint) -> Constraint:
    """Read NotResponse(a, a) as AtMost1(a): a second a would follow the first one."""
    if len(constraint) == 3 and constraint[0] == "NotResponse" and constraint[1] == constraint[2]:
        return ("AtMost1", constraint[1])
    return constraint


def written(constraint: Constraint) -> str:
    return f"{constraint[0]}({', '.join(constraint[1:])})"


def read_written(text: str, templates: tuple[str, ...] = TEMPLATES) -> Constraint:
    """Read back what written produced, keeping the activities' case."""
    match = WRITTEN_CONSTRAINT.match(text)
    if not match:
        raise ValueError(f"not written as Template(activity, activity): {text!r}")
    template = {template_key(name): name for name in templates}.get(template_key(match.group(1)))
    if template is None:
        raise ValueError(f"{match.group(1).strip()!r} is not in the template list")
    arguments = [argument.strip().strip("\"'") for argument in match.group(2).split(",")]
    if len(arguments) != (1 if template in UNARY else 2):
        raise ValueError(f"wrong number of activities in {text!r}")
    return (template, *arguments)


def meaning(constraint: Constraint) -> str:
    template, *arguments = constraint
    if template == "Choice":
        return f"At least one of {arguments[0]} and {arguments[1]} occurs."
    if template == "ExclusiveChoice":
        return f"Exactly one of {arguments[0]} and {arguments[1]} occurs, never both."
    return verbalize(SPOKEN_TEMPLATE_NAMES.get(template, template), arguments[0], arguments[1] if len(arguments) > 1 else None)


def atoms(constraint: Constraint) -> list[Constraint]:
    """A coupling as its atomic parts; any other constraint as itself."""
    if constraint[0] in COUPLINGS:
        return [(part, *constraint[1:]) for part in COUPLINGS[constraint[0]]]
    return [constraint]


def decouple_constraints(constraints: list[Constraint]) -> list[Constraint]:
    """The constraints as atomic constraints only, without duplicates."""
    return list(dict.fromkeys(part for constraint in constraints for part in atoms(constraint)))


def generator_model(constraints: list[Constraint], activities: list[str]) -> dict:
    """The constraints in the input format of the scenario generator (src/utils/scenario_generator.py)."""
    return {"name": "model", "tasks": activities,
            "constraints": [{"template": constraint[0].lower(),
                             "parameters": [[activity] for activity in constraint[1:]]}
                            for constraint in decouple_constraints(constraints)]}
