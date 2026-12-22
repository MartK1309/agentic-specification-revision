"""Sepsis reference specification used to label mined decision units.

The 100 stored constraints retain their source template names. ``decompose`` converts tuples
with source names into the component constraints used by discovery. It mirrors
``src.utils.subsumption.split_coupling``, which takes dicts with normalized names. The mapping is:
    AtMostOne      -> AtMost1
    Succession     -> Response + Precedence
    CoExistence    -> 2x Responded Existence (args swapped)
    NotSuccession  -> Not Response + Not Precedence
    NotCoExistence -> 2x Not Responded Existence (args swapped)
    Precedence     -> Precedence
    Init           -> Init
"""

from __future__ import annotations

RAW: list[tuple[str, str, str | None]] = []
RAW += [("Init", "ER Registration", None)]
for _activity in ["ER Registration", "ER Sepsis Triage", "ER Triage", "IV Liquid",
           "IV Antibiotics", "Return ER", "Release A", "Release B", "Release C",
           "Release D", "Release E"]:
    RAW.append(("AtMostOne", _activity, None))
RAW += [("Succession", "ER Registration", "ER Triage"),
        ("Succession", "ER Triage", "ER Sepsis Triage")]
RAW += [("Precedence", "ER Registration", "CRP"),
        ("Precedence", "ER Registration", "Leucocytes"),
        ("Precedence", "ER Registration", "LacticAcid"),
        ("Precedence", "ER Sepsis Triage", "IV Liquid"),
        ("Precedence", "ER Sepsis Triage", "IV Antibiotics"),
        ("Precedence", "ER Sepsis Triage", "Admission NC"),
        ("Precedence", "ER Sepsis Triage", "Admission IC"),
        ("Precedence", "ER Sepsis Triage", "Return ER")]
RAW += [("CoExistence", "IV Liquid", "IV Antibiotics")]
RAW += [("NotSuccession", "Admission IC", "IV Antibiotics"),
        ("NotSuccession", "Admission IC", "IV Liquid"),
        ("NotSuccession", "Admission NC", "IV Antibiotics"),
        ("NotSuccession", "Admission NC", "IV Liquid")]
for _target in ["Admission IC", "Admission NC", "CRP", "ER Sepsis Triage",
           "IV Antibiotics", "IV Liquid", "LacticAcid", "Leucocytes",
           "Release A", "Release B", "Release C", "Release D", "Release E"]:
    RAW.append(("NotSuccession", "Return ER", _target))
# Ordered release pairs
_NCE = ["A B", "A C", "A D", "A E", "B A", "B C", "B D", "B E",
        "C B", "C A", "C D", "C E", "D A", "D C", "D B", "D E",
        "E B", "E C", "E D", "E A"]
for _pair in _NCE:
    _source, _destination = _pair.split()
    RAW.append(("NotCoExistence", f"Release {_source}", f"Release {_destination}"))
# NotSuccession Release X -> 8 targets
for _source in ["A", "B", "C", "D", "E"]:
    for _target in ["Admission IC", "Admission NC", "CRP", "ER Sepsis Triage",
               "IV Antibiotics", "IV Liquid", "LacticAcid", "Leucocytes"]:
        RAW.append(("NotSuccession", f"Release {_source}", _target))

assert len(RAW) == 100, f"expected 100 rules, got {len(RAW)}"

# Templates that count as positive or unary for composition reporting.
_POSITIVE_OR_UNARY = {"Init", "AtMostOne", "Succession", "Precedence", "CoExistence"}


def decompose(template: str, activation: str, target: str | None
              ) -> list[tuple[str, str, str | None]]:
    """Convert a source constraint into normalized components."""
    if template == "AtMostOne":
        return [("AtMost1", activation, None)]
    if template == "Init":
        return [("Init", activation, None)]
    if template == "Succession":
        return [("Response", activation, target), ("Precedence", activation, target)]
    if template == "CoExistence":
        assert target is not None
        return [("Responded Existence", activation, target),
                ("Responded Existence", target, activation)]
    if template == "NotSuccession":
        return [("Not Response", activation, target),
                ("Not Precedence", activation, target)]
    if template == "NotCoExistence":
        assert target is not None
        return [("Not Responded Existence", activation, target),
                ("Not Responded Existence", target, activation)]
    if template == "Precedence":
        return [("Precedence", activation, target)]
    return [(template, activation, target)]


def decomposed_atoms() -> set[tuple[str, str, str | None]]:
    """Return the atoms (160) after decomposing all 100 rules."""
    atoms: set[tuple[str, str, str | None]] = set()
    for template, activation, target in RAW:
        for atom in decompose(template, activation, target):
            atoms.add(atom)
    return atoms


def composition_counts() -> dict[str, int]:
    """Return the positive/unary vs negative split of the 100 raw rules."""
    positive = sum(1 for t, _, _ in RAW if t in _POSITIVE_OR_UNARY)
    return {"positive_or_unary": positive, "negative": len(RAW) - positive}
