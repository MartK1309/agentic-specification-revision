"""Minimal deterministic verbalizer for DECLARE constraints.

``verbalize`` returns one short English sentence per template. Negatives are
phrased as prohibitions. Both experiments use it to describe constraints in prompts.
"""

from __future__ import annotations
from src.utils import subsumption

# Canonical template -> formatter. Binary formatters take (activation, target); unary take (activation).
_UNARY = {
    "Absence": lambda activation: f"Activity {activation} never occurs.",
    "AtMost1": lambda activation: f"Activity {activation} occurs at most once.",
    "AtMost2": lambda activation: f"Activity {activation} occurs at most twice.",
    "AtMost3": lambda activation: f"Activity {activation} occurs at most three times.",
    "Existence": lambda activation: f"Activity {activation} occurs at least once.",
    "AtLeast2": lambda activation: f"Activity {activation} occurs at least twice.",
    "AtLeast3": lambda activation: f"Activity {activation} occurs at least three times.",
    "Init": lambda activation: f"Every case starts with activity {activation}.",
    "End": lambda activation: f"Every case ends with activity {activation}.",
    "Exactly": lambda activation: f"Activity {activation} occurs exactly once.",
}

_BINARY = {
    # positive
    "Responded Existence": lambda activation, target: f"If {activation} occurs, then {target} also occurs.",
    "Response": lambda activation, target: f"Every {activation} is eventually followed by {target}.",
    "Alternate Response": lambda activation, target: (
        f"Every {activation} is eventually followed by {target}, with no other {activation} in between."),
    "Chain Response": lambda activation, target: f"Every {activation} is immediately followed by {target}.",
    "Precedence": lambda activation, target: (
        f"{target} can occur only if {activation} has already occurred before it. "
        f"{activation} may occur without {target}."),
    "Alternate Precedence": lambda activation, target: (
        f"{target} can occur only if {activation} occurred before it, "
        f"with no other {target} in between. {activation} may occur without {target}."),
    "Chain Precedence": lambda activation, target: (
        f"{target} can occur only if {activation} occurred immediately before it. "
        f"{activation} may occur without {target}."),
    # negative
    "Not Responded Existence": lambda activation, target: (
        f"If {activation} occurs, then {target} must not occur in the same case."),
    "Not Response": lambda activation, target: f"Once {activation} occurs, {target} must not occur afterward.",
    "Not Chain Response": lambda activation, target: f"{target} must not occur immediately after {activation}.",
    "Not Precedence": lambda activation, target: (
        f"Whenever {target} occurs, {activation} must not have occurred before it."),
    "Not Chain Precedence": lambda activation, target: (
        f"Whenever {target} occurs, {activation} must not occur immediately before it."),
    # couplings
    "Succession": lambda activation, target: (
        f"Every {activation} is eventually followed by {target}, "
        f"and {target} occurs only after {activation}."),
    "Co-Existence": lambda activation, target: f"{activation} and {target} either both occur or neither occurs.",
    "Not Succession": lambda activation, target: f"Once {activation} occurs, {target} must not occur afterward.",
    "Not Co-Existence": lambda activation, target: (
        f"{activation} and {target} must not both occur in the same case."),
}


def verbalize(template: str, activation: str | None,
              target: str | None) -> str:
    """Return one short English sentence describing the constraint."""
    template_name = subsumption.safe_normalize(template) or template
    if template_name in _UNARY:
        return _UNARY[template_name](activation)
    if template_name in _BINARY:
        return _BINARY[template_name](activation, target)
    # Fallback for any uncovered template; deterministic and non-empty.
    if target is None:
        return f"Constraint {template_name} applies to {activation}."
    return f"Constraint {template_name} applies to {activation} and {target}."
