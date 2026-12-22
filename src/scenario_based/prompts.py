"""Standing instructions and round prompts for the three scenario dialogue tasks."""
from __future__ import annotations
import json
from typing import TYPE_CHECKING
from src.utils.declare_constraints import TEMPLATES, UNARY, Constraint, meaning, written

if TYPE_CHECKING:
    from src.scenario_based.domain_expert import ExpertReviewInput

NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight",
                9: "nine", 10: "ten"}

def number_word(count: int) -> str:
    return NUMBER_WORDS.get(count, str(count))

def shown_constraint(constraint: Constraint) -> dict:
    return {"constraint": written(constraint), "meaning": meaning(constraint)}

def json_text(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)

def history_view(history: list[dict]) -> list[dict]:
    return [{key: item[key] for key in ("feedback_id", "round", "activities", "judgment", "explanation")}
            for item in history]

def analyst_context(brief_context: str, activities: list[str], specification: list[Constraint]) -> dict:
    return {
        "process_context": brief_context, "activities": activities,
        "current_specification": [shown_constraint(constraint) for constraint in specification],
    }

# Shared Process Analyst instructions
ANALYST_INSTRUCTIONS = """You are the process analyst repairing a partial DECLARE specification through dialogue with a domain expert.
You receive the current specification, activity names, brief process context, and any earlier scenario feedback. The domain expert knows the process. You do not have access to that knowledge except through feedback. Do not assume that familiar activity names establish domain requirements.
When selecting scenarios, use the scenario-generation tool. Do not invent or edit returned traces. Each trace represents a complete case, not a partial execution. Generated scenarios are permitted by the current specification; only the expert judges their acceptability for the domain.
Select {count} distinct scenarios per round when available. Seek informative differences rather than {count} similar short cases. Inspect which activities occur in the returned scenarios and which have not yet been shown to the expert. Request examples containing uncovered activities. Where useful, explore different orders, repetitions, or short cases that omit activities. Do not require every activity in every scenario. Activity coverage alone does not establish that the specification is correct.
For each generation request, give a short purpose describing the behavior to explore. Generation preferences select examples only; they do not become specification constraints. If a request returns too few examples, change the preferences within the remaining request budget. Do not change the specification to obtain more examples. Failure to return an example is not proof that the behavior is impossible. If fewer than {count} distinct scenarios are available when the budget is exhausted, report the shortfall.
After expert feedback, propose explicit constraint additions, removals or changes. Link each proposed change to the relevant feedback IDs and give a brief reason. Write the feedback IDs and the reason before the change itself. Do not introduce unrelated requirements. Preserve behavior that the expert accepted and address behavior the expert rejected. If feedback does not justify a change, leave the specification unchanged. Your proposals will be applied under simulated human acceptance, subject to mechanical input checks.
"""

PLANNER_DESCRIPTION = """For each generation request, you choose a planner. The generator builds each case as a plan in which every step has cost one. A case therefore costs its number of events, plus one for a closing step in some specifications. topk (Top-K) returns the cheapest cases that meet the request. topq (Top-Quality) returns cases that meet the request and whose cost is at most a bound times the cost of the cheapest such case. You set this bound, and it must be greater than 1. diverse (Diverse) returns cases that differ from each other, without regard to their cost."""

def analyst_instructions(scenarios_per_round: int) -> str:
    return ANALYST_INSTRUCTIONS.format(count=number_word(scenarios_per_round))

# Process Analyst: select scenarios
SELECTION_PROMPT = """Generate and select {count} new scenarios for the next expert review from the current specification. Scenarios already judged by the expert cannot be selected again. Use the expert's earlier feedback to decide which behavior is still worth showing, such as activities, orders or repetitions the expert has not yet seen under the current specification. In your answer, write the explanation for the selected set before the scenario IDs. Do not revise the specification in this step. You have at most {requests} generation requests.
"""

STRICTER_SELECTION = """Also go through the current specification rule by rule. A stricter template may fit the process better than a rule in the specification. For example, Precedence(A, B) allows B to occur again without a new A, while AlternatePrecedence(A, B) forbids that. Response(A, B) allows other activities between A and B, while ChainResponse(A, B) forbids that. Show cases that the current specification allows but a stricter form of one of its rules would forbid, so that the expert's judgment shows which form holds. Prefer rules whose stricter forms no shown case has separated yet. In the purpose of each such generation request, name the rule and the stricter form it tests.
"""

