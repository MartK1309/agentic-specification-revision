"""Run the scenario dialogue and score the revisions offline."""

from __future__ import annotations
import random
import time
from functools import partial
from pathlib import Path
from src.scenario_based.config import ScenarioDialogueConfig
from src.scenario_based.counterexamples import CounterexampleTracker
from src.scenario_based.dataset import DialogueProcess
from src.scenario_based.domain_expert import (
    DomainExpert,
    ExpertAnswer,
    ExpertReviewInput,
)
from src.scenario_based.process_analyst import ProcessAnalyst, Revision
from src.scenario_based.prompts import revision_prompt, selection_prompt
from src.scenario_based.run_recorder import RunRecorder, start_run
from src.scenario_based.scenario_registry import ScenarioRegistry
from src.scenario_based.specification_checks import (
    apply_changes,
    find_contradicted_judgments,
    specification_automaton,
)
from src.utils.declare_constraints import Constraint

async def run_dialogue(config: ScenarioDialogueConfig, process: DialogueProcess) -> Path:
    """Revise the specification until the stopping conditions or a limit are met and return the run folder."""
    run_recorder = start_run(config, process)
    run_folder = run_recorder.output
    brief_context, activities = process.brief_context, process.activities
    specification = list(process.starting_specification)
    process_analyst = ProcessAnalyst(config, activities, config.scenarios_per_round, config.generation_requests)
    domain_expert = DomainExpert(config, process_knowledge=process.documentation)
    counterexample_tracker = CounterexampleTracker(activities)
    judgment_history: list[dict] = []
    edit_log: list[dict] = []
    specification_versions = [specification]
    stop_reason = "maximum_rounds"
    start_time = time.monotonic()

    try:
        selection_folder = run_folder / "initial_selection"
        selection_folder.mkdir()
        for round_number in range(1, config.maximum_rounds + 1):
            analyst_selected_cases = await select_scenarios(
                selection_folder, run_recorder, process_analyst, brief_context, specification, judgment_history)

            round_folder = run_folder / f"round_{round_number:02d}"
            round_folder.mkdir()
            round_feedback, counterexample_ids = await judge_scenarios(
                round_folder, round_number, run_recorder, domain_expert, brief_context, specification,
                analyst_selected_cases, counterexample_tracker, process_analyst.scenario_registry)
            judgment_history.extend(round_feedback)

            contradictions_before_revision = find_contradicted_judgments(judgment_history, specification, activities)
            prompt = revision_prompt(
                brief_context, activities, specification, judgment_history=judgment_history,
                latest_feedback=round_feedback, earlier_changes=edit_log,
                contradictions=contradictions_before_revision, forbidden_ids=counterexample_ids)
            proposed_revision = await run_recorder.run_or_replay_step(
                round_folder, "revision", Revision, process_analyst.revision_instructions, prompt,
                partial(process_analyst.revise, prompt))

            known_feedback_ids = {feedback["feedback_id"] for feedback in judgment_history}
            specification, accepted_changes, rejected_changes = apply_changes(
                specification, activities, proposed_revision, known_feedback_ids)
            edit_log += [{"round": round_number, **change, "status": "applied"} for change in accepted_changes]
            edit_log += [{"round": round_number, **change, "status": "rejected"} for change in rejected_changes]
            specification_versions.append(specification)

            contradictions_after_revision = find_contradicted_judgments(judgment_history, specification, activities)
            pending_counterexamples, constraints_exceeding_generation_limit = (
                counterexample_tracker.find_counterexamples_for_review(specification))
            run_recorder.save_round(
                round_folder, proposed_revision, accepted_changes, rejected_changes, specification,
                contradictions_after_revision, pending_counterexamples, constraints_exceeding_generation_limit)

            if (not contradictions_after_revision
                    and proposed_revision.behavior_sufficiently_shown
                    and not pending_counterexamples
                    and not constraints_exceeding_generation_limit):
                stop_reason = "all_judgments_agree_all_rules_tested_and_analyst_sufficient"
                break
            # Replay expects each selection beside the revision it uses.
            selection_folder = round_folder
    except Exception as error:
        stop_reason = run_recorder.save_error(error)

    run_recorder.save_results(process, specification_versions, judgment_history, edit_log, counterexample_tracker.test_log)
    run_recorder.save_summary(judgment_history, stop_reason, start_time)
    return run_folder

async def select_scenarios(selection_folder: Path, run_recorder: RunRecorder, process_analyst: ProcessAnalyst,
                           brief_context: str, specification: list[Constraint], judgment_history: list[dict]) -> list[dict]:
    """Return the analyst's selected cases and mark their IDs as shown so they cannot be selected again."""
    prompt = selection_prompt(brief_context, process_analyst.activities, specification, judgment_history,
                              count=process_analyst.scenarios_per_round, requests=process_analyst.generation_request_limit)
    selection = await run_recorder.run_or_replay_step(
        selection_folder, "selection", process_analyst.selection_type, process_analyst.selection_instructions, prompt,
        partial(process_analyst.select, prompt, specification), selecting_analyst=process_analyst)
    selected_scenario_ids = selection.scenario_ids
    scenario_registry = process_analyst.scenario_registry
    selected_cases = [scenario_registry.case(scenario_id) for scenario_id in selected_scenario_ids]
    scenario_registry.mark_shown(selected_scenario_ids)
    return selected_cases

async def judge_scenarios(
    round_folder: Path, round_number: int, run_recorder: RunRecorder, domain_expert: DomainExpert,
    brief_context: str, specification: list[Constraint], analyst_selected_cases: list[dict],
    counterexample_tracker: CounterexampleTracker, scenario_registry: ScenarioRegistry,
) -> tuple[list[dict], set[str]]:
    """Shuffle selected cases with counterexamples and return the expert's feedback and the counterexample IDs."""
    pre_revision_automaton = specification_automaton(specification, counterexample_tracker.activities)
    if not all(pre_revision_automaton.accepts(case["activities"]) for case in analyst_selected_cases):
        raise RuntimeError("A shown scenario is forbidden by the specification it came from")
    counterexamples = counterexample_tracker.prepare_counterexamples(round_number, specification, scenario_registry)
    counterexample_ids = {case["id"] for case in counterexamples}
    scenario_registry.mark_shown(counterexample_ids)
    cases_to_show = analyst_selected_cases + counterexamples
    random.Random(round_number).shuffle(cases_to_show)
    run_recorder.save_shown_scenarios(
        round_folder, specification, pre_revision_automaton, cases_to_show, counterexample_ids)

    expert_review_input = ExpertReviewInput.from_scenarios(brief_context, cases_to_show)
    expert_answer = await run_recorder.run_or_replay_step(
        round_folder, "expert", ExpertAnswer, domain_expert.instructions, expert_review_input.prompt,
        partial(domain_expert.judge, expert_review_input))
    return expert_answer.feedback(round_number, cases_to_show), counterexample_ids
