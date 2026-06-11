"""Shared gauge / sparkline / category render helpers.

Extracted verbatim from :mod:`app.web.dashboard_view` so both the
single-file dashboard view and the multi-file series view
(:mod:`app.web.dashboard_series_view`) build their sparkline polyline
``points`` strings, gauge arc paths, tier labels, and category groupings
through one identical code path. The bodies and constant values here are
byte-for-byte the originals — this is a pure move, not a rewrite, so the
single-file dashboard renders exactly as before.

The pair-panel helpers below the original block turn one
:class:`~app.contracts.series_comparison.SnapshotPairAnalysis` into a
template-ready dict for the series view's per-pair drill-down panel:
comparator receipts (relationship adds / deletes / matched field
deltas, matched-task field deltas), the task-delta rollup, the signed
calendar-day finish slip, and the manipulation-summary block. Values
render verbatim per BUILD-PLAN §2.16 — duration / slack fields carry a
``min`` unit suffix derived from the field name, datetimes render as
dates, and no working-day conversion happens here (the render layer has
no calendar to convert with).

CUI posture: these helpers operate only on the already-built
(non-CUI) :class:`DashboardMetrics` / :class:`Sparkline` /
:class:`SnapshotPairAnalysis` shapes and never touch schedule bytes or
the filesystem (``cui-compliance-constraints §2a``).
"""

from __future__ import annotations

import math
from datetime import datetime

from app.contracts.dashboard_metrics import DashboardMetrics, Sparkline
from app.contracts.manipulation_scoring import ManipulationScoringSummary
from app.contracts.series_comparison import SnapshotPairAnalysis
from app.engine.delta import (
    ComparatorResult,
    FieldDelta,
    RelationshipPresence,
    TaskPresence,
)

_SPARKLINE_VIEWBOX_WIDTH: float = 200.0
_SPARKLINE_VIEWBOX_HEIGHT: float = 40.0
_SPARKLINE_PADDING: float = 2.0

_GAUGE_CENTER_X: float = 100.0
_GAUGE_CENTER_Y: float = 100.0
_GAUGE_RADIUS: float = 80.0
_GAUGE_BG_PATH: str = (
    f"M {_GAUGE_CENTER_X - _GAUGE_RADIUS:.0f},{_GAUGE_CENTER_Y:.0f} "
    f"A {_GAUGE_RADIUS:.0f},{_GAUGE_RADIUS:.0f} 0 0 1 "
    f"{_GAUGE_CENTER_X + _GAUGE_RADIUS:.0f},{_GAUGE_CENTER_Y:.0f}"
)


def _gauge_foreground_path(score: int) -> str:
    """Return an SVG ``d`` attribute drawing the gauge foreground arc.

    The half-circle background goes from angle pi (left) clockwise to
    angle 0 (right). The foreground sweeps the same start and stops at
    an angle proportional to the score in [0, 100]. A score of 0 yields
    an empty path so no foreground draws; a score of 100 yields the
    full half-circle.
    """
    if score <= 0:
        return ""
    fraction = min(score, 100) / 100.0
    end_angle = math.pi * (1.0 - fraction)
    end_x = _GAUGE_CENTER_X + _GAUGE_RADIUS * math.cos(end_angle)
    end_y = _GAUGE_CENTER_Y - _GAUGE_RADIUS * math.sin(end_angle)
    start_x = _GAUGE_CENTER_X - _GAUGE_RADIUS
    start_y = _GAUGE_CENTER_Y
    return (
        f"M {start_x:.2f},{start_y:.2f} "
        f"A {_GAUGE_RADIUS:.2f},{_GAUGE_RADIUS:.2f} 0 0 1 "
        f"{end_x:.2f},{end_y:.2f}"
    )


def _sparkline_points_string(sparkline: Sparkline) -> str:
    """Render a Sparkline.points tuple as an SVG ``points=`` value.

    Normalises the value range into the configured viewBox while
    preserving the relative shape of the trend. A flat series renders
    as a flat line at the vertical mid-point of the viewBox.
    """
    points = sparkline.points
    n = len(points)
    width = _SPARKLINE_VIEWBOX_WIDTH - 2 * _SPARKLINE_PADDING
    height = _SPARKLINE_VIEWBOX_HEIGHT - 2 * _SPARKLINE_PADDING
    lo = min(points)
    hi = max(points)
    span = hi - lo
    rendered: list[str] = []
    for i, value in enumerate(points):
        x = _SPARKLINE_PADDING + (i / (n - 1)) * width
        if span == 0:
            y = _SPARKLINE_PADDING + height / 2.0
        else:
            normalised = (value - lo) / span
            y = _SPARKLINE_PADDING + (1.0 - normalised) * height
        rendered.append(f"{x:.2f},{y:.2f}")
    return " ".join(rendered)