def selection_prompt(brief_context: str, activities: list[str], specification: list[Constraint],
                     judgment_history: list[dict], *, count: int, requests: int) -> str:
    task = SELECTION_PROMPT.format(count=count, requests=requests) + STRICTER_SELECTION
    seen_activities = {activity for item in judgment_history for activity in item["activities"]}
    return task + json_text({
        **analyst_context(brief_context, activities, specification),
        "all_feedback": history_view(judgment_history),
        "activities_never_shown_to_expert": [activity for activity in activities if activity not in seen_activities],
    })

# Domain Expert: judge scenarios
EXPERT_INSTRUCTIONS = """You are a domain expert for the process described below. A process analyst shows you example cases. Each case is a complete case from start to end, listed as activities in order.
For each case, decide whether it is acceptable or unacceptable for this process, using only your knowledge below. Write the explanation before you give the judgment. Give a short explanation tied to that case, saying what in the case is acceptable or what is wrong. Do not quote your knowledge. Do not list requirements that the shown cases do not touch. Judge every case you are shown exactly once.
Your knowledge separates requirements from descriptions of behavior that occurs. Reject a case only when it breaks a stated requirement. Descriptions of behavior that occurs show what is possible; they do not forbid other behavior. Anything the requirements do not forbid is acceptable. When you reject a case, name the requirement it breaks in your own words.
Read requirements literally. A requirement fixes an order only where it says so, for example with before, after, later, directly or first. When a requirement says that something must also occur, it may occur anywhere in the case unless an order is stated. One occurrence can satisfy a requirement for several other occurrences unless the requirement says that each one needs its own. Because each case is complete, check that everything a requirement says must follow has followed by the end of the case.
Your knowledge of the process:
"""

def expert_instructions(process_knowledge: str) -> str:
    return EXPERT_INSTRUCTIONS + process_knowledge

def expert_prompt(review: ExpertReviewInput) -> str:
    lines = (f"{case.scenario_id}: {' -> '.join(case.activities)}" for case in review.cases)
    return f"Process context: {review.brief_context}\n\nCases to judge:\n" + "\n".join(lines)

# Process Analyst: propose specification changes
REVISION_PART = """In this step you revise the specification after the latest expert feedback. You cannot generate scenarios in this step.
Write each edit as an addition, a removal or a change of one constraint, with a template from the list below and its activities. Link each edit to the feedback IDs that support it. Removals and changes must name a constraint that is in the current specification. When a constraint should become stricter or weaker on the same activities, use a change instead of an addition, so that the old form does not stay next to the new one. A change names the current constraint and the new template and activities, and is applied as the removal of the current constraint together with the addition of the new one. Edits that fail mechanical checks are rejected and reported to you in the next round.
Earlier judgments stay valid after a revision. You receive a list of earlier scenarios whose judgment the current specification contradicts: an acceptable scenario it now forbids, or an unacceptable scenario it still allows.
Also state whether you think the scenarios shown so far exemplify the behavior the expert needs to see, so that further rounds would add little. Give a short reason before you answer yes or no. Say yes only when you see no behavior left that is worth showing.
Templates and their meaning, with A and B standing for activities:
"""

COUNTEREXAMPLE_INSTRUCTIONS = """Some shown cases may be forbidden by the current specification. The input lists them. If the expert accepts such a case, the specification is too strict for it.
"""

STRICTER_REVISION = """Before you say the behavior is sufficiently shown, go through each rule in the current specification. Say yes only when, for each rule, some shown case separates it from its stricter forms, or when no stricter template applies to it. If the expert rejected a case that only a stricter form forbids, consider a change from the rule to that stricter form.
"""

def template_list() -> str:
    lines = []
    for name in TEMPLATES:
        example = (name, "A") if name in UNARY else (name, "A", "B")
        lines.append(f"{name}: {meaning(example)}")
    return "\n".join(lines)

def revision_instructions(scenarios_per_round: int) -> str:
    return (analyst_instructions(scenarios_per_round) + REVISION_PART + COUNTEREXAMPLE_INSTRUCTIONS
            + STRICTER_REVISION + template_list())

def revision_prompt(brief_context: str, activities: list[str], specification: list[Constraint], *,
                    judgment_history: list[dict], latest_feedback: list[dict], earlier_changes: list[dict],
                    contradictions: list[dict], forbidden_ids: set[str]) -> str:
    return json_text({
        **analyst_context(brief_context, activities, specification),
        "latest_feedback_ids": [item["feedback_id"] for item in latest_feedback],
        "all_feedback": history_view(judgment_history),
        "earlier_changes": earlier_changes,
        "earlier_judgments_contradicted_by_current_specification": contradictions,
        "latest_cases_forbidden_by_current_specification": [
            item["feedback_id"] for item in latest_feedback if item["scenario_id"] in forbidden_ids],
    })
