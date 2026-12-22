"""Per-trace fulfillment metrics and violating-trace extraction."""

from __future__ import annotations
import warnings
from contextlib import contextmanager
from typing import Any
from Declare4Py.D4PyEventLog import D4PyEventLog
from Declare4Py.ProcessMiningTasks.ConformanceChecking.MPDeclareAnalyzer import (
    MPDeclareAnalyzer,
)
from Declare4Py.ProcessModels.DeclareModel import DeclareModel
from Declare4Py.Utils.Declare.TraceStates import TraceState

_BINARY_TEMPLATES = {
    "Responded Existence", "Response", "Alternate Response", "Chain Response",
    "Precedence", "Alternate Precedence", "Chain Precedence",
    "Not Responded Existence", "Not Response", "Not Chain Response",
    "Not Precedence", "Not Chain Precedence",
}

# Max violating traces returned per constraint (configurable via cap parameter)
DEFAULT_VIOLATING_CAP = 50

# MINERful cardinality names → declare4py model-string prefix
# e.g. Absence2[A] means "Absence with n=2" = at most 1 occurrence
_CARDINALITY_PREFIX: dict[str, str] = {
    "AtMost1": "Absence2",
    "AtMost2": "Absence3",
    "AtMost3": "Absence4",
    # declare4py spells "at least n" as Existence<n>; bare AtLeast2 parses to nothing.
    "AtLeast2": "Existence2",
    "AtLeast3": "Existence3",
}


def _template_line(constraint: dict) -> str | None:
    """Return the declare4py model-string line for constraint, or None if unmeasurable."""
    template = constraint["template"]
    activation = constraint.get("activation")
    target = constraint.get("target")

    if template in _CARDINALITY_PREFIX:
        prefix = _CARDINALITY_PREFIX[template]
        return f"{prefix}[{activation}] | |"

    if template in _BINARY_TEMPLATES:
        return f"{template}[{activation}, {target}] | | |"

    # Fallback for known unary templates.
    if activation and not target:
        return f"{template}[{activation}] | |"

    return None


def _build_model_string(constraints: list[dict]) -> tuple[str, list[int]]:
    """Render a minimal declare4py model string for the given constraints.

    Returns
    -------
    model_str:
        The model string to parse.
    valid_indices:
        Indices into *constraints* of those that produced a model line.
        Unmeasurable constraints are excluded.
    """
    activities: set[str] = set()
    lines: list[str] = []
    valid_indices: list[int] = []

    for index, constraint in enumerate(constraints):
        line = _template_line(constraint)
        if line is None:
            continue
        activation = constraint.get("activation")
        target = constraint.get("target")
        if activation:
            activities.add(activation)
        if target:
            activities.add(target)
        lines.append(line)
        valid_indices.append(index)

    activity_lines = [f"activity {activity}" for activity in sorted(activities)]
    return "\n".join(activity_lines + lines) + "\n", valid_indices


@contextmanager
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def get_case_id(trace, index: int) -> str:
    """Return the case id attribute of a trace, or index if the trace has none."""
    attrs = getattr(trace, "attributes", {})
    return str(attrs.get("concept:name", index))


def per_trace_states(log: Any, constraints: list[dict]) -> dict:
    """Return MPDeclareAnalyzer browser results aligned to *constraints*.

    Parameters
    ----------
    log:
        pm4py EventLog.
    constraints:
        List of constraint records (template, activation, target).

    Returns
    -------
    dict with keys:
        ``results``: list of per-trace checker result lists aligned to
                     ``valid_indices`` (outer = trace, inner = valid constraint)
        ``case_ids``: list of case id strings, aligned with results
        ``valid_indices``: indices into *constraints* that were measured
    """
    if not constraints:
        return {"results": [], "case_ids": [], "valid_indices": []}

    model_str, valid_indices = _build_model_string(constraints)
    if not valid_indices:
        return {"results": [], "case_ids": [], "valid_indices": []}

    model = DeclareModel()
    with _quiet():
        model.parse_from_string(model_str)

    declare4py_log = D4PyEventLog(log=log)
    analyzer = MPDeclareAnalyzer(log=declare4py_log, declare_model=model, consider_vacuity=True)

    with _quiet():
        browser = analyzer.run()

    case_ids = [get_case_id(log[index], index) for index in range(len(log))]
    return {
        "results": browser.model_check_res,
        "case_ids": case_ids,
        "valid_indices": valid_indices,
    }


def per_trace_outcomes(results: list) -> list[tuple[int, bool, bool]]:
    """Return (trace_index, activated, satisfied) for each measured trace."""
    outcomes = []
    for trace_idx, trace_results in enumerate(results):
        if not trace_results:
            continue
        checker_res = trace_results[0]
        activations = checker_res.num_activations
        activated = (activations is None) or (activations > 0)
        outcomes.append((trace_idx, activated, checker_res.state == TraceState.SATISFIED))
    return outcomes


def violating_trace_ids(
    log: Any,
    constraint: dict,
    cap: int = DEFAULT_VIOLATING_CAP,
) -> list[str]:
    """Return case IDs of traces that activate but do not fulfill *constraint*.

    Parameters
    ----------
    log:
        pm4py EventLog.
    constraint:
        Single constraint record (template, activation, target).
    cap:
        Maximum number of IDs returned.  Truncation is applied after
        collecting all violating traces, so the cap is deterministic.

    Returns
    -------
    List of case ID strings, capped to *cap*.
    """
    state = per_trace_states(log, [constraint])
    if not state["valid_indices"]:
        return []

    case_ids = state["case_ids"]
    violating = [
        case_ids[trace_idx]
        for trace_idx, activated, satisfied in per_trace_outcomes(state["results"])
        if activated and not satisfied
    ]
    return violating[:cap]
