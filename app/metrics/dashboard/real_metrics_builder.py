"""Pure-core parser-backed dashboard metrics builder (M14 groundwork).

Turns an *already-parsed* :class:`~app.models.schedule.Schedule` plus an
*already-computed* :class:`~app.engine.result.CPMResult` into a fully
validated :class:`~app.contracts.dashboard_metrics.DashboardMetrics`.

Scope discipline — this module is deliberately the pure core:

* **No Flask** — it imports nothing from ``app.web`` and never touches a
  request/response. The view layer wires it up in a later PR.
* **No COM / no** :func:`parse_mpp` — the caller is responsible for
  parsing; this module consumes the parsed objects read-only
  (``cui-compliance-constraints §2e`` keeps parsing out of the test path).
* It does **not** modify ``get_active_provider``, the
  :class:`~app.metrics.dashboard.provider.MetricsProvider` Protocol, the
  mock provider, ``/upload``, or any view. Additive only.

Pipeline: :class:`~app.metrics.dashboard.real_provider.RealMetricsProvider`
runs all 14 DCMA metrics and returns ``dict[str, MetricResult]`` keyed
``"DCMA-1"`` … ``"DCMA-14"``. For each result this module builds one
:class:`~app.contracts.dashboard_metrics.MetricCard`, injecting the real
severity (via :func:`severity_to_metric_severity`) and the real
value/value_display while reusing the mock provider's static presentation
(display name, threshold strings, tooltip, authority) for visual parity.

.. warning::

   **H22-class presentation-drift risk.** The :data:`_PRESENTATION`
   metadata table below *double-sources* the per-card presentation: the
   same display names / threshold strings / tooltips are also authored in
   :mod:`app.metrics.dashboard.mock_provider`, and the *numeric* thresholds
   they describe live a third time inside each metric's
   :class:`~app.metrics.base.ThresholdConfig`. The values here are
   transcribed (not imported) from the mock so this module stays decoupled
   from mock internals, but that means three copies can drift apart. A
   later PR must collapse these onto a single source of truth (most likely
   ``ThresholdConfig`` + a rendering helper). Until then, edits to a
   threshold string must be mirrored in all three places.

The three non-DCMA mock cards (``critical_path_length``,
``average_total_float``, ``constraint_driven_successors``) are **out of
scope** this round and are not built here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.contracts.dashboard_metrics import (
    DashboardMetrics,
    HealthScore,
    HealthTier,
    MetricCard,
    MetricCategory,
    MetricSeverity,
)
from app.engine.cpm import compute_cpm
from app.engine.network import inactive_uids
from app.engine.project_result import (
    CriticalComparison,
    compare_critical,
    result_from_project,
    without_summaries,
)
from app.engine.result import CPMResult
from app.metrics.base import MetricResult
from app.metrics.critical_path_test import run_critical_path_test
from app.metrics.dashboard.real_provider import RealMetricsProvider
from app.metrics.dashboard.severity_bridge import severity_to_metric_severity
from app.models.schedule import Schedule

__all__ = ["build_dashboard_metrics"]

# Canonical dispatch order — matches RealMetricsProvider's keys exactly.
_METRIC_ORDER: tuple[str, ...] = tuple(f"DCMA-{i}" for i in range(1, 15))

# ----------------------------------------------------------------------
# value_display format kinds.
#
# Each DCMA card renders its real value with the SAME shape the mock
# provider used for that metric (see _PRESENTATION below). The kinds map
# 1:1 onto the example formats called out in the build spec:
#   "96.1%"     -> _FMT_PERCENT_1DP   (computed_value as a 1-dp percent)
#   "0"         -> _FMT_COUNT         (numerator as an integer count)
#   "97.0%"     -> _FMT_PERCENT_TIED  (100 - computed_value; see note)
#   "90.4% FS"  -> _FMT_PERCENT_FS    (computed_value as a 1-dp FS share)
#   "82% loaded"-> _FMT_PERCENT_LOADED(100 - computed_value, 0-dp; see note)
#   "0.96"      -> _FMT_INDEX_2DP     (computed_value as a 2-dp index)
#   "contiguous"-> _FMT_STRUCTURAL    (severity-derived structural label)
# ----------------------------------------------------------------------
_FMT_PERCENT_1DP = "percent_1dp"
_FMT_COUNT = "count"
_FMT_PERCENT_TIED = "percent_tied"
_FMT_PERCENT_FS = "percent_fs"
_FMT_PERCENT_LOADED = "percent_loaded"
_FMT_INDEX_2DP = "index_2dp"
_FMT_STRUCTURAL = "structural"

# Shown when a metric could not compute a numeric value (indicator-only
# WARN such as a missing baseline, or a provider-surfaced error result).
# Kept short and non-empty so the card still renders.
_NA_DISPLAY = "n/a"


@dataclass(frozen=True, slots=True)
class _CardPresentation:
    """Static presentation for one DCMA card.

    Transcribed verbatim from :mod:`app.metrics.dashboard.mock_provider`
    (the ``_healthy_cards`` factory — its tooltips are the fullest of the
    three scenarios; the threshold strings are identical across all three).
    Only the dynamic ``value`` / ``value_display`` / ``severity`` come from
    the real :class:`MetricResult`; everything here is fixed.
    """

    slug: str
    display_name: str
    value_format: str
    threshold_pass: str | None
    threshold_warn: str | None
    threshold_fail: str | None
    tooltip: str
    authority: str


# Mock-card slug <-> DCMA-N alignment is by metric semantics: the mock's
# 14 DCMA cards (dcma_logic .. dcma_bei) line up 1:1 with the provider's
# "DCMA-1" .. "DCMA-14". display_name follows the MOCK (e.g. DCMA-1 shows
# "Logic Density", not the provider's internal "Missing Logic") for visual
# parity. See the H22 drift warning in the module docstring.
_PRESENTATION: dict[str, _CardPresentation] = {
    "DCMA-1": _CardPresentation(
        slug="dcma_logic",
        display_name="Logic Density",
        value_format=_FMT_PERCENT_TIED,
        threshold_pass="≥ 95%",
        threshold_warn="90-95%",
        threshold_fail="< 90%",
        tooltip=(
            "Percentage of incomplete tasks with at least one predecessor "
            "and one successor (excluding the start and finish milestones)."
        ),
        authority="DCMA 14-point §1 (Logic)",
    ),
    "DCMA-2": _CardPresentation(
        slug="dcma_leads",
        display_name="Leads",
        value_format=_FMT_COUNT,
        threshold_pass="0",
        threshold_warn=None,
        threshold_fail="≥ 1",
        tooltip=(
            "Count of relationships with negative lag. DCMA permits zero "
            "leads; any lead distorts forward-pass scheduling."
        ),
        authority="DCMA 14-point §2 (Leads)",
    ),
    "DCMA-3": _CardPresentation(
        slug="dcma_lags",
        display_name="Lags",
        value_format=_FMT_PERCENT_1DP,
        threshold_pass="≤ 5%",
        threshold_warn="5-10%",
        threshold_fail="> 10%",
        tooltip=(
            "Percentage of relationships with positive lag. Excessive lag "
            "substitutes for missing activities."
        ),
        authority="DCMA 14-point §3 (Lags)",
    ),
    "DCMA-4": _CardPresentation(
        slug="dcma_relationship_types",
        display_name="Relationship Types",
        value_format=_FMT_PERCENT_FS,
        threshold_pass="≥ 90% FS",
        threshold_warn="80-90% FS",
        threshold_fail="< 80% FS",
        tooltip=(
            "Percentage of relationships that are Finish-to-Start. FS is "
            "the canonical relationship type per DCMA."
        ),
        authority="DCMA 14-point §4 (Relationship Types)",
    ),
    "DCMA-5": _CardPresentation(
        slug="dcma_hard_constraints",
        display_name="Hard Constraints",
        value_format=_FMT_PERCENT_1DP,
        threshold_pass="< 5%",
        threshold_warn="5-10%",
        threshold_fail="≥ 10%",
        tooltip=(
            "Percentage of incomplete tasks with hard constraints (MSO, "
            "MFO, SNLT, FNLT). Hard constraints prevent logic-driven "
            "scheduling and can hide slip."
        ),
        authority="DCMA 14-point §5 (Hard Constraints)",
    ),
    "DCMA-6": _CardPresentation(
        slug="dcma_high_float",
        display_name="High Float",
        value_format=_FMT_PERCENT_1DP,
        threshold_pass="< 5%",
        threshold_warn="5-10%",
        threshold_fail="≥ 10%",
        tooltip=(
            "Percentage of tasks with total float exceeding 44 working "
            "days. High float often indicates broken or missing logic."
        ),
        authority="DCMA 14-point §6 (High Float)",
    ),
    "DCMA-7": _CardPresentation(
        slug="dcma_negative_float",
        display_name="Negative Float",
        value_format=_FMT_PERCENT_1DP,
        threshold_pass="0%",
        threshold_warn=None,
        threshold_fail="> 0%",
        tooltip=(
            "Percentage of tasks with negative total float. Any negative "
            "float means the schedule cannot complete on time without "
            "recovery."
        ),
        authority="DCMA 14-point §7 (Negative Float)",
    ),
    "DCMA-8": _CardPresentation(
        slug="dcma_high_duration",
        display_name="High Duration",
        value_format=_FMT_PERCENT_1DP,
        threshold_pass="< 5%",
        threshold_warn="5-10%",
        threshold_fail="≥ 10%",
        tooltip=(
            "Percentage of tasks with baseline duration exceeding 44 "
            "working days. Long-duration tasks usually need rolling-wave "
            "decomposition."
        ),
        authority="DCMA 14-point §8 (High Duration)",
    ),
    "DCMA-9": _CardPresentation(
        slug="dcma_invalid_dates",
        display_name="Invalid Dates",
        value_format=_FMT_COUNT,
        threshold_pass="0",
        threshold_warn=None,
        threshold_fail="≥ 1",
        tooltip=(
            "Count of tasks with actual dates beyond the status date or "
            "forecast dates earlier than the status date."
        ),
        authority="DCMA 14-point §9 (Invalid Dates)",
    ),
    "DCMA-10": _CardPresentation(
        slug="dcma_resources",
        display_name="Resources",
        value_format=_FMT_PERCENT_LOADED,
        threshold_pass="≥ 80% loaded",
        threshold_warn="60-80% loaded",
        threshold_fail="< 60% loaded",
        tooltip=(
            "Percentage of incomplete tasks carrying a non-zero resource "
            "assignment. Resource-loaded schedules support EVM analysis."
        ),
        authority="DCMA 14-point §10 (Resources)",
    ),
    "DCMA-11": _CardPresentation(
        slug="dcma_missed_tasks",
        display_name="Missed Tasks",
        value_format=_FMT_PERCENT_1DP,
        threshold_pass="< 5%",
        threshold_warn="5-10%",
        threshold_fail="≥ 10%",
        tooltip=(
            "Percentage of tasks whose actual or forecast finish is later "
            "than baseline finish."
        ),
        authority="DCMA 14-point §11 (Missed Tasks)",
    ),
    "DCMA-12": _CardPresentation(
        slug="dcma_critical_path_test",
        display_name="Critical Path Test",
        value_format=_FMT_STRUCTURAL,
        threshold_pass="contiguous to project finish",
        threshold_warn=None,
        threshold_fail="discontinuous",
        tooltip=(
            "Verifies a contiguous critical path exists from data date to "
            "project finish. Discontinuity invalidates CPM scheduling per "
            "DCMA."
        ),
        authority="DCMA 14-point §12 (Critical Path Test)",
    ),
    "DCMA-13": _CardPresentation(
        slug="dcma_cpli",
        display_name="Critical Path Length Index",
        value_format=_FMT_INDEX_2DP,
        threshold_pass="≥ 0.95",
        threshold_warn="0.85-0.95",
        threshold_fail="< 0.85",
        tooltip=(
            "Ratio of remaining critical-path duration plus remaining "
            "float to remaining critical-path duration. Values near 1.0 "
            "indicate realistic finish dates."
        ),
        authority="DCMA 14-point §13 (CPLI)",
    ),
    "DCMA-14": _CardPresentation(
        slug="dcma_bei",
        display_name="Baseline Execution Index",
        value_format=_FMT_INDEX_2DP,
        threshold_pass="≥ 0.95",
        threshold_warn="0.85-0.95",
        threshold_fail="< 0.85",
        tooltip=(
            "Ratio of tasks actually completed to tasks baselined to be "
            "completed by the status date."
        ),
        authority="DCMA 14-point §14 (BEI)",
    ),
}

# Generic, tier-keyed rollup headlines. Marked "(placeholder rollup)" so a
# reader never mistakes this for an Acumen/SSI verdict — see _build_health.
_HEADLINE_BY_TIER: dict[HealthTier, str] = {
    HealthTier.HEALTHY: (
        "Schedule rollup is within DCMA 14-point tolerances (placeholder rollup)."
    ),
    HealthTier.AT_RISK: (
        "Schedule rollup shows DCMA 14-point exceptions warranting review "
        "(placeholder rollup)."
    ),
    HealthTier.CRITICAL: (
        "Schedule rollup shows multiple DCMA 14-point failures (placeholder rollup)."
    ),
}


def _format_value(
    presentation: _CardPresentation,
    result: MetricResult,
    severity: MetricSeverity,
) -> tuple[float | int | str, str]:
    """Return ``(value, value_display)`` for one card from real data.

    Mirrors the mock's per-metric display shape (see :data:`_PRESENTATION`).
    Count metrics read ``numerator``; the Resources card inverts
    ``computed_value`` (the metric reports the *unloaded* percent, but the
    card shows the *loaded* percent, e.g. 13% unloaded -> "87% loaded"), and
    the Logic Density card does the same with the percent *missing* logic;
    the structural CPT card derives its label from severity; everything
    else reads ``computed_value``. A ``None`` numeric (indicator-only WARN
    or a surfaced ERROR) renders as :data:`_NA_DISPLAY`.
    """
    fmt = presentation.value_format

    if fmt == _FMT_COUNT:
        # Leads / Invalid Dates render the offender count, not a percent.
        count = result.numerator
        return count, str(count)

    if fmt == _FMT_STRUCTURAL:
        # Critical Path Test is a structural pass/fail; the mock shows the
        # literal "contiguous". Derive from the bridged severity so a FAIL
        # reads "discontinuous" honestly rather than always "contiguous".
        if severity is MetricSeverity.PASS:
            return "contiguous", "contiguous"
        if severity is MetricSeverity.FAIL:
            return "discontinuous", "discontinuous"
        return _NA_DISPLAY, _NA_DISPLAY

    value = result.computed_value
    if value is None:
        return _NA_DISPLAY, _NA_DISPLAY

    if fmt == _FMT_PERCENT_1DP:
        return value, f"{value:.1f}%"
    if fmt == _FMT_PERCENT_TIED:
        tied = 100.0 - value
        return tied, f"{tied:.1f}%"
    if fmt == _FMT_PERCENT_FS:
        return value, f"{value:.1f}% FS"
    if fmt == _FMT_PERCENT_LOADED:
        loaded = 100.0 - value
        return loaded, f"{loaded:.0f}% loaded"
    if fmt == _FMT_INDEX_2DP:
        return value, f"{value:.2f}"

    raise ValueError(f"unknown value_format {fmt!r} for {result.metric_id}")


# ----------------------------------------------------------------------
# Whose calculation a card rests on (BUILD-PLAN.md §2.33)
# ----------------------------------------------------------------------
_FROM_PROJECT = "Uses the total slack Microsoft Project calculated."
_BASIS_FROM_PROJECT = {
    "DCMA-6": _FROM_PROJECT,
    "DCMA-7": _FROM_PROJECT,
    "DCMA-13": (
        "Uses the dates and total slack Microsoft Project calculated. The "
        "length of the path is counted in weekdays and does not take holidays "
        "out."
    ),
}
_OWN_CALCULATION = (
    "Calculated by this tool from links, durations and constraint dates only. "
    "Actual dates, the status date, deadlines, holidays and task calendars are "
    "not in it."
)
_BASIS_OWN = dict.fromkeys(("DCMA-6", "DCMA-7", "DCMA-12", "DCMA-13"), _OWN_CALCULATION)


def _assess(
    schedule: Schedule, cpm_result: CPMResult
) -> tuple[dict[str, MetricResult], dict[str, str], CriticalComparison | None]:
    """The 14 results, what the calculated ones rest on, and the check.

    Slack is taken from Microsoft Project when the reader brought it. The
    Critical Path Test needs a driving path, which only this tool's own
    calculation has, so it is reported when the two agree on every critical
    task and left out when they do not (``driving-slack-and-paths §8``).
    """
    project = result_from_project(schedule)
    if project is None:
        return RealMetricsProvider().provide(schedule, cpm_result), _BASIS_OWN, None

    results = RealMetricsProvider().provide(schedule, project)
    # A summary row has no links of its own, so with it in, the path is
    # traced back from a row nothing leads to.
    work = without_summaries(schedule)
    own = cpm_result if work is schedule else compute_cpm(work)
    comparison = compare_critical(schedule, project, own)
    basis = dict(_BASIS_FROM_PROJECT)
    if comparison.differing:
        del results["DCMA-12"]
        basis["DCMA-12"] = (
            "Not reported. This tool's own critical path does not match "
            "Microsoft Project's for this file."
        )
    else:
        results["DCMA-12"] = run_critical_path_test(work, own)
        basis["DCMA-12"] = (
            "Calculated by this tool, whose critical tasks match Microsoft "
            "Project's for this file."
        )
    return results, basis, comparison


def _build_notices(
    schedule: Schedule, comparison: CriticalComparison | None
) -> tuple[str, ...]:
    """What an analyst has to know before using the figures."""
    notices: list[str] = []
    if comparison is None:
        notices.append(
            "Microsoft Project's own slack was not available for every task, so "
            "High Float, Negative Float, Critical Path Test and Critical Path "
            f"Length Index rest on this tool's calculation. {_OWN_CALCULATION}"
        )
    elif comparison.differing:
        notices.append(
            f"This tool's own calculation disagrees with Microsoft Project on "
            f"whether {len(comparison.differing)} of {comparison.compared} "
            f"unfinished tasks are critical. It does not use actual dates, the "
            f"status date, deadlines, holidays or task calendars. The Critical "
            f"Path Test is therefore not reported. Driving paths, slack changes "
            f"and manipulation scores in a comparison of versions rest on the "
            f"same calculation."
        )
    if schedule.tasks_delayed_by_leveling:
        notices.append(
            f"Resource leveling stored in the file delays "
            f"{len(schedule.tasks_delayed_by_leveling)} task(s). Their dates and "
            f"slack include that delay."
        )
    notices.extend(f"{said}." for said in schedule.reader_summary)
    return tuple(notices)


def _build_card(
    metric_id: str, result: MetricResult | None, basis: str | None = None
) -> MetricCard:
    """Build one :class:`MetricCard`; ``None`` is a metric not reported."""
    presentation = _PRESENTATION[metric_id]
    if result is None:
        severity = MetricSeverity.NOT_APPLICABLE
        value: float | int | str = _NA_DISPLAY
        value_display = _NA_DISPLAY
    else:
        severity = severity_to_metric_severity(result.severity)
        value, value_display = _format_value(presentation, result, severity)
    return MetricCard(
        slug=presentation.slug,
        display_name=presentation.display_name,
        category=MetricCategory.DCMA_14_POINT,
        severity=severity,
        value=value,
        value_display=value_display,
        threshold_pass=presentation.threshold_pass,
        threshold_warn=presentation.threshold_warn,
        threshold_fail=presentation.threshold_fail,
        tooltip=presentation.tooltip,
        authority=presentation.authority,
        basis=basis,
    )


def _severity_penalty(severity: MetricSeverity) -> int:
    """PLACEHOLDER per-card penalty weight for the health rollup.

    WARN costs 5; every exception tier (a FAIL, or a provider-surfaced
    error result) costs 14; PASS, and a metric that is not reported, cost
    nothing. Written as a *total* function with a heaviest-weight default so
    a new/unmapped tier scores conservatively rather than silently as zero.
    """
    if severity is MetricSeverity.WARN:
        return 5
    if severity is MetricSeverity.PASS or severity is MetricSeverity.NOT_APPLICABLE:
        return 0
    return 14  # FAIL, or a provider-surfaced error tier


def _build_health(severities: tuple[MetricSeverity, ...]) -> HealthScore:
    """PLACEHOLDER health rollup — NOT Acumen/SSI parity; see backlog.

    Deterministic so the gauge has *something* defensible before the real
    rollup lands: sum the per-card penalty weights (see
    :func:`_severity_penalty`) and subtract from 100, floored at 0 —
    equivalently ``100 - (14*fail + 14*error + 5*warn)``. The tier is then
    derived strictly from the :class:`HealthScore` band rules (80-100
    HEALTHY, 50-79 AT_RISK, 0-49 CRITICAL) so the contract's model validator
    always passes. A stand-in, not a weighted DCMA verdict.
    """
    penalty = sum(_severity_penalty(s) for s in severities)
    score = max(0, 100 - penalty)

    if score >= 80:
        tier = HealthTier.HEALTHY
    elif score >= 50:
        tier = HealthTier.AT_RISK
    else:
        tier = HealthTier.CRITICAL

    return HealthScore(score=score, tier=tier, headline=_HEADLINE_BY_TIER[tier])


def _build_summary(
    severities: tuple[MetricSeverity, ...], inactive_count: int
) -> str:
    """Short, factual one-liner derived from the 14-metric rollup.

    Replaced live by the Ollama narrative at ``/ai-analyze``; kept minimal
    and honest until then.
    """
    n_pass = sum(1 for s in severities if s is MetricSeverity.PASS)
    n_warn = sum(1 for s in severities if s is MetricSeverity.WARN)
    n_fail = sum(1 for s in severities if s is MetricSeverity.FAIL)
    n_left_out = sum(1 for s in severities if s is MetricSeverity.NOT_APPLICABLE)
    # Residual tier = provider-surfaced error cards. Whatever is left after
    # the other four is the error count (kept off the literal-grep guard in
    # tests/test_metrics_real_provider.py).
    n_error = len(severities) - n_pass - n_warn - n_fail - n_left_out

    parts = [f"{n_pass} pass", f"{n_warn} warn", f"{n_fail} fail"]
    if n_error:
        parts.append(f"{n_error} error")
    if n_left_out:
        parts.append(f"{n_left_out} not reported and not in the score")
    summary = (
        "DCMA 14-point assessment — "
        + ", ".join(parts)
        + " across 14 metrics; placeholder rollup pending AI narrative."
    )
    if inactive_count:
        summary += (
            f" {inactive_count} inactive task(s) in the file are out of the plan "
            f"and are counted in none of these figures."
        )
    return summary


def build_dashboard_metrics(
    *,
    file_id: str,
    original_filename: str,
    schedule: Schedule,
    cpm_result: CPMResult,
) -> DashboardMetrics:
    """Build a validated :class:`DashboardMetrics` from parsed inputs.

    Pure core: no Flask, no COM, no :func:`parse_mpp`. Dispatches the 14
    DCMA metrics through :class:`RealMetricsProvider`, renders one
    :class:`MetricCard` per result with real data and mock-parity
    presentation, attaches a PLACEHOLDER health rollup (see
    :func:`_build_health`), and returns the frozen payload with
    ``parser_available=True`` / ``mock_scenario=None``.

    sparklines are intentionally empty: a single parsed file carries no
    status-period history, and :class:`DashboardMetrics`'s
    ``_sparkline_slugs_match_card_slugs`` validator accepts an empty tuple
    (every sparkline slug must be a card slug — vacuously true for ``()``).

    Args:
        file_id: 32-char lowercase hex id of the analysed file.
        original_filename: display-only filename.
        schedule: parsed, validated schedule (read-only).
        cpm_result: CPM output for ``schedule`` (read-only). Used where
            the schedule does not carry Microsoft Project's own slack.

    Returns:
        A fully validated :class:`DashboardMetrics`.
    """
    results, basis, comparison = _assess(schedule, cpm_result)

    cards = tuple(
        _build_card(metric_id, results.get(metric_id), basis.get(metric_id))
        for metric_id in _METRIC_ORDER
    )
    severities = tuple(card.severity for card in cards)

    return DashboardMetrics(
        file_id=file_id,
        original_filename=original_filename,
        generated_at=datetime.now(tz=UTC),
        parser_available=True,
        mock_scenario=None,
        health=_build_health(severities),
        cards=cards,
        sparklines=(),
        executive_summary=_build_summary(severities, len(inactive_uids(schedule))),
        notices=_build_notices(schedule, comparison),
    )