def _tier_label(tier: str) -> str:
    """Title-case the tier value for the badge text label."""
    if tier == "healthy":
        return "Healthy"
    if tier == "at_risk":
        return "At Risk"
    if tier == "critical":
        return "Critical"
    return tier


_CATEGORY_TITLES: dict[str, str] = {
    "dcma_14_point": "DCMA 14-point quality metrics",
    "critical_path": "Critical path",
    "float_distribution": "Float distribution",
    "manipulation_indicators": "Manipulation indicators",
}


def _group_cards_by_category(
    metrics: DashboardMetrics,
) -> list[tuple[str, str, list]]:
    """Partition cards into ordered (slug, title, cards) groups.

    Preserves card order within each category and emits categories in
    a stable order matching ``_CATEGORY_TITLES``. Empty categories are
    omitted so the renderer never produces an empty section heading.
    """
    grouped: dict[str, list] = {key: [] for key in _CATEGORY_TITLES}
    for card in metrics.cards:
        grouped.setdefault(card.category.value, []).append(card)
    out: list[tuple[str, str, list]] = []
    for slug, title in _CATEGORY_TITLES.items():
        cards = grouped.get(slug, [])
        if cards:
            out.append((slug, title, cards))
    return out


# ----------------------------------------------------------------------
# Pair drill-down panel helpers (series view)
# ----------------------------------------------------------------------

_VALUE_UNAVAILABLE: str = "not available"
_VALUE_UNSET: str = "(unset)"

_SEVERITY_COUNT_LABELS: tuple[tuple[str, str], ...] = (
    ("High", "uid_count_high"),
    ("Medium", "uid_count_medium"),
    ("Low", "uid_count_low"),
)

_STATE_COUNT_LABELS: tuple[tuple[str, str], ...] = (
    ("Joined primary", "uid_count_joined_primary"),
    ("Eroding toward primary", "uid_count_eroding_toward_primary"),
    ("Stable", "uid_count_stable"),
    ("Recovering", "uid_count_recovering"),
)


def _format_field_value(field_name: str, value: object) -> str:
    """Render one raw ``FieldDelta`` side for display.

    Values render verbatim per BUILD-PLAN §2.16 — no unit conversion.
    A ``min`` suffix is derived from the canonical ``*_minutes`` field
    naming so the analyst sees the denomination; datetimes render as
    dates; ``None`` (the absent side of an ``ADDED`` / ``REMOVED``
    delta) renders as an explicit unset marker rather than crashing.
    """
    if value is None:
        return _VALUE_UNSET
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if field_name.endswith("_minutes"):
        return f"{value} min"
    return str(value)


def _field_delta_entry(delta: FieldDelta) -> str:
    """Render one ``FieldDelta`` as ``field_name: A -> B``."""
    value_a = _format_field_value(delta.field_name, delta.period_a_value)
    value_b = _format_field_value(delta.field_name, delta.period_b_value)
    return f"{delta.field_name}: {value_a} -> {value_b}"


def _relationship_receipts(result: ComparatorResult) -> dict[str, list]:
    """Partition relationship deltas into the three receipt lists.

    ``deleted`` / ``added`` carry ``pred -> succ`` entries;
    ``changed`` carries one ``{"link", "deltas"}`` dict per MATCHED
    link with a non-empty ``field_deltas`` tuple (quiet matches never
    render a receipt).
    """
    deleted: list[str] = []
    added: list[str] = []
    changed: list[dict[str, object]] = []
    for delta in result.relationship_deltas:
        link = f"{delta.predecessor_unique_id} -> {delta.successor_unique_id}"
        if delta.presence is RelationshipPresence.DELETED_FROM_A:
            deleted.append(link)
        elif delta.presence is RelationshipPresence.ADDED_IN_B:
            added.append(link)
        elif delta.field_deltas:
            changed.append(
                {
                    "link": link,
                    "deltas": [
                        _field_delta_entry(fd) for fd in delta.field_deltas
                    ],
                }
            )
    return {"deleted": deleted, "added": added, "changed": changed}


def _task_receipts(result: ComparatorResult) -> list[dict[str, object]]:
    """Per-task field-delta receipts for MATCHED tasks with changes.

    One ``{"task", "deltas"}`` dict per matched task carrying a
    non-empty ``field_deltas`` tuple — the per-task drill-down that
    backs the rollup counts with the actual A -> B values. The label
    prefers the Period B name (mirroring
    ``ManipulationScoringResult.name`` semantics).
    """
    receipts: list[dict[str, object]] = []
    for delta in result.task_deltas:
        if delta.presence is not TaskPresence.MATCHED or not delta.field_deltas:
            continue
        name = delta.period_b_name or delta.period_a_name or "(unnamed)"
        receipts.append(
            {
                "task": f"UID {delta.unique_id} — {name}",
                "deltas": [_field_delta_entry(fd) for fd in delta.field_deltas],
            }
        )
    return receipts


