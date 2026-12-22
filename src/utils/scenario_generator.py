"""Run the external scenario generator (a Docker image) and read the scenarios it returns."""

from __future__ import annotations
import json
import math
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Literal
from xml.etree import ElementTree

SCENARIO_GENERATOR_REVISION = "452ac0a"
SCENARIO_GENERATOR_IMAGE = f"scenario-gen:{SCENARIO_GENERATOR_REVISION}"
SCENARIO_GENERATOR_TIMEOUT = 1800
SCENARIO_GENERATOR_CONTEXT_ENV = "SCENARIO_GENERATOR_DOCKER_CONTEXT"
MODEL_FILE = "model.json"

# 2 GB is the measured size the largest route-local problem needed; tmpfs keeps its PDDL
# out of the image layer and the output mount.
TMPFS_MOUNT = "type=tmpfs,destination=/app/pddl_output,tmpfs-size=2g"
MODEL_MOUNT_TARGET = "/app/model"
OUTPUT_MOUNT_TARGET = "/app/outputs"

# The generator drops an Absence on any activity that carries another rule, so the wrapper rewrites
# every rule on such an activity into what it means once that activity can never occur.
VACUOUS_WHEN_ABSENT = {"notresponse", "notprecedence", "notchainresponse", "notcoexistence", "atmost1"}
RESPONSE_FAMILY = {"response", "alternateresponse", "chainresponse", "respondedexistence"}
PRECEDENCE_FAMILY = {"precedence", "alternateprecedence", "chainprecedence"}
NEEDS_EVERY_ACTIVITY = {"existence", "init", "end", "prefix", "suffix", "pattern", "patterngap"}
# The generator's plan reader (extract_plans.py) only reads names of this shape back from a plan, so
# any other name loses every scenario without an error.
PLAN_NAME = re.compile(r"[a-z]+(?:_[a-z]+)*")
# Final states of each automaton in builders.py, read from the stock code. The generator writes one finish
# action per combination of final states, so its input size is the product over all rules.
FINAL_STATES = {"atmost1": 2, "atmost2": 3, "atmost3": 4, "precedence": 2, "succession": 2, "notresponse": 2,
                "notprecedence": 2, "notsuccession": 2, "alternateprecedence": 2, "chainprecedence": 2,
                "notchainresponse": 2, "notchainprecedence": 2, "notchainsuccession": 2, "exclusivechoice": 2,
                "respondedexistence": 2, "br_respondedexistence": 2, "coexistence": 2, "notcoexistence": 3,
                "notresponded_existence": 3}
# Measured on the stock image: 49,152 finish actions take 75 s with topk and 90 s with diverse, and
# 2^16 takes 139 s, so the limit sits at the largest size that still finishes in a few minutes.
FINISH_ACTION_LIMIT = 2 ** 16

class ModelTooLarge(ValueError):
    """The generator would write more finish actions than FINISH_ACTION_LIMIT for this model."""

@dataclass(frozen=True)
class ScenarioMethod:
    """How the generator's planner picks plans (third_party/scenario_generator/tool.py).

    topk returns the plan_count cheapest plans, topq every plan within bound times the cheapest
    cost (at most plan_count), and diverse plan_count plans that differ from each other."""
    planner: Literal["topk", "topq", "diverse"] = "topk"
    plan_count: int = 10
    bound: float | None = None

    def __post_init__(self):
        if self.planner not in ("topk", "topq", "diverse"):
            raise ValueError(f"unknown planner {self.planner!r}")
        if self.plan_count < 1:
            raise ValueError("plan_count must be at least 1")
        if (self.planner == "topq") != (self.bound is not None):
            raise ValueError("a bound is required for topq and only for topq")
        if self.bound is not None and self.bound <= 1:
            raise ValueError("the topq bound must be greater than 1")

    def arguments(self) -> list[str]:
        bound = ["--bound", str(self.bound)] if self.bound is not None else []
        return [self.planner, "-n", str(self.plan_count), *bound]

