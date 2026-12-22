"""Resolve violating trace IDs to compact event-sequence blocks."""

from __future__ import annotations
import logging
from typing import Any
from src.event_log_based.discovery.find_violating_traces import get_case_id

logger = logging.getLogger(__name__)


def build_case_activities(log: Any) -> dict[str, list[str]]:
    """Map each case id to its ordered activity names."""
    return {get_case_id(trace, i): [event["concept:name"] for event in trace]
            for i, trace in enumerate(log)}


def _truncate(activities: list[str], max_events: int | None) -> tuple[list[str], bool]:
    """Return the activity list capped to max_events and whether it was cut."""
    if max_events is not None and len(activities) > max_events:
        return activities[:max_events], True
    return activities, False


def render_traces(
    trace_ids: list[str],
    case_activities: dict[str, list[str]],
    max_traces: int | None = None,
    max_events: int | None = None,
) -> str:
    """Render violating traces as one line per distinct variant, grouping identical variants with a count and skipping missing ids."""
    if not trace_ids:
        return "(no violating traces)"

    # Group identical variants in first-seen order; skip missing ids.
    order: list[tuple[str, ...]] = []
    counts: dict[tuple[str, ...], int] = {}
    truncated_any = False
    missing = 0
    for trace_id in trace_ids:
        activities = case_activities.get(trace_id)
        if activities is None:
            missing += 1
            continue
        shown, cut = _truncate(activities, max_events)
        truncated_any = truncated_any or cut
        variant = tuple(shown) + (("...",) if cut else ())
        if variant not in counts:
            counts[variant] = 0
            order.append(variant)
        counts[variant] += 1

    if missing:
        logger.warning("render_traces skipped %d missing trace id(s)", missing)

    if not order:
        return "(no violating traces)"

    dropped_variants = 0
    if max_traces is not None and len(order) > max_traces:
        dropped_variants = len(order) - max_traces
        order = order[:max_traces]

    lines = []
    for variant in order:
        count = counts[variant]
        prefix = f"{count}x " if count > 1 else ""
        lines.append(f"{prefix}<{', '.join(variant)}>")

    if truncated_any:
        logger.info("render_traces truncated traces at max_events=%s", max_events)
    if dropped_variants:
        lines.append(f"(+{dropped_variants} more distinct variant(s) not shown)")

    return "\n".join(lines)