def _task_delta_rollup(result: ComparatorResult) -> dict[str, object]:
    """Rollup counts across every task-level delta.

    ``field_counts`` groups the matched-task ``field_deltas`` by
    ``field_name`` (sorted by field name for deterministic output);
    the structural counts come straight off the comparator result.
    """
    field_counts: dict[str, int] = {}
    for task_delta in result.task_deltas:
        for field_delta in task_delta.field_deltas:
            field_counts[field_delta.field_name] = (
                field_counts.get(field_delta.field_name, 0) + 1
            )
    return {
        "field_counts": sorted(field_counts.items()),
        "added_count": len(result.added_task_uids),
        "deleted_count": len(result.deleted_task_uids),
        "matched_count": result.matched_task_count,
    }


def _finish_display(finish: datetime | None) -> str:
    """Render a project finish as a date, or the unavailable marker."""
    if finish is None:
        return _VALUE_UNAVAILABLE
    return finish.strftime("%Y-%m-%d")


def _finish_slip_display(
    finish_a: datetime | None,
    finish_b: datetime | None,
) -> str:
    """Signed ``(period_b - period_a)`` finish delta in calendar days.

    Calendar days, not working days — the render layer has no calendar
    to convert with, and the label says so. Either finish missing
    renders the unavailable marker instead of a number.
    """
    if finish_a is None or finish_b is None:
        return _VALUE_UNAVAILABLE
    days = (finish_b - finish_a).total_seconds() / 86400.0
    return f"{days:+g} calendar days"


def _manipulation_block(summary: ManipulationScoringSummary) -> dict[str, object]:
    """Template-ready manipulation-summary block.

    ``severity_counts`` / ``state_counts`` are ordered (label, count)
    pairs; ``rows`` carries one dict per ``per_uid_results`` record
    (enum values rendered verbatim). The template renders the rows
    table only when non-empty and an explicit zero-state line
    otherwise.
    """
    return {
        "total_score": summary.total_score,
        "severity_counts": [
            (label, getattr(summary, attr))
            for label, attr in _SEVERITY_COUNT_LABELS
        ],
        "state_counts": [
            (label, getattr(summary, attr))
            for label, attr in _STATE_COUNT_LABELS
        ],
        "rows": [
            {
                "unique_id": record.unique_id,
                "name": record.name,
                "severity_tier": record.severity_tier.value,
                "slack_state": record.slack_state.value,
                "score": record.score,
            }
            for record in summary.per_uid_results
        ],
    }


def _pair_panel_context(pair: SnapshotPairAnalysis) -> dict[str, object]:
    """Build the full template-ready dict for one pair panel.

    A failure pair carries only the window header fields and the
    CUI-safe ``error`` string; a success pair additionally carries the
    finish fields, the comparator receipts, the task rollup, and the
    manipulation block. The ``SnapshotPairAnalysis`` success-xor-
    failure validator guarantees both engine results are present
    whenever ``error`` is ``None``.
    """
    context: dict[str, object] = {
        "error": pair.error,
        "period_a_filename": pair.period_a_original_filename,
        "period_b_filename": pair.period_b_original_filename,
        "period_a_status_date": pair.period_a_status_date.strftime("%Y-%m-%d"),
        "period_b_status_date": pair.period_b_status_date.strftime("%Y-%m-%d"),
    }
    if pair.error is not None:
        return context
    comparator = pair.comparator_result
    summary = pair.manipulation_summary
    context["finish_a_display"] = _finish_display(pair.period_a_project_finish)
    context["finish_b_display"] = _finish_display(pair.period_b_project_finish)
    context["finish_slip_display"] = _finish_slip_display(
        pair.period_a_project_finish, pair.period_b_project_finish
    )
    context["relationships"] = _relationship_receipts(comparator)
    context["task_receipts"] = _task_receipts(comparator)
    context["task_rollup"] = _task_delta_rollup(comparator)
    context["manipulation"] = _manipulation_block(summary)
    return context


__all__ = [
    "_CATEGORY_TITLES",
    "_GAUGE_BG_PATH",
    "_field_delta_entry",
    "_finish_display",
    "_finish_slip_display",
    "_format_field_value",
    "_gauge_foreground_path",
    "_group_cards_by_category",
    "_manipulation_block",
    "_pair_panel_context",
    "_relationship_receipts",
    "_sparkline_points_string",
    "_task_delta_rollup",
    "_task_receipts",
    "_tier_label",
]
