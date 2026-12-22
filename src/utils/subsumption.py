"""DECLARE template subsumption hierarchy and branch logic."""

from __future__ import annotations

_MINERFUL_TO_CANONICAL: dict[str, str] = {
    "RespondedExistence": "Responded Existence",
    "Response": "Response",
    "AlternateResponse": "Alternate Response",
    "ChainResponse": "Chain Response",
    "Precedence": "Precedence",
    "AlternatePrecedence": "Alternate Precedence",
    "ChainPrecedence": "Chain Precedence",
    "Succession": "Succession",
    "AlternateSuccession": "Alternate Succession",
    "ChainSuccession": "Chain Succession",
    "CoExistence": "Co-Existence",
    "NotRespondedExistence": "Not Responded Existence",
    "NotResponse": "Not Response",
    "NotAlternateResponse": "Not Alternate Response",
    "NotChainResponse": "Not Chain Response",
    "NotPrecedence": "Not Precedence",
    "NotAlternatePrecedence": "Not Alternate Precedence",
    "NotChainPrecedence": "Not Chain Precedence",
    "NotSuccession": "Not Succession",
    "NotAlternateSuccession": "Not Alternate Succession",
    "NotChainSuccession": "Not Chain Succession",
    "NotCoExistence": "Not Co-Existence",
    "Absence": "Absence",
    "AtLeast1": "Existence",
    "AtLeast2": "AtLeast2",
    "AtLeast3": "AtLeast3",
    "AtMost1": "AtMost1",
    "AtMost2": "AtMost2",
    "AtMost3": "AtMost3",
    "Init": "Init",
    "End": "End",
    "Exactly1": "Exactly",
}
_MINERFUL_TO_CANONICAL.update({name: name for name in _MINERFUL_TO_CANONICAL.values()})

_RESPONSE_LADDER: list[str] = [
    "Chain Response",
    "Alternate Response",
    "Response",
    "Responded Existence",
]

# Stops at Precedence. Precedence(a,b) is subsumed by Responded Existence(b,a), with the
# arguments swapped. A ladder holds only template names and every level shares the unit's
# activity pair, so the swap cannot live here. mirrored_weaker_forms and
# mirrored_stricter_forms cover that edge instead.
_PRECEDENCE_LADDER: list[str] = [
    "Chain Precedence",
    "Alternate Precedence",
    "Precedence",
]

# Negative response/precedence ladders, strict to weak
_NOT_RESPONSE_LADDER: list[str] = [
    "Not Responded Existence",
    "Not Response",
    "Not Chain Response",
]

_NOT_PRECEDENCE_LADDER: list[str] = [
    "Not Precedence",
    "Not Chain Precedence",
]

# Absence cardinality ladder — strictest (never occurs) to weakest (at most 3).
# MINERful's own chain stops at AtMost2 (Absence extends AtMost1 extends AtMost2), and its
# AtMost3 hangs off ExistenceConstraint as a sibling instead. AtMost3 is kept here because
# "at most 2" does imply "at most 3", so do not expect MINERful to have pruned it.
_ABSENCE_LADDER: list[str] = [
    "Absence",
    "AtMost1",
    "AtMost2",
    "AtMost3",
]

# At-least cardinality ladder, strict to weak. Mirrors MINERful's
# AtLeast3 extends AtLeast2 extends AtLeast1, where AtLeast1 is named Existence here.
_EXISTENCE_LADDER: list[str] = [
    "AtLeast3",
    "AtLeast2",
    "Existence",
]

_POSITIVE_COUPLINGS: set[str] = {
    "Succession",
    "Alternate Succession",
    "Chain Succession",
    "Co-Existence",
}
_NEGATIVE_COUPLINGS: set[str] = {
    "Not Succession",
    "Not Chain Succession",
    "Not Co-Existence",
}

_COUPLING_DECOMPOSITION: dict[str, tuple[str, str]] = {
    "Succession": ("Response", "Precedence"),
    "Alternate Succession": ("Alternate Response", "Alternate Precedence"),
    "Chain Succession": ("Chain Response", "Chain Precedence"),
    # Co-Existence decomposes with SWAPPED args — handled separately
    "Not Succession": ("Not Response", "Not Precedence"),
    "Not Chain Succession": ("Not Chain Response", "Not Chain Precedence"),
    # Not Co-Existence decomposes with SWAPPED args — handled separately
}

_SWAPPED_ARG_COUPLINGS: set[str] = {"Co-Existence", "Not Co-Existence"}

# All coupling templates, positive and negative combined.
ALL_COUPLINGS: frozenset[str] = frozenset(_POSITIVE_COUPLINGS | _NEGATIVE_COUPLINGS)

_LADDER_FOR_BRANCH: dict[str, list[str]] = {
    "response": _RESPONSE_LADDER,
    "precedence": _PRECEDENCE_LADDER,
    "not_response": _NOT_RESPONSE_LADDER,
    "not_precedence": _NOT_PRECEDENCE_LADDER,
    "absence": _ABSENCE_LADDER,
    "existence": _EXISTENCE_LADDER,
    "init": ["Init"],
    "end": ["End"],
    "exactly": ["Exactly"],
}
_TEMPLATE_BRANCH = {
    template: branch for branch, ladder in _LADDER_FOR_BRANCH.items() for template in ladder
}
UNARY_BRANCHES = {"absence", "existence", "init", "end", "exactly"}

# Placing "Not Alternate Response" between Not Response and Not Chain Response would be
# semantically right but would shift Not Chain Response's rank on that branch, so it waits
# for a miner that can actually produce it.
UNPLACED_TEMPLATES: frozenset[str] = frozenset(
    {
        "Not Alternate Response",
        "Not Alternate Precedence",
        "Not Alternate Succession",
    }
)

