"""Build the system instructions and per-task user prompt for the reasoning agent."""

from __future__ import annotations
import hashlib
from dataclasses import dataclass
from src.event_log_based.reasoning import trace_rendering
from src.event_log_based.reasoning.domain_context import get_domain_context

# Whether to show evidence for each option. No run setting turns it on.
SHOW_OPTION_EVIDENCE = False

_SYSTEM_INSTRUCTIONS = """You are an expert process analyst auditing a declarative process specification.

You review one constraint that a declarative process miner found in an event log. A constraint is a rule over activity names.

This constraint is a near miss. It already holds for almost every trace that activates it{trace_clause}. These violations are the exception, not the norm. Your job is to judge what these few exceptions mean for the rule.

You are deciding what the process specification should say, not what the log happens to show. A specification states the behavior the process is meant to follow. Violations can be recording gaps, or real exceptions that the specification still would not sanction, and in both of those cases the rule stands as written.

Choose exactly one action.
Choose keep when the mined rule already states what the process is meant to require, and the violations are recording gaps, isolated cases, or exceptions the specification would not endorse. A single isolated violation is keep, not remove.
Choose relax when the process genuinely permits what the mined rule forbids, so one of the offered weaker forms states the intended rule better. Finding an explanation for the violations is not enough on its own{relax_clause}. Ask whether the weaker form is what the process is meant to require.
Choose stricter when the real rule is tighter than the mined one, so one of the offered stronger forms describes the process better. Judge this from what the stronger form claims and from how the process works.
When the supplied evidence supports one of the offered stronger forms, stricter takes priority over keep, even though the mined rule also holds. The support can be a sentence that states the stronger form or several sentences that together require it; in that case name those sentences in the rationale. Choose keep when the mined rule holds and none of the offered stronger forms is supported.
Choose remove only when the supplied documentation rules out the candidate and does not support an offered relaxation. Silence is not evidence for removal.
Choose one minimally supported constraint that captures the documented requirement without adding restrictions. Use the stated strength of the requirement, not every weaker form that follows from it. Clear chains of documented requirements may support an ordering relation. Do not upgrade an ordering rule solely because of a separate occurrence limit. If the text explicitly requires a fresh prerequisite or response between repetitions, retain that requirement. Do not offer several alternative answers.
Optional strengthening does not establish a mandatory requirement. If optional wording, missing evidence, or competing readings leave the intended rule undecided, choose keep as a provisional answer and set uncertain to true. Support for a weaker form alone does not establish permission to drop the stronger requirement. Do not force a relaxation when that permission is unresolved.
Always give one of these actions. Where the supplied evidence does not settle the intended rule, choose keep as a provisional answer and set uncertain to true. In that case say in the rationale that the rule is unresolved and name the missing information. Do not claim that the evidence confirms the rule or that the violations are noise. A stronger form that the supplied evidence supports still takes priority as stated above.

Judge this constraint in isolation. Every other rule in the domain context stays in force whatever you decide here, so ask only whether this constraint, read by itself, states what the process is meant to require.

{trace_paragraph}Begin the rationale by quoting the sentences in the domain context that govern the activities named in this constraint. Where the context holds no sentence about them, say so in those words and treat the context as silent on this rule.

Set uncertain to true when the evidence you were given does not settle which of the readings above states what the process is meant to require. The domain context may say nothing about the activities in this constraint, and being handed a document does not mean the document addresses this question, so check whether it does before you rely on it. Set it to false only where the evidence settles the rule.

When uncertain is true, write the rationale for the person who picks the decision up. Say what the observed behavior suggests about the rule, name the point the supplied evidence leaves open, and say what evidence would settle it. An uncertain recommendation that does not say what is missing gives that person nothing to act on.

When you choose relax, set chosen_relax_index to the index of the weaker option you pick. When you choose stricter, set chosen_stricter_index to the index of the stronger option you pick. Choose only from the offered options. For keep and remove, leave chosen_relax_index and chosen_stricter_index empty.

Write rationale before you choose action, and work through it in three steps. First, state what the violating traces show about the behavior, or state that no traces were given. Second, state what the domain context says about the activities in this constraint, or state that it is silent on them. Third, conclude which action follows and whether the evidence settles it. {measure_clause}"""

@dataclass(frozen=True)
class PromptSwitches:
    show_traces: bool = True
    show_measures: bool = False

def build_system_instructions(switches: PromptSwitches = PromptSwitches()) -> str:
    return _SYSTEM_INSTRUCTIONS.format(
        trace_clause=", and you are shown only the small set of traces that violate it" if switches.show_traces else "",
        relax_clause=", because a recording gap and a legitimate exception both leave a readable pattern in the traces" if switches.show_traces else "",
        trace_paragraph=("Read the violating traces as observed behavior only. Decide the action from what each option claims about the intended specification, treating whether an option would make these same traces conform as beside the point.\n\n"
                         if switches.show_traces else ""),
        measure_clause=("Figures are given for how often each rule holds. They say how well an option fits the log, but they cannot say whether the cases that break a rule are recording errors or real behavior, and that is what decides the action."
                        if switches.show_measures else "Do not ask for statistics, since none are provided."),
    )

