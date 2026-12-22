"""Load the reference and starting specifications as atomic constraints for the scenario dialogue."""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from src.scenario_based.specification_checks import (
    compare_constraint_strength,
    is_satisfiable,
    specification_automaton,
)
from src.utils.allowed_cases import summarize_reachability
from src.utils.declare_constraints import (
    REFERENCE_TEMPLATES,
    Constraint,
    atoms,
    generator_model,
    read_written,
    written,
)
from src.utils.evaluation_collection import COLLECTION, PROCESSES
from src.utils.json_io import read_json
from src.utils.scenario_generator import (
    FINISH_ACTION_LIMIT,
    finish_actions,
    prepare_generator_model,
)

BRIEF_CONTEXTS = {
    "fracture": "This process follows the treatment of a fracture for one patient.",
    "municipality": ("This process follows one municipal civil registration request. "
                     "The activity Stop refers to stopping the payment procedure."),
    "university": "This process follows university admission for one candidate.",
    "surgery": ("This process follows the perioperative care of one patient in elective colorectal surgery "
                "under an enhanced recovery program."),
}
STARTING_SPECIFICATIONS_FOLDER = "starting_specifications"
STARTING_CONSTRAINT_TYPES = ("unchanged", "weaker", "stricter", "extra")
PROCESS_NAMES = {"fracture": "Fracture treatment", "municipality": "Municipal civil registration",
                 "university": "University admission", "surgery": "Colorectal surgery care"}

@dataclass(frozen=True)
class DialogueProcess:
    """One starting specification with its process context, expert documentation and offline reference."""

    name: str
    folder: str
    brief_context: str
    activities: list[str]
    reference_specification: list[Constraint]
    runnable: bool  # False when the reference specification is too large for the scenario generator
    documentation: str
    reference_source: str
    source_files: list[str]

    starting_specification: list[Constraint]
    starting_specification_number: int
    starting_source: str
    starting_label: str
    starting_description: str
    starting_constraint_types: list[dict]

def _convert_branched_constraint_to_choice(rule: dict, initial_activities: set[str]) -> Constraint:
    """Convert RespondedExistence(a, {b, c}) to Choice(b, c) only when Init(a) guarantees the activation."""
    parameter_groups = rule["parameters"]
    if rule["template"] == "RespondedExistence" and len(parameter_groups) == 2:
        activations, targets = parameter_groups
        if len(activations) == 1 and len(targets) == 2 and activations[0] in initial_activities:
            return ("Choice", *targets)
    raise ValueError(f"Unsupported branched constraint {rule}")

def extract_atomic_reference_constraints(model: dict) -> list[Constraint]:
    """Split combined reference constraints and keep each atomic constraint in order of first appearance."""
    initial_activities = {
        rule["parameters"][0][0] for rule in model["constraints"]
        if rule["template"] == "Init" and len(rule["parameters"][0]) == 1
    }
    reference_constraints = []
    for rule in model["constraints"]:
        template = rule["template"]
        parameter_groups = rule["parameters"]
        if any(len(group) != 1 for group in parameter_groups):
            reference_constraints.append(_convert_branched_constraint_to_choice(rule, initial_activities))
            continue

        activities = tuple(group[0] for group in parameter_groups)
        if template == "AlternateSuccession":
            reference_constraints.append(("AlternateResponse", *activities))
            reference_constraints.append(("AlternatePrecedence", *activities))
        else:
            reference_constraints.extend(atoms((template, *activities)))
    return list(dict.fromkeys(reference_constraints))

def split_starting_constraints(entries: list[dict]) -> dict[Constraint, dict]:
    """Map each atomic constraint to its source entry. Duplicates keep their first position and last entry."""
    entries_by_constraint = {}
    for entry in entries:
        constraint = read_written(entry["rule"], REFERENCE_TEMPLATES)
        atomic_constraints = atoms(constraint)
        if len(atomic_constraints) > 1 and entry.get("type") != "unchanged":
            raise ValueError(f"{entry['rule']}: only an unchanged coupling can be split into its parts")
        for atomic_constraint in atomic_constraints:
            entries_by_constraint[atomic_constraint] = entry
    return entries_by_constraint

