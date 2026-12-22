"""Label mined decision units against the Table 17 reference."""

from __future__ import annotations
from src.event_log_based.evaluation import sepsis_reference
from src.utils import subsumption

def polarity(template: str) -> str:
    """Return 'neg' for prohibition templates, 'pos' otherwise.

    Polarity is derived structurally from the template name, so every negative
    branch is covered on any log, not just a fixed whitelist.
    """
    return "neg" if subsumption.is_negative(template) else "pos"


def index_atoms(atoms) -> dict[tuple, set[str]]:
    """Index reference atoms by (branch, pair_key) -> set of templates."""
    index: dict[tuple, set[str]] = {}
    for template, activation, target in atoms:
        name = subsumption.safe_normalize(template)
        if name is None:
            continue
        branch = subsumption.template_branch(name)
        if branch is None:
            continue
        key = (branch, subsumption.pair_key(name, activation, target, branch=branch))
        index.setdefault(key, set()).add(name)
    return index


REFERENCE_INDEX = index_atoms(sepsis_reference.decomposed_atoms())


def set_reference_source(source: str) -> int:
    """Load the 'table17' reference and return its atom count."""
    global REFERENCE_INDEX
    if source != "table17":
        raise ValueError(f"unknown reference source {source!r}")
    atoms = sepsis_reference.decomposed_atoms()
    REFERENCE_INDEX = index_atoms(atoms)
    return len(atoms)


def mirrored_precedence_entry(template: str, activation: str | None,
                              target: str | None) -> set[str]:
    """Return the reference precedence forms on the mirrored pair, or an empty set.

    Precedence(a, b) is stricter than Responded Existence(b, a), with the arguments swapped. 
    The branch keys are per activity pair, so a mined Responded Existence(b, a) never meets a Precedence(a, b) entry without this lookup,
    and was labeled remove where the correct label is stricter.
    """
    if subsumption.safe_normalize(template) != "Responded Existence":
        return set()
    if activation is None or target is None:
        return set()
    return REFERENCE_INDEX.get(("precedence", (target, activation)), set())


def mirrored_responded_existence_entry(template: str, activation: str | None,
                                       target: str | None) -> set[str]:
    """Return the reference Responded Existence form on the mirrored pair, or an empty set.

    The counterpart of mirrored_precedence_entry, walking the same edge the other way.
    Precedence(a, b) relaxes to Responded Existence(b, a), so a mined Precedence(a, b) with
    no precedence entry of its own is a relax when the reference holds Responded Existence(b, a).
    """
    if subsumption.safe_normalize(template) != "Precedence":
        return set()
    if activation is None or target is None:
        return set()
    response_templates = REFERENCE_INDEX.get(("response", (target, activation)), set())
    return {name for name in response_templates if name == "Responded Existence"}


def label_unit(template: str, activation: str | None,
               target: str | None) -> str:
    """Label a unit keep / relax / stricter / remove against Table 17."""
    template_name = subsumption.safe_normalize(template)
    if template_name is None:
        return "remove"
    branch = subsumption.branch_of(template_name)
    if branch is None:
        return "remove"
    key = (branch, subsumption.pair_key(template, activation, target, branch=branch))
    reference_templates = REFERENCE_INDEX.get(key, set())
    if not reference_templates:
        if mirrored_precedence_entry(template, activation, target):
            return "stricter"
        if mirrored_responded_existence_entry(template, activation, target):
            return "relax"
        return "remove"
    rank = subsumption.strictness_rank(template_name)
    if template_name in reference_templates:
        # The same relationship can also be stated at a stronger level on the swapped pair,
        # which the per-pair lookup above never sees.
        if mirrored_precedence_entry(template, activation, target):
            return "stricter"
        return "keep"
    if any(subsumption.strictness_rank(candidate) < rank for candidate in reference_templates):
        return "relax"          # the reference has a weaker form
    if any(subsumption.strictness_rank(candidate) > rank for candidate in reference_templates):
        return "stricter"       # the reference has a stricter form
    return "remove"


