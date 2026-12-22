"""Compare the cases accepted by two DECLARE specifications over the same activities.

Python translates constraints into MINERful expressions. Java compares their accepted cases
with and without the empty case. Whole-specification equivalence uses the result including it.
"""

from __future__ import annotations
import atexit
import functools
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from src.utils.declare_constraints import normalize_self_not_response

ROOT = Path(__file__).resolve().parents[2]

AUTOMATON_JAR = ROOT / "third_party/minerful/lib/automaton.jar"
JAVA_SOURCE = Path(__file__).with_name("MinerfulLanguageCheck.java")
EXPRESSIONS_FILE = (
    ROOT
    / "third_party/minerful/re-ltlf-fsa/MINERful-discoverable-constraints--regular-expressions.json"
)
FIRST_CHARACTER = "A"
MAXIMUM_ACTIVITIES = 26
WITH_EMPTY_CASE = "full"
WITHOUT_EMPTY_CASE = "nonempty"

# Our template name to the key in MINERful's file. The key lists the placeholders in the order of our arguments,
# so "Precedence(b, a)" means our first argument is placeholder b and our second is placeholder a.
MINERFUL_KEYS = {
    "Init": "Init(a)",
    "End": "End(a)",
    "Existence": "AtLeast1(a)",
    "Absence": "Absence(a)",
    "AtMost1": "AtMost1(a)",
    "AtMost2": "AtMost2(a)",
    "RespondedExistence": "RespondedExistence(a, b)",
    "Response": "Response(a, b)",
    "AlternateResponse": "AlternateResponse(a, b)",
    "ChainResponse": "ChainResponse(a, b)",
    "Precedence": "Precedence(b, a)",
    "AlternatePrecedence": "AlternatePrecedence(b, a)",
    "ChainPrecedence": "ChainPrecedence(b, a)",
    "NotCoExistence": "NotCoExistence(a, b)",
    "NotResponse": "NotResponse(a, b)",
    "NotPrecedence": "NotPrecedence(b, a)",
    "NotChainResponse": "NotChainResponse(a, b)",
    "NotChainPrecedence": "NotChainPrecedence(b, a)",
}
# Choice has no key in the JSON file. This is the template string of MINERful's own Choice.java, line 16.
OWN_EXPRESSIONS = {"Choice": ("[^ab]*([ab][^ab]*){1,}[^ab]*", ("a", "b"))}

def placeholders(key: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w", key.split("(")[1]))

@functools.cache
def load_expressions() -> dict[str, str]:
    return json.loads(EXPRESSIONS_FILE.read_text())

def regular_expression(
    constraint: tuple, characters: dict[str, str], expressions: dict[str, str]
) -> str:
    """Substitute the activity characters into the expression for this constraint template."""
    template, *arguments = constraint
    if template in OWN_EXPRESSIONS:
        text, order = OWN_EXPRESSIONS[template]
    else:
        key = MINERFUL_KEYS[template]
        text, order = expressions[key], placeholders(key)
    assert len(order) == len(arguments), constraint
    return text.translate(
        {
            ord(placeholder): characters[argument]
            for placeholder, argument in zip(order, arguments)
        }
    )

def specification_expressions(
    specification: list[tuple], characters: dict[str, str], expressions: dict[str, str]
) -> list[str]:
    """Return one expression per constraint. A case must match all of them to satisfy the specification."""
    result = []
    for constraint in specification:
        constraint = normalize_self_not_response(constraint)
        if constraint[0] not in MINERFUL_KEYS and constraint[0] not in OWN_EXPRESSIONS:
            raise ValueError(
                f"{constraint[0]} has no MINERful regular expression, cannot check {constraint}"
            )
        if len(set(constraint[1:])) < len(constraint[1:]):
            raise ValueError(
                f"MINERful's regular expressions assume different activities, cannot check {constraint}"
            )
        result.append(regular_expression(constraint, characters, expressions))
    return result

def character_map(activities: list[str]) -> dict[str, str]:
    if len(activities) > MAXIMUM_ACTIVITIES:
        raise ValueError(
            f"{len(activities)} activities, at most {MAXIMUM_ACTIVITIES} fit one character each"
        )
    return {
        name: chr(ord(FIRST_CHARACTER) + index) for index, name in enumerate(activities)
    }

def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    return str(Path(home) / "bin" / name) if home else name

@functools.cache
def compile_java(source: Path = JAVA_SOURCE) -> Path:
    workspace = tempfile.TemporaryDirectory(prefix="minerful-")
    atexit.register(workspace.cleanup)
    folder = Path(workspace.name)
    subprocess.run([java_tool("javac"), "-cp", AUTOMATON_JAR, "-d", folder, source], check=True)
    return folder

def run_java(compiled_classes: Path, class_name: str, data: str) -> str:
    classpath = os.pathsep.join((str(compiled_classes), str(AUTOMATON_JAR)))
    command = [java_tool("java"), "-cp", classpath, class_name]
    return subprocess.run(command, input=data, capture_output=True, text=True, check=True).stdout

def format_comparisons_for_java(comparisons: list[dict]) -> str:
    lines = []
    for comparison in comparisons:
        lines.append("JOB\t" + comparison["id"])
        lines.append("ALPHABET\t" + comparison["alphabet"])
        lines.extend("MODEL\t" + expression for expression in comparison["model"])
        lines.extend("GOLD\t" + expression for expression in comparison["gold"])
        lines.append("END")
    return "\n".join(lines) + "\n"


def run_java_behavior_comparison(compiled_classes: Path, comparisons: list[dict]) -> dict[str, dict]:
    """Start MinerfulLanguageCheck.main, which calls compareAcceptedCases for each specification pair."""
    output = run_java(compiled_classes, JAVA_SOURCE.stem, format_comparisons_for_java(comparisons))
    return read_java_comparison_results(output)

def read_java_comparison_results(output: str) -> dict[str, dict]:
    """Read the whole-specification verdicts.

    NONE means no counterexample exists. An empty counterexample field is the empty case.
    """
    languages: dict[str, dict] = {}
    for line in output.splitlines():
        identifier, variant, sound, complete, satisfiable, unsound_case, incomplete_case = line.split("\t")
        languages.setdefault(identifier, {})[variant] = {
            "sound": sound == "true",
            "complete": complete == "true",
            "satisfiable": satisfiable == "true",
            "case_model_allows_gold_forbids": None if unsound_case == "NONE" else unsound_case,
            "case_gold_allows_model_forbids": None if incomplete_case == "NONE" else incomplete_case,
        }
    return languages

def compare_specification_behavior(
    comparisons: list[tuple[list[str], list[tuple], list[tuple]]],
) -> list[dict]:
    """Compare each current specification with its reference over the same activities, in one Java call."""
    expressions = load_expressions()
    jobs = []
    for index, (activities, current_specification, reference_specification) in enumerate(comparisons):
        characters = character_map(activities)
        jobs.append(
            {
                "id": str(index),
                "alphabet": "".join(characters.values()),
                "model": specification_expressions(current_specification, characters, expressions),
                "gold": specification_expressions(reference_specification, characters, expressions),
            }
        )
    if not jobs:
        return []
    checker_classes = compile_java()
    languages = run_java_behavior_comparison(checker_classes, jobs)
    return [languages[str(index)] for index in range(len(jobs))]