# Every name this module can produce must be placed, be a coupling, or be listed as unplaced.
# Guards against a template being added to the normalizer and then silently having no branch.
_unplaced = (
    set(_MINERFUL_TO_CANONICAL.values())
    - set(_TEMPLATE_BRANCH)
    - set(ALL_COUPLINGS)
    - UNPLACED_TEMPLATES
)
if _unplaced:
    raise RuntimeError(
        f"Templates with no branch and no coupling entry: {sorted(_unplaced)}"
    )


def normalize_template(name: str) -> str:
    """Normalize a miner-specific or already-normalized template name.

    Accepts MINERful PascalCase names (e.g. 'ChainResponse') and declare4py
    spaced names (e.g. 'Chain Response'). Returns the standard name.

    """
    result = _MINERFUL_TO_CANONICAL.get(name)
    if result is None:
        raise ValueError(f"Unknown template name: {name!r}")
    return result


def safe_normalize(name: str) -> str | None:
    """Return normalize_template(name), or None for an unknown template name."""
    return _MINERFUL_TO_CANONICAL.get(name)


def branch_of(template: str) -> str | None:
    """Return the subsumption branch for a normalized template name, or None if unknown."""
    return _TEMPLATE_BRANCH.get(template)


def template_branch(template: str) -> str | None:
    """Return the subsumption branch for a template name, or None for unknown or coupling names."""
    template_name = safe_normalize(template)
    if template_name is None:
        return None
    return branch_of(template_name)


def pair_key(
    template: str, activation: str | None, target: str | None, branch: str | None = None
) -> tuple:
    """Return the activity key for matching a constraint by its activities."""
    if branch is None:
        branch = template_branch(template)
    if branch in UNARY_BRANCHES:
        return (activation, None)
    return (activation, target)


def is_negative(template: str) -> bool:
    """Return True for a negative DECLARE template."""
    name = safe_normalize(template)
    if name is None:
        return False
    return name.startswith("Not ")


def split_coupling(constraint: dict) -> list[dict]:
    """Decompose a coupling constraint into its component branch constraints."""
    template = constraint["template"]
    activation = constraint.get("activation")
    target = constraint.get("target")

    if template in _SWAPPED_ARG_COUPLINGS:
        component = (
            "Responded Existence"
            if template == "Co-Existence"
            else "Not Responded Existence"
        )
        base = {
            k: v
            for k, v in constraint.items()
            if k not in ("template", "activation", "target")
        }
        return [
            {**base, "template": component, "activation": activation, "target": target},
            {**base, "template": component, "activation": target, "target": activation},
        ]

    if template in _COUPLING_DECOMPOSITION:
        t1, t2 = _COUPLING_DECOMPOSITION[template]
        base = {
            k: v
            for k, v in constraint.items()
            if k not in ("template", "activation", "target")
        }
        return [
            {**base, "template": t1, "activation": activation, "target": target},
            {**base, "template": t2, "activation": activation, "target": target},
        ]

    return [constraint]


def branch_key(constraint: dict) -> tuple:
    """Return a tuple that uniquely identifies a constraint's branch.

    The key is ``(branch_type, activation, target)`` for binary templates
    and ``(branch_type, activity)`` for unary templates.
    """
    template = constraint["template"]
    activation = constraint.get("activation")
    target = constraint.get("target")

    if template in ALL_COUPLINGS:
        raise ValueError(
            f"branch_key called on coupling template {template!r}. "
            "Call split_coupling first."
        )

    branch = _TEMPLATE_BRANCH.get(template)
    if branch is None:
        raise ValueError(f"Unknown template {template!r} — cannot determine branch.")

    if branch in UNARY_BRANCHES:
        return (branch, activation)

    return (branch, activation, target)


def mirrored_stricter_forms(
    template: str, activation: str | None, target: str | None
) -> list[tuple[str, str, str]]:
    """Return the precedence-family forms that are stricter than a Responded Existence unit."""
    if template != "Responded Existence" or activation is None or target is None:
        return []
    return [(name, target, activation) for name in reversed(_PRECEDENCE_LADDER)]


def mirrored_weaker_forms(
    template: str, activation: str | None, target: str | None
) -> list[tuple[str, str, str]]:
    """Return the Responded Existence form that is weaker than a Precedence unit.

    Precedence(a, b) is subsumed by Responded Existence(b, a), with the arguments swapped,
    so relaxing a Precedence unit all the way lands on the mirrored Responded Existence form.
    """
    if template != "Precedence" or activation is None or target is None:
        return []
    return [("Responded Existence", target, activation)]


def _ladder_for(template: str) -> list[str]:
    """Find the strict-to-weak ladder for a normalized atomic template."""
    if template in ALL_COUPLINGS:
        raise ValueError(f"Coupling template {template!r}. Call split_coupling first.")
    branch = branch_of(template)
    if branch is None:
        raise ValueError(f"Unknown template: {template!r}")
    return _LADDER_FOR_BRANCH[branch]

def strictness_rank(template: str) -> int:
    """Count the weaker forms on this branch; singleton templates have rank zero."""
    ladder = _ladder_for(template)
    return len(ladder) - 1 - ladder.index(template)

def weaker_forms(template: str) -> list[str]:
    """Return the weaker templates on this branch, nearest first."""
    ladder = _ladder_for(template)
    return ladder[ladder.index(template) + 1 :]

def stricter_forms(template: str) -> list[str]:
    """Return the stricter templates on this branch, nearest first."""
    ladder = _ladder_for(template)
    return list(reversed(ladder[:ladder.index(template)]))

def is_subsumed_by(strict: str, weak: str) -> bool:
    """Return whether strict is strictly stronger than weak on the same branch."""
    return branch_of(strict) is not None and weak in weaker_forms(strict)