def label_unit_with_reference(template: str, activation: str | None,
                              target: str | None) -> tuple[str, str, bool]:
    """Return (raw_label, reference_label, gradable) from a single Table 17 lookup."""
    raw = label_unit(template, activation, target)
    if raw == "remove":
        return (raw, "remove", False)
    return (raw, raw, True)


def reference_label(template: str, activation: str | None,
                    target: str | None) -> tuple[str, bool]:
    """Return (reference_label, gradable).

    Closed-world removes (no Table 17 entry) return ("remove", False); every
    matched unit returns gradable=True with its own label (keep/relax/stricter).
    """
    _, label, gradable = label_unit_with_reference(template, activation, target)
    return (label, gradable)


def table17_weaker_forms(template: str, activation: str | None,
                          target: str | None) -> list[str]:
    """Return the Table 17 templates for this branch and pair that are strictly weaker than template."""
    branch = subsumption.template_branch(template)
    key = (branch, subsumption.pair_key(template, activation, target, branch=branch))
    table17_templates = REFERENCE_INDEX.get(key, set())
    if not table17_templates:
        return sorted(mirrored_responded_existence_entry(template, activation, target))
    rank = subsumption.strictness_rank(subsumption.normalize_template(template))
    return [candidate for candidate in table17_templates
            if subsumption.strictness_rank(candidate) < rank]


def table17_stricter_forms(template: str, activation: str | None,
                           target: str | None) -> list[str]:
    """Return the Table 17 templates for this branch and pair that are strictly stronger than template."""
    branch = subsumption.template_branch(template)
    key = (branch, subsumption.pair_key(template, activation, target, branch=branch))
    table17_templates = REFERENCE_INDEX.get(key, set())
    rank = subsumption.strictness_rank(subsumption.normalize_template(template))
    return [candidate for candidate in table17_templates
            if subsumption.strictness_rank(candidate) > rank]


# Template order for the reference audit.
_DISPLAY_ORDER = ["Init", "AtMostOne", "Succession", "Precedence", "CoExistence",
                  "NotSuccession", "NotCoExistence"]


def _format_rule(template: str, activation: str, target: str | None) -> str:
    if target is None:
        return f"{template}({activation})"
    return f"{template}({activation}, {target})"


def _print_raw_rules() -> None:
    """Print the reference constraints grouped by source template name."""
    grouped: dict[str, list[tuple[str, str, str | None]]] = {}
    for template, activation, target in sepsis_reference.RAW:
        grouped.setdefault(template, []).append((template, activation, target))

    ordered = _DISPLAY_ORDER + [t for t in grouped if t not in _DISPLAY_ORDER]
    index = 0
    for template in ordered:
        rules = grouped.get(template)
        if not rules:
            continue
        rules.sort(key=lambda rule: (rule[1], rule[2] or ""))
        print(f"\n[{template}]  ({len(rules)})")
        for _, activation, target in rules:
            index += 1
            print(f"  {index:3}. {_format_rule(template, activation, target)}")


def _print_decomposition() -> None:
    """Print the coupling to component mapping and the decomposed atom count."""
    print("\n=== Decomposition into component atoms ===")
    print("  AtMostOne      -> AtMost1")
    print("  Succession     -> Response + Precedence")
    print("  CoExistence    -> Responded Existence (both directions)")
    print("  NotSuccession  -> Not Response + Not Precedence")
    print("  NotCoExistence -> Not Responded Existence (both directions)")
    print("  Precedence     -> Precedence")
    print("  Init           -> Init")
    print(f"\nDecomposed atoms (used for matching mined units): "
          f"{len(sepsis_reference.decomposed_atoms())}")


def main() -> None:
    print("=== Sepsis reference specification ===")
    _print_raw_rules()

    composition = sepsis_reference.composition_counts()
    print(f"\nTotal rules: {len(sepsis_reference.RAW)}")
    print(f"Composition: {composition['positive_or_unary']} positive/unary, "
          f"{composition['negative']} negative")
    _print_decomposition()


if __name__ == "__main__":
    main()