@dataclass(frozen=True)
class Preference:
    """A requirement every returned case must meet, added to the model the generator reads (README.md).

    prefix: the case starts with the activities in order. suffix: it ends with them. pattern: they occur
    next to each other in order. patterngap: they occur in order, other activities may come between.
    minlen: the case has at least values[0] events.

    The planner treats each preference as a rule, so preferences that cannot hold together return no case
    (pattern [approve] and pattern [reject] under ExclusiveChoice(approve, reject)). Measured on every
    pattern of one to three activities over three activities, cases up to length 6: prefix, patterngap and
    one-activity pattern accept exactly the cases they describe. suffix, and pattern with two or more
    activities, miss some cases they describe, such as suffix [c] on c c and pattern [a, b] on a a b. They
    never accept a case they do not describe, so returned cases are right, but some fitting ones never come
    back."""
    template: Literal["prefix", "suffix", "pattern", "patterngap", "minlen"]
    values: tuple[str, ...]

    def __post_init__(self):
        if self.template not in ("prefix", "suffix", "pattern", "patterngap", "minlen"):
            raise ValueError(f"unknown preference {self.template!r}")
        if self.template == "minlen":
            if len(self.values) != 1 or not self.values[0].isdigit() or int(self.values[0]) < 1:
                raise ValueError("minlen takes one positive whole number")
        elif not self.values:
            raise ValueError(f"{self.template} needs at least one activity")

    def constraint(self) -> dict:
        return {"template": self.template, "parameters": [list(self.values)]}

def docker_prefix() -> list[str]:
    """Use Docker's active context unless the environment selects another one."""
    context = os.environ.get(SCENARIO_GENERATOR_CONTEXT_ENV)
    return ["docker", "--context", context] if context else ["docker"]

def scenario_activity_name(activity: str) -> str:
    """What ScenarioGeneration's parser.normalize_name turns an activity name into."""
    return re.sub(r"[^a-z0-9_]", "", activity.strip().lower().replace(" ", "_"))

def rule_names(rule: dict) -> list[str]:
    return [name for group in rule["parameters"] for name in group]

def keep_absence(constraints: list[dict]) -> list[dict] | None:
    """Rewrite rules on activities that can never occur so the generator keeps every Absence.

    Returns None when the rules leave no case at all.
    """
    absent = {scenario_activity_name(rule_names(rule)[0])
              for rule in constraints if rule["template"] == "absence"}
    while True:
        kept, newly_absent = [], {}
        for rule in constraints:
            key, names = rule["template"], rule_names(rule)
            hit = [scenario_activity_name(name) in absent for name in names]
            if key in ("absence", "minlen") or not any(hit):
                kept.append(rule)
            elif key in VACUOUS_WHEN_ABSENT:
                continue
            elif key in NEEDS_EVERY_ACTIVITY:
                return None
            elif key in RESPONSE_FAMILY:
                if not hit[0]:
                    newly_absent[scenario_activity_name(names[0])] = names[0]
            elif key in PRECEDENCE_FAMILY:
                if hit[0] and not hit[1]:
                    newly_absent[scenario_activity_name(names[1])] = names[1]
            elif key == "choice":
                others = [name for name, gone in zip(names, hit) if not gone]
                if not others:
                    return None
                kept.append({"template": "existence", "parameters": [[others[0]]]})
            else:
                raise ValueError(f"cannot keep an Absence through a {key} rule on {names}")
        if not newly_absent:
            return kept
        kept += [{"template": "absence", "parameters": [[name]]} for name in newly_absent.values()]
        absent |= set(newly_absent)
        constraints = kept

def finish_actions(constraints: list[dict]) -> int:
    """How many finish actions the stock generator writes for these rules."""
    return math.prod(FINAL_STATES.get(rule["template"], 1) for rule in constraints)

def check_finish_action_limit(count: int) -> None:
    if count > FINISH_ACTION_LIMIT:
        raise ModelTooLarge(f"the generator would write {count:,} finish actions, above the limit of "
                            f"{FINISH_ACTION_LIMIT:,}")

def validate_activity_names(model: dict) -> None:
    """Check that the plan reader can recover activity names from tasks and constraint parameters."""
    names = list(model.get("tasks", []))
    for constraint in model.get("constraints", []):
        if constraint["template"] != "minlen":  # minlen takes a number, not an activity name.
            names.extend(rule_names(constraint))
    for name in names:
        normalized = scenario_activity_name(name)
        if not PLAN_NAME.fullmatch(normalized):
            raise ValueError(f"activity {name!r} becomes {normalized!r}, which the "
                             "generator cannot read back from a plan; rename it without digits")