def available_starting_specification_numbers(folder: str, collection: Path = COLLECTION) -> list[int]:
    """List the process's starting specification numbers in ascending order without loading the files."""
    if folder not in PROCESSES:
        raise ValueError(f"{folder!r} is not a known process. Choose from {', '.join(PROCESSES)}.")
    files = list((collection / folder / STARTING_SPECIFICATIONS_FOLDER).glob("*.json"))
    if not files or any(not path.stem.isdigit() for path in files):
        raise ValueError(f"{folder}: {STARTING_SPECIFICATIONS_FOLDER} must hold files named <number>.json")
    return sorted(int(path.stem) for path in files)

def validate_starting_constraint_types(
    entries_by_constraint: dict[Constraint, dict], reference_specification: list[Constraint], activities: list[str],
    documentation: str, filename: str,
) -> list[dict]:
    """Check the declared types and cited sentences, then return the viewer metadata in constraint order."""
    starting_constraint_types = []
    for constraint, entry in entries_by_constraint.items():
        constraint_text = written(constraint)
        constraint_type = entry.get("type")
        if constraint_type not in STARTING_CONSTRAINT_TYPES:
            raise ValueError(f"{filename}: {constraint_text} has type {constraint_type!r}; "
                             f"use one of {', '.join(STARTING_CONSTRAINT_TYPES)}")
        if constraint_type == "unchanged" and constraint not in reference_specification:
            raise ValueError(f"{filename}: {constraint_text} is marked unchanged but is not a reference rule")
        if constraint_type != "unchanged" and constraint in reference_specification:
            raise ValueError(f"{filename}: {constraint_text} is a reference rule, so its type is unchanged")

        metadata = {"rule": constraint_text, "type": constraint_type}
        replaced_constraint_text = entry.get("gold_rule")
        replaces_reference_constraint = constraint_type in ("weaker", "stricter")
        if replaces_reference_constraint != (replaced_constraint_text is not None):
            raise ValueError(f"{filename}: {constraint_text} needs gold_rule exactly when "
                             "its type is weaker or stricter")
        if replaced_constraint_text is not None:
            replaced_reference_constraint = read_written(replaced_constraint_text, REFERENCE_TEMPLATES)
            if replaced_reference_constraint not in reference_specification:
                raise ValueError(f"{filename}: {replaced_constraint_text}, replaced by {constraint_text}, "
                                 "is not a reference rule")
            if compare_constraint_strength(replaced_reference_constraint, constraint, activities) != constraint_type:
                raise ValueError(f"{filename}: {constraint_text} is not {constraint_type} "
                                 f"than {replaced_constraint_text}")
            metadata["gold_rule"] = replaced_constraint_text

        cited_sentence = entry.get("contradicted_by")
        if cited_sentence and cited_sentence not in documentation:
            raise ValueError(f"{filename}: the sentence given for {constraint_text} is not in documentation.txt")
        starting_constraint_types.append(metadata)
    return starting_constraint_types

def validate_constraint_text(constraints: list[Constraint], folder: str) -> None:
    """Check that writing and reading each constraint preserves its template and activity names."""
    for constraint in constraints:
        read_back = read_written(written(constraint), REFERENCE_TEMPLATES)
        if read_back != constraint:
            raise ValueError(f"{folder}: {written(constraint)} reads back as {written(read_back)}")

def validate_reference_specification(reference_specification: list[Constraint], activities: list[str],
                                     documentation: str, folder: str) -> None:
    """Check the process inputs and ensure each activity can occur in an allowed nonempty case."""
    if not documentation:
        raise ValueError(f"{folder}: documentation must not be empty")
    if not activities or any(not isinstance(activity, str) or not activity for activity in activities):
        raise ValueError(f"{folder}: reference activities must be nonempty strings")
    if len(activities) != len(set(activities)):
        raise ValueError(f"{folder}: reference activities must be unique")
    validate_constraint_text(reference_specification, folder)
    reachability = summarize_reachability(specification_automaton(reference_specification, activities))
    if not reachability["satisfiable"]:
        raise ValueError(f"{folder}: reference specification allows no nonempty case")
    if not all(reachability["can_occur"].values()):
        raise ValueError(f"{folder}: not all reference activities can occur")