def system_instructions_hash(switches: PromptSwitches = PromptSwitches()) -> str:
    return hashlib.sha256(build_system_instructions(switches).encode()).hexdigest()

def _domain_block(grounding: str) -> list[str]:
    """Return the domain block for prompt_injection, or nothing for the other groundings.

    The grounding methods must differ only in the domain knowledge itself. Any
    instruction on how to weigh the evidence belongs in build_system_instructions(),
    which every method gets, so a measured method effect is the knowledge and nothing else.
    """
    if grounding != "prompt_injection":
        return []
    return ["Domain context:\n" + get_domain_context()
            + "\n\nUse this domain knowledge to judge whether a violation is a "
              "legitimate exception in this process."]


def _option_lines(options: list[dict], case_activities: dict, broken_label: str,
                  max_events: int | None) -> list[str]:
    """Number each option and list the cases it would leave broken."""
    lines = []
    for index, option in enumerate(options):
        lines.append(f"[{index}] {option['text']}")
        if not SHOW_OPTION_EVIDENCE or "violating_trace_ids" not in option:
            continue          # option evidence is its own variable, tested separately
        ids = option["violating_trace_ids"]
        if not ids:
            lines.append("    No case breaks this option.")
            continue
        rendered = trace_rendering.render_traces(
            ids, case_activities=case_activities, max_traces=3, max_events=max_events)
        lines.append(f"    {broken_label}")
        lines += ["    " + line for line in rendered.splitlines()]
    return lines


def _action_block(prompt: dict, case_activities: dict, max_events: int | None = None) -> list[str]:
    actions = prompt["available_actions"]
    relax_options = prompt["relax_options"]
    stricter_options = prompt.get("stricter_options", [])
    relax_available = "relax" in actions and bool(relax_options)
    stricter_available = "stricter" in actions and bool(stricter_options)

    parts = ["Available actions: " + ", ".join(actions)]
    if relax_available:
        lines = _option_lines(relax_options, case_activities,
                              "Cases this option would still leave broken:", max_events)
        parts.append("Relax options:\n" + "\n".join(lines))
    if stricter_available:
        lines = _option_lines(stricter_options, case_activities,
                              "Cases this option would break:", max_events)
        parts.append("Stricter options:\n" + "\n".join(lines))

    return_line = "Return your decision as action (" + ", ".join(actions) + ")"
    index_hints = []
    if relax_available:
        index_hints.append("chosen_relax_index when relaxing")
    if stricter_available:
        index_hints.append("chosen_stricter_index when strictening")
    index_hints.append("uncertain (true when the evidence does not settle the rule)")
    return_line += ", " + " and ".join(index_hints)
    return_line += ", and a rationale."
    parts.append(return_line)
    return parts


def _percent(value) -> str:
    return "unknown" if value is None else f"{value * 100:.1f}%"


def _measure_block(task: dict, show_measures: bool) -> list[str]:
    """Describe how often the rule and each option hold, in plain terms."""
    if not show_measures:
        return []
    evaluation = task["evaluation"]
    lines = ["How often each rule holds, over the cases that trigger it.",
             f"  the mined rule: {_percent(evaluation.get('unit_confidence'))}"]
    for label, key, options in (("weaker", "relax_confidences", task["prompt"]["relax_options"]),
                                ("stronger", "stricter_confidences", task["prompt"]["stricter_options"])):
        measured = {entry["template"]: entry.get("tr_confidence")
                    for entry in evaluation.get(key, [])}
        for index, option in enumerate(options):
            lines.append(f"  {label} option [{index}]: "
                         f"{_percent(measured.get(option['template']))}")
    return ["\n".join(lines)]


def _finish(parts: list[str], show_measures: bool) -> str:
    """Join the prompt parts, keeping measures out unless they are switched on."""
    text = "\n\n".join(parts)
    if not show_measures:
        assert "confidence" not in text.lower(), "confidence leaked into prompt"
    return text


def build_user_prompt(task: dict, case_activities: dict, grounding: str,
                      max_traces: int | None = None,
                      max_events: int | None = None,
                      switches: PromptSwitches = PromptSwitches()) -> str:
    """Assemble the constraint, rendered violating traces, numbered relax options, and (for prompt_injection) the domain block."""
    prompt = task["prompt"]
    parts = _domain_block(grounding)
    parts.append("Constraint:\n" + prompt["constraint_text"])

    if switches.show_traces:
        rendered = trace_rendering.render_traces(
            prompt["violating_trace_ids"],
            case_activities=case_activities,
            max_traces=max_traces,
            max_events=max_events,
        )
        parts.append("Cases the constraint breaks on (each line is one case, "
                     "activities in order):\n" + rendered)
    parts.extend(_action_block(prompt, case_activities, max_events=max_events))
    parts.extend(_measure_block(task, switches.show_measures))
    return _finish(parts, switches.show_measures)