def prepare_generator_model(model: dict) -> dict | None:
    """The model the generator should see, or None when the rules leave no case at all."""
    validate_activity_names(model)
    constraints = keep_absence(model.get("constraints", []))
    if constraints is None:
        return None
    return {**model, "constraints": constraints}

def run_scenario_generator(model: dict, output_dir: str, method: ScenarioMethod,
                           preferences: tuple[Preference, ...] = (),
                           timeout: int = SCENARIO_GENERATOR_TIMEOUT, *, wrapper_file: str | None = None) -> str:
    """Run the stock scenario generator on *model*, with *preferences* added, and return the path to its XES output.

    No XES file at the returned path means no trace was returned; it does not prove that no trace fits.
    """
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"output_{method.planner}.xes")
    if os.path.exists(output_path):
        os.remove(output_path)
    tasks = model.get("tasks", [])
    for preference in preferences:
        unknown = [name for name in preference.values if preference.template != "minlen" and name not in tasks]
        if unknown:
            raise ValueError(f"preference {preference.template} names activities outside the model: {unknown}")
    model = {**model, "constraints": model.get("constraints", []) + [p.constraint() for p in preferences]}
    generator_model = prepare_generator_model(model)
    if generator_model is None:
        return output_path
    check_finish_action_limit(finish_actions(generator_model["constraints"]))
    with open(os.path.join(output_dir, MODEL_FILE), "w", encoding="utf-8") as handle:
        json.dump(generator_model, handle, indent=2)
    absolute_output = os.path.abspath(output_dir)
    command = [*docker_prefix(), "run", "--rm",
               "--mount", f"type=bind,source={absolute_output},destination={MODEL_MOUNT_TARGET},readonly",
               "--mount", f"type=bind,source={absolute_output},destination={OUTPUT_MOUNT_TARGET}",
               "--mount", TMPFS_MOUNT]
    if wrapper_file:
        command.extend(["--entrypoint", "python", SCENARIO_GENERATOR_IMAGE, f"{MODEL_MOUNT_TARGET}/{wrapper_file}"])
    else:
        command.append(SCENARIO_GENERATOR_IMAGE)
    command.extend([f"{MODEL_MOUNT_TARGET}/{MODEL_FILE}", *method.arguments()])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as expired:
        raise RuntimeError(f"scenario generator timed out after {timeout}s: {command}") from expired
    if result.returncode != 0:
        raise RuntimeError(
            f"scenario generator exited with code {result.returncode}.\n"
            f"stderr: {(result.stderr or '')[-2000:]}")
    return output_path

def parse_traces(xes_path: str) -> list[list[str]]:
    """Read the generator's XES as one activity-name list per scenario, in snake_case."""
    root = ElementTree.parse(xes_path).getroot()
    traces = []
    for trace in root.findall("{*}trace"):
        events = [attribute.get("value") for event in trace.findall("{*}event")
                  for attribute in event.findall("{*}string")
                  if attribute.get("key") == "concept:name"]
        if events:
            traces.append(events)
    return traces

def map_to_tasks(traces: list[list[str]], tasks: list[str]) -> list[list[str]]:
    """Map scenario generator snake_case names back to the model's exact task names."""
    lookup: dict[str, str] = {}
    for task in tasks:
        name = scenario_activity_name(task)
        if name in lookup and lookup[name] != task:
            raise ValueError(f"scenario generator names collide: {lookup[name]!r} and {task!r}")
        lookup[name] = task
    mapped = []
    for trace in traces:
        unknown = sorted({name for name in trace if name not in lookup})
        if unknown:
            raise ValueError(f"scenario generator returned activities outside the model: {unknown}")
        mapped.append([lookup[name] for name in trace])
    return mapped

def read_generated_traces(path: str, activities: list[str]) -> list[list[str]]:
    """Read traces using the original activity names, or return an empty list if there is no XES file."""
    if not os.path.exists(path):
        return []
    return map_to_tasks(parse_traces(path), activities)

def generate_traces(model: dict, method: ScenarioMethod, preferences: tuple[Preference, ...], *,
                    timeout: int) -> list[list[str]]:
    """Generate traces in a temporary folder and return them with the model's activity names."""
    with tempfile.TemporaryDirectory(prefix="scenario-dialogue-") as folder:
        path = run_scenario_generator(model, folder, method, preferences, timeout=timeout)
        return read_generated_traces(path, model["tasks"])