def validate_starting_specification(starting_specification: list[Constraint], activities: list[str],
                                    starting_specification_data: dict, folder: str) -> None:
    """Check that the starting specification uses reference activities and allows at least one nonempty case."""
    if "source_text" in starting_specification_data and starting_specification_data["activities"] != activities:
        raise ValueError(f"{folder}: the extraction must use the reference activities")
    if any(activity not in activities for constraint in starting_specification for activity in constraint[1:]):
        raise ValueError(f"{folder}: starting rules must use reference activities")
    validate_constraint_text(starting_specification, folder)
    if not is_satisfiable(starting_specification, activities):
        raise ValueError(f"{folder}: starting specification allows no nonempty case")

def reference_specification_is_runnable(reference_specification: list[Constraint], activities: list[str],
                                        folder: str) -> bool:
    """Check whether the prepared reference fits the scenario generator's limit on finish actions."""
    prepared_model = prepare_generator_model(generator_model(reference_specification, activities))
    if prepared_model is None:
        raise ValueError(f"{folder}: the generator cannot produce a reference case")
    return finish_actions(prepared_model["constraints"]) <= FINISH_ACTION_LIMIT

def _describe_starting_source(starting_specification_data: dict, number: int, filename: str) -> str:
    """Identify a frozen extraction or a numbered starting specification in the run settings."""
    if "source_text" in starting_specification_data:
        return f"frozen extraction, {filename}"
    label = starting_specification_data.get("label", "")
    label_suffix = f" ({label})" if label else ""
    return f"starting specification {number}{label_suffix}, {filename}"

def _load_selected_process_variants(folder: str, collection: Path,
                                    starting_numbers: list[int]) -> list[DialogueProcess]:
    """Load the shared process inputs once and validate each requested starting specification separately."""
    reference_path = collection / folder / "reference_model.json"
    documentation_path = collection / folder / "documentation.txt"
    reference_model = read_json(reference_path)
    activities = reference_model["tasks"]
    reference_specification = extract_atomic_reference_constraints(reference_model)
    documentation = documentation_path.read_text(encoding="utf-8").strip()
    validate_reference_specification(reference_specification, activities, documentation, folder)
    runnable = reference_specification_is_runnable(reference_specification, activities, folder)

    variants = []
    for number in starting_numbers:
        relative_path = f"{folder}/{STARTING_SPECIFICATIONS_FOLDER}/{number}.json"
        starting_specification_path = collection / relative_path
        starting_specification_data = read_json(starting_specification_path)
        entries_by_constraint = split_starting_constraints(starting_specification_data["rules"])
        starting_specification = list(entries_by_constraint)
        validate_starting_specification(starting_specification, activities, starting_specification_data, folder)
        starting_constraint_types = validate_starting_constraint_types(
            entries_by_constraint, reference_specification, activities, documentation, relative_path)

        variants.append(DialogueProcess(
            name=PROCESS_NAMES[folder], folder=folder, brief_context=BRIEF_CONTEXTS[folder], activities=activities,
            reference_specification=reference_specification, runnable=runnable, documentation=documentation,
            reference_source=f"evaluation collection, {folder}/reference_model.json",
            source_files=[str(reference_path), str(documentation_path), str(starting_specification_path)],
            starting_specification=starting_specification, starting_specification_number=number,
            starting_source=_describe_starting_source(starting_specification_data, number, relative_path),
            starting_label=starting_specification_data.get("label", ""),
            starting_description=starting_specification_data.get("description", ""),
            starting_constraint_types=starting_constraint_types))
    return variants

def load_process_variants(folder: str, collection: Path = COLLECTION) -> list[DialogueProcess]:
    """Load one process with each of its starting specifications, in ascending number order."""
    starting_numbers = available_starting_specification_numbers(folder, collection)
    return _load_selected_process_variants(folder, collection, starting_numbers)

def load_process(folder: str, collection: Path = COLLECTION,
                 starting_specification_number: int | None = None) -> DialogueProcess:
    """Load one process with the requested starting specification, defaulting to the lowest number."""
    available_numbers = available_starting_specification_numbers(folder, collection)
    number = available_numbers[0] if starting_specification_number is None else starting_specification_number
    if number not in available_numbers:
        raise ValueError(f"{folder} has no starting specification {number}. Choose from {available_numbers}.")
    return _load_selected_process_variants(folder, collection, [number])[0]

def load_processes(collection: Path = COLLECTION) -> list[DialogueProcess]:
    """Load every process with only its lowest-numbered starting specification."""
    return [load_process(folder, collection) for folder in PROCESSES]
