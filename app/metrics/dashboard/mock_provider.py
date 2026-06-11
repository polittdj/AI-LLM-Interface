"""Mock MetricsProvider — synthetic data for Block 2 UI verification.

Authority: BUILD-PLAN §5 Milestone 13, Block 2. Until the real
MPXJ-backed parser arrives, the dashboard renders one of three
deterministic scenarios chosen by the first 8 hex chars of
``file_id``::

    scenario_index = int(file_id[:8], 16) % 3
    scenarios      = ("healthy", "borderline", "manipulation_detected")

Determinism rationale: the same uploaded file shows the same mock
data every render within a session, so an analyst can refresh the
page without metric flicker; different files spread across all
three scenarios so every visual state is reachable in a single
demo.

Fidelity rule: every metric NAME, threshold, severity, and
authority citation matches what Acumen Fuse / SSI / DECM emit on
the same inputs. Only the VALUES are mock.

Authority references for names and thresholds:

* ``dcma-14-point-assessment/SKILL.md`` — every DCMA threshold.
* ``docs/sources/DeltekDECMMetricsJan2022.xlsx`` — DECM cross-walk.
* ``docs/sources/NASA_Metrics_Complete_*.aft`` — Acumen Fuse Quick
  Library naming for NASA-aligned metrics.
* ``forensic-manipulation-patterns §4.4`` — constraint-driven
  successor pattern (manipulation indicator).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from app.contracts.dashboard_metrics import (
    DashboardMetrics,
    HealthScore,
    HealthTier,
    MetricCard,
    MetricCategory,
    MetricSeverity,
    Sparkline,
)
from app.contracts.dashboard_series import DashboardSeries, ScheduleSnapshot
from app.contracts.manipulation_scoring import ManipulationScoringSummary
from app.contracts.series_comparison import SeriesComparison, SnapshotPairAnalysis
from app.engine.delta import (
    ComparatorResult,
    DeltaType,
    FieldDelta,
    RelationshipDelta,
    RelationshipPresence,
    TaskDelta,
    TaskPresence,
)

_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")

# Synthetic, tz-aware base status date shared by :meth:`MockMetricsProvider.
# metrics_for_many` and :meth:`MockMetricsProvider.series_comparison_for_many`.
# The mock has no real status dates, so each file's
# snapshot is dated ``_SYNTHETIC_STATUS_DATE_BASE + timedelta(days=index)``
# — strictly increasing in file order so the DashboardSeries ordering
# invariant (non-decreasing status_date) always holds, and so the pair
# anchors agree with the snapshot panels file-for-file. The value is
# arbitrary: only the ordering is meaningful, never the calendar date.
_SYNTHETIC_STATUS_DATE_BASE = datetime(2000, 1, 1, tzinfo=UTC)

# Synthetic offsets for the pair-analysis presentation fixture
# (series_comparison_for_many). Each pair's project finishes — and the
# matching finish-slip FieldDelta on the mock task delta — are derived
# from the pair's status-date anchors so the receipt stays locally
# coherent with the snapshot timeline. Values are arbitrary: only the
# shape and determinism are meaningful.
_SYNTHETIC_PROJECT_FINISH_OFFSET = timedelta(days=180)
_SYNTHETIC_PROJECT_FINISH_SLIP = timedelta(days=7)

SCENARIO_HEALTHY = "healthy"
SCENARIO_BORDERLINE = "borderline"
SCENARIO_MANIPULATION = "manipulation_detected"

SCENARIOS: tuple[str, str, str] = (
    SCENARIO_HEALTHY,
    SCENARIO_BORDERLINE,
    SCENARIO_MANIPULATION,
)

# ----------------------------------------------------------------------
# Scenario headlines (test-time inspectable module constants)
# ----------------------------------------------------------------------

HEALTHY_HEADLINE: str = (
    "Schedule meets DCMA 14-point guidance with healthy float "
    "distribution."
)

BORDERLINE_HEADLINE: str = (
    "Schedule shows DCMA-7 negative float exposure and declining BEI; "
    "intervention recommended."
)

MANIPULATION_HEADLINE: str = (
    "Schedule exhibits constraint-driven successor patterns consistent "
    "with float manipulation per forensic-manipulation-patterns §4.4."
)

HEALTHY_SUMMARY: str = (
    "The schedule passes all 14 DCMA quality metrics with healthy "
    "float distribution averaging 18.4 days. Critical path spans 312 "
    "days and reaches the project finish date of March 15, 2027 "
    "without negative float exposure. No constraint-driven "
    "manipulation indicators are present. Earned-value performance "
    "trails baseline by 3 percent (BEI 0.97), within DCMA tolerance."
)

BORDERLINE_SUMMARY: str = (
    "The schedule fails DCMA-7 with 4.8 percent of tasks carrying "
    "negative float, breaching the 0 percent pass threshold. Baseline "
    "Execution Index measures 0.91, below the 0.95 pass threshold "
    "documented for DCMA-14. Six successors are constraint-driven "
    "against a pass threshold of zero. No critical-path discontinuity "
    "is present, and the remaining eleven DCMA metrics pass."
)

MANIPULATION_SUMMARY: str = (
    "The schedule exhibits 23 constraint-driven successors against a "
    "pass threshold of zero, consistent with the constraint-injection "
    "manipulation pattern documented in forensic-manipulation-patterns "
    "§4.4. Hard constraints reach 8.7 percent of tasks, breaching the "
    "DCMA-5 5 percent pass threshold. Negative float reaches 11.2 "
    "percent and Baseline Execution Index falls to 0.78, both deep "
    "into DCMA fail bands. The pattern of negative float held by hard "
    "constraint indicates active float manipulation rather than "
    "schedule degradation through normal status updates."
)


# ----------------------------------------------------------------------
# DCMA-14 card factories. Each factory accepts the per-scenario fields
# that vary; static metadata (display_name, threshold strings, tooltip,
# authority) is fixed because the names and thresholds are
# parity-grade with Acumen Fuse / DCMA.
# ----------------------------------------------------------------------


def _dcma_card(
    *,
    slug: str,
    display_name: str,
    severity: MetricSeverity,
    value: float | int | str,
    value_display: str,
    threshold_pass: str,
    threshold_warn: str | None,
    threshold_fail: str,
    tooltip: str,
    authority: str,
) -> MetricCard:
    return MetricCard(
        slug=slug,
        display_name=display_name,
        category=MetricCategory.DCMA_14_POINT,
        severity=severity,
        value=value,
        value_display=value_display,
        threshold_pass=threshold_pass,
        threshold_warn=threshold_warn,
        threshold_fail=threshold_fail,
        tooltip=tooltip,
        authority=authority,
    )


def _critical_path_card(
    *, severity: MetricSeverity, value: str, value_display: str
) -> MetricCard:
    return MetricCard(
        slug="critical_path_length",
        display_name="Critical Path Length",
        category=MetricCategory.CRITICAL_PATH,
        severity=severity,
        value=value,
        value_display=value_display,
        threshold_pass="contiguous to project finish",
        threshold_warn=None,
        threshold_fail="discontinuous",
        tooltip=(
            "End-to-end longest chain of dependent activities. A "
            "contiguous critical path that reaches the project finish "
            "milestone is required for DCMA-12 compliance."
        ),
        authority="DCMA 14-point §12 (Critical Path Test)",
    )


def _avg_total_float_card(
    *, severity: MetricSeverity, value: float, value_display: str
) -> MetricCard:
    return MetricCard(
        slug="average_total_float",
        display_name="Average Total Float",
        category=MetricCategory.FLOAT_DISTRIBUTION,
        severity=severity,
        value=value,
        value_display=value_display,
        threshold_pass="≤ 44 working days (median)",
        threshold_warn=None,
        threshold_fail="> 44 working days",
        tooltip=(
            "Mean total float across non-LOE incomplete tasks. "
            "Excessive float distribution often signals missing or "
            "broken logic links per DCMA-6."
        ),
        authority="DCMA 14-point §6 (High Float)",
    )


def _constraint_driven_card(
    *, severity: MetricSeverity, value: int, value_display: str
) -> MetricCard:
    return MetricCard(
        slug="constraint_driven_successors",
        display_name="Constraint-Driven Successors",
        category=MetricCategory.MANIPULATION_INDICATORS,
        severity=severity,
        value=value,
        value_display=value_display,
        threshold_pass="0 successors",
        threshold_warn="1-9 successors",
        threshold_fail="≥ 10 successors",
        tooltip=(
            "Successors whose driving predecessor is held by a hard "
            "constraint with negative slack. Reviewer-side tripwire "
            "for the constraint-injection pattern in "
            "forensic-manipulation-patterns §4.4 — count alone is not "
            "a verdict (acumen-reference §3.3)."
        ),
        authority="forensic-manipulation-patterns §4.4",
    )


# ----------------------------------------------------------------------
# Per-scenario card builders
# ----------------------------------------------------------------------


def _healthy_cards() -> tuple[MetricCard, ...]:
    return (
        _dcma_card(
            slug="dcma_logic",
            display_name="Logic Density",
            severity=MetricSeverity.PASS,
            value=99.2,
            value_display="99.2%",
            threshold_pass="≥ 95%",
            threshold_warn="90-95%",
            threshold_fail="< 90%",
            tooltip=(
                "Percentage of incomplete tasks with at least one "
                "predecessor and one successor (excluding the start "
                "and finish milestones)."
            ),
            authority="DCMA 14-point §1 (Logic)",
        ),
        _dcma_card(
            slug="dcma_leads",
            display_name="Leads",
            severity=MetricSeverity.PASS,
            value=0,
            value_display="0",
            threshold_pass="0",
            threshold_warn=None,
            threshold_fail="≥ 1",
            tooltip=(
                "Count of relationships with negative lag. DCMA "
                "permits zero leads; any lead distorts forward-pass "
                "scheduling."
            ),
            authority="DCMA 14-point §2 (Leads)",
        ),
        _dcma_card(
            slug="dcma_lags",
            display_name="Lags",
            severity=MetricSeverity.PASS,
            value=1.8,
            value_display="1.8%",
            threshold_pass="≤ 5%",
            threshold_warn="5-10%",
            threshold_fail="> 10%",
            tooltip=(
                "Percentage of relationships with positive lag. "
                "Excessive lag substitutes for missing activities."
            ),
            authority="DCMA 14-point §3 (Lags)",
        ),
        _dcma_card(
            slug="dcma_relationship_types",
            display_name="Relationship Types",
            severity=MetricSeverity.PASS,
            value=92.0,
            value_display="92% FS",
            threshold_pass="≥ 90% FS",
            threshold_warn="80-90% FS",
            threshold_fail="< 80% FS",
            tooltip=(
                "Percentage of relationships that are Finish-to-Start. "
                "FS is the canonical relationship type per DCMA."
            ),
            authority="DCMA 14-point §4 (Relationship Types)",
        ),
        _dcma_card(
            slug="dcma_hard_constraints",
            display_name="Hard Constraints",
            severity=MetricSeverity.PASS,
            value=1.2,
            value_display="1.2%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of incomplete tasks with hard constraints "
                "(MSO, MFO, SNLT, FNLT). Hard constraints prevent "
                "logic-driven scheduling and can hide slip."
            ),
            authority="DCMA 14-point §5 (Hard Constraints)",
        ),
        _dcma_card(
            slug="dcma_high_float",
            display_name="High Float",
            severity=MetricSeverity.PASS,
            value=4.1,
            value_display="4.1%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks with total float exceeding 44 "
                "working days. High float often indicates broken or "
                "missing logic."
            ),
            authority="DCMA 14-point §6 (High Float)",
        ),
        _dcma_card(
            slug="dcma_negative_float",
            display_name="Negative Float",
            severity=MetricSeverity.PASS,
            value=0.0,
            value_display="0%",
            threshold_pass="0%",
            threshold_warn=None,
            threshold_fail="> 0%",
            tooltip=(
                "Percentage of tasks with negative total float. Any "
                "negative float means the schedule cannot complete on "
                "time without recovery."
            ),
            authority="DCMA 14-point §7 (Negative Float)",
        ),
        _dcma_card(
            slug="dcma_high_duration",
            display_name="High Duration",
            severity=MetricSeverity.PASS,
            value=2.8,
            value_display="2.8%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks with baseline duration exceeding "
                "44 working days. Long-duration tasks usually need "
                "rolling-wave decomposition."
            ),
            authority="DCMA 14-point §8 (High Duration)",
        ),
        _dcma_card(
            slug="dcma_invalid_dates",
            display_name="Invalid Dates",
            severity=MetricSeverity.PASS,
            value=0,
            value_display="0",
            threshold_pass="0",
            threshold_warn=None,
            threshold_fail="≥ 1",
            tooltip=(
                "Count of tasks with actual dates beyond the status "
                "date or forecast dates earlier than the status date."
            ),
            authority="DCMA 14-point §9 (Invalid Dates)",
        ),
        _dcma_card(
            slug="dcma_resources",
            display_name="Resources",
            severity=MetricSeverity.PASS,
            value=87.0,
            value_display="87% loaded",
            threshold_pass="≥ 80% loaded",
            threshold_warn="60-80% loaded",
            threshold_fail="< 60% loaded",
            tooltip=(
                "Percentage of incomplete tasks carrying a non-zero "
                "resource assignment. Resource-loaded schedules "
                "support EVM analysis."
            ),
            authority="DCMA 14-point §10 (Resources)",
        ),
        _dcma_card(
            slug="dcma_missed_tasks",
            display_name="Missed Tasks",
            severity=MetricSeverity.PASS,
            value=0.4,
            value_display="0.4%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks whose actual or forecast finish "
                "is later than baseline finish."
            ),
            authority="DCMA 14-point §11 (Missed Tasks)",
        ),
        _dcma_card(
            slug="dcma_critical_path_test",
            display_name="Critical Path Test",
            severity=MetricSeverity.PASS,
            value="contiguous",
            value_display="contiguous",
            threshold_pass="contiguous to project finish",
            threshold_warn=None,
            threshold_fail="discontinuous",
            tooltip=(
                "Verifies a contiguous critical path exists from data "
                "date to project finish. Discontinuity invalidates CPM "
                "scheduling per DCMA."
            ),
            authority="DCMA 14-point §12 (Critical Path Test)",
        ),
        _dcma_card(
            slug="dcma_cpli",
            display_name="Critical Path Length Index",
            severity=MetricSeverity.PASS,
            value=1.02,
            value_display="1.02",
            threshold_pass="≥ 0.95",
            threshold_warn="0.85-0.95",
            threshold_fail="< 0.85",
            tooltip=(
                "Ratio of remaining critical-path duration plus "
                "remaining float to remaining critical-path duration. "
                "Values near 1.0 indicate realistic finish dates."
            ),
            authority="DCMA 14-point §13 (CPLI)",
        ),
        _dcma_card(
            slug="dcma_bei",
            display_name="Baseline Execution Index",
            severity=MetricSeverity.PASS,
            value=0.97,
            value_display="0.97",
            threshold_pass="≥ 0.95",
            threshold_warn="0.85-0.95",
            threshold_fail="< 0.85",
            tooltip=(
                "Ratio of tasks actually completed to tasks baselined "
                "to be completed by the status date."
            ),
            authority="DCMA 14-point §14 (BEI)",
        ),
        _critical_path_card(
            severity=MetricSeverity.PASS,
            value="312 days, finish 2027-03-15",
            value_display="312 days; project finish 2027-03-15",
        ),
        _avg_total_float_card(
            severity=MetricSeverity.PASS,
            value=18.4,
            value_display="18.4 days",
        ),
        _constraint_driven_card(
            severity=MetricSeverity.PASS,
            value=0,
            value_display="0",
        ),
    )


def _borderline_cards() -> tuple[MetricCard, ...]:
    return (
        _dcma_card(
            slug="dcma_logic",
            display_name="Logic Density",
            severity=MetricSeverity.PASS,
            value=96.1,
            value_display="96.1%",
            threshold_pass="≥ 95%",
            threshold_warn="90-95%",
            threshold_fail="< 90%",
            tooltip=(
                "Percentage of incomplete tasks with at least one "
                "predecessor and one successor."
            ),
            authority="DCMA 14-point §1 (Logic)",
        ),
        _dcma_card(
            slug="dcma_leads",
            display_name="Leads",
            severity=MetricSeverity.PASS,
            value=0,
            value_display="0",
            threshold_pass="0",
            threshold_warn=None,
            threshold_fail="≥ 1",
            tooltip="Count of relationships with negative lag.",
            authority="DCMA 14-point §2 (Leads)",
        ),
        _dcma_card(
            slug="dcma_lags",
            display_name="Lags",
            severity=MetricSeverity.PASS,
            value=4.6,
            value_display="4.6%",
            threshold_pass="≤ 5%",
            threshold_warn="5-10%",
            threshold_fail="> 10%",
            tooltip="Percentage of relationships with positive lag.",
            authority="DCMA 14-point §3 (Lags)",
        ),
        _dcma_card(
            slug="dcma_relationship_types",
            display_name="Relationship Types",
            severity=MetricSeverity.PASS,
            value=90.4,
            value_display="90.4% FS",
            threshold_pass="≥ 90% FS",
            threshold_warn="80-90% FS",
            threshold_fail="< 80% FS",
            tooltip=(
                "Percentage of relationships that are "
                "Finish-to-Start."
            ),
            authority="DCMA 14-point §4 (Relationship Types)",
        ),
        _dcma_card(
            slug="dcma_hard_constraints",
            display_name="Hard Constraints",
            severity=MetricSeverity.PASS,
            value=4.7,
            value_display="4.7%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of incomplete tasks with hard constraints."
            ),
            authority="DCMA 14-point §5 (Hard Constraints)",
        ),
        _dcma_card(
            slug="dcma_high_float",
            display_name="High Float",
            severity=MetricSeverity.PASS,
            value=4.9,
            value_display="4.9%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks with total float exceeding 44 "
                "working days."
            ),
            authority="DCMA 14-point §6 (High Float)",
        ),
        _dcma_card(
            slug="dcma_negative_float",
            display_name="Negative Float",
            severity=MetricSeverity.WARN,
            value=4.8,
            value_display="4.8%",
            threshold_pass="0%",
            threshold_warn=None,
            threshold_fail="> 0%",
            tooltip=(
                "Percentage of tasks with negative total float. Any "
                "negative float fails the DCMA-7 pass threshold."
            ),
            authority="DCMA 14-point §7 (Negative Float)",
        ),
        _dcma_card(
            slug="dcma_high_duration",
            display_name="High Duration",
            severity=MetricSeverity.PASS,
            value=4.4,
            value_display="4.4%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks with baseline duration exceeding "
                "44 working days."
            ),
            authority="DCMA 14-point §8 (High Duration)",
        ),
        _dcma_card(
            slug="dcma_invalid_dates",
            display_name="Invalid Dates",
            severity=MetricSeverity.PASS,
            value=0,
            value_display="0",
            threshold_pass="0",
            threshold_warn=None,
            threshold_fail="≥ 1",
            tooltip=(
                "Count of tasks with actual dates beyond the status "
                "date or forecast dates earlier than the status date."
            ),
            authority="DCMA 14-point §9 (Invalid Dates)",
        ),
        _dcma_card(
            slug="dcma_resources",
            display_name="Resources",
            severity=MetricSeverity.PASS,
            value=82.0,
            value_display="82% loaded",
            threshold_pass="≥ 80% loaded",
            threshold_warn="60-80% loaded",
            threshold_fail="< 60% loaded",
            tooltip=(
                "Percentage of incomplete tasks carrying a non-zero "
                "resource assignment."
            ),
            authority="DCMA 14-point §10 (Resources)",
        ),
        _dcma_card(
            slug="dcma_missed_tasks",
            display_name="Missed Tasks",
            severity=MetricSeverity.PASS,
            value=4.2,
            value_display="4.2%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks whose actual or forecast finish "
                "is later than baseline finish."
            ),
            authority="DCMA 14-point §11 (Missed Tasks)",
        ),
        _dcma_card(
            slug="dcma_critical_path_test",
            display_name="Critical Path Test",
            severity=MetricSeverity.PASS,
            value="contiguous",
            value_display="contiguous",
            threshold_pass="contiguous to project finish",
            threshold_warn=None,
            threshold_fail="discontinuous",
            tooltip=(
                "Verifies a contiguous critical path exists from data "
                "date to project finish."
            ),
            authority="DCMA 14-point §12 (Critical Path Test)",
        ),
        _dcma_card(
            slug="dcma_cpli",
            display_name="Critical Path Length Index",
            severity=MetricSeverity.PASS,
            value=0.96,
            value_display="0.96",
            threshold_pass="≥ 0.95",
            threshold_warn="0.85-0.95",
            threshold_fail="< 0.85",
            tooltip=(
                "Ratio of remaining critical-path duration plus "
                "remaining float to remaining critical-path duration."
            ),
            authority="DCMA 14-point §13 (CPLI)",
        ),
        _dcma_card(
            slug="dcma_bei",
            display_name="Baseline Execution Index",
            severity=MetricSeverity.WARN,
            value=0.91,
            value_display="0.91",
            threshold_pass="≥ 0.95",
            threshold_warn="0.85-0.95",
            threshold_fail="< 0.85",
            tooltip=(
                "Ratio of tasks actually completed to tasks baselined "
                "to be completed by the status date."
            ),
            authority="DCMA 14-point §14 (BEI)",
        ),
        _critical_path_card(
            severity=MetricSeverity.PASS,
            value="298 days, finish 2027-04-22",
            value_display="298 days; project finish 2027-04-22",
        ),
        _avg_total_float_card(
            severity=MetricSeverity.PASS,
            value=12.7,
            value_display="12.7 days",
        ),
        _constraint_driven_card(
            severity=MetricSeverity.WARN,
            value=6,
            value_display="6",
        ),
    )


def _manipulation_cards() -> tuple[MetricCard, ...]:
    return (
        _dcma_card(
            slug="dcma_logic",
            display_name="Logic Density",
            severity=MetricSeverity.PASS,
            value=95.4,
            value_display="95.4%",
            threshold_pass="≥ 95%",
            threshold_warn="90-95%",
            threshold_fail="< 90%",
            tooltip=(
                "Percentage of incomplete tasks with at least one "
                "predecessor and one successor."
            ),
            authority="DCMA 14-point §1 (Logic)",
        ),
        _dcma_card(
            slug="dcma_leads",
            display_name="Leads",
            severity=MetricSeverity.PASS,
            value=0,
            value_display="0",
            threshold_pass="0",
            threshold_warn=None,
            threshold_fail="≥ 1",
            tooltip="Count of relationships with negative lag.",
            authority="DCMA 14-point §2 (Leads)",
        ),
        _dcma_card(
            slug="dcma_lags",
            display_name="Lags",
            severity=MetricSeverity.WARN,
            value=7.2,
            value_display="7.2%",
            threshold_pass="≤ 5%",
            threshold_warn="5-10%",
            threshold_fail="> 10%",
            tooltip="Percentage of relationships with positive lag.",
            authority="DCMA 14-point §3 (Lags)",
        ),
        _dcma_card(
            slug="dcma_relationship_types",
            display_name="Relationship Types",
            severity=MetricSeverity.PASS,
            value=89.6,
            value_display="89.6% FS",
            threshold_pass="≥ 90% FS",
            threshold_warn="80-90% FS",
            threshold_fail="< 80% FS",
            tooltip=(
                "Percentage of relationships that are "
                "Finish-to-Start."
            ),
            authority="DCMA 14-point §4 (Relationship Types)",
        ),
        _dcma_card(
            slug="dcma_hard_constraints",
            display_name="Hard Constraints",
            severity=MetricSeverity.FAIL,
            value=8.7,
            value_display="8.7%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of incomplete tasks with hard constraints. "
                "Elevated hard constraints can mask slip and override "
                "logic-driven scheduling."
            ),
            authority="DCMA 14-point §5 (Hard Constraints)",
        ),
        _dcma_card(
            slug="dcma_high_float",
            display_name="High Float",
            severity=MetricSeverity.PASS,
            value=4.0,
            value_display="4.0%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks with total float exceeding 44 "
                "working days."
            ),
            authority="DCMA 14-point §6 (High Float)",
        ),
        _dcma_card(
            slug="dcma_negative_float",
            display_name="Negative Float",
            severity=MetricSeverity.FAIL,
            value=11.2,
            value_display="11.2%",
            threshold_pass="0%",
            threshold_warn=None,
            threshold_fail="> 0%",
            tooltip=(
                "Percentage of tasks with negative total float. Any "
                "negative float means the schedule cannot complete on "
                "time without recovery."
            ),
            authority="DCMA 14-point §7 (Negative Float)",
        ),
        _dcma_card(
            slug="dcma_high_duration",
            display_name="High Duration",
            severity=MetricSeverity.PASS,
            value=4.6,
            value_display="4.6%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks with baseline duration exceeding "
                "44 working days."
            ),
            authority="DCMA 14-point §8 (High Duration)",
        ),
        _dcma_card(
            slug="dcma_invalid_dates",
            display_name="Invalid Dates",
            severity=MetricSeverity.PASS,
            value=0,
            value_display="0",
            threshold_pass="0",
            threshold_warn=None,
            threshold_fail="≥ 1",
            tooltip=(
                "Count of tasks with actual dates beyond the status "
                "date or forecast dates earlier than the status date."
            ),
            authority="DCMA 14-point §9 (Invalid Dates)",
        ),
        _dcma_card(
            slug="dcma_resources",
            display_name="Resources",
            severity=MetricSeverity.WARN,
            value=72.0,
            value_display="72% loaded",
            threshold_pass="≥ 80% loaded",
            threshold_warn="60-80% loaded",
            threshold_fail="< 60% loaded",
            tooltip=(
                "Percentage of incomplete tasks carrying a non-zero "
                "resource assignment."
            ),
            authority="DCMA 14-point §10 (Resources)",
        ),
        _dcma_card(
            slug="dcma_missed_tasks",
            display_name="Missed Tasks",
            severity=MetricSeverity.WARN,
            value=8.6,
            value_display="8.6%",
            threshold_pass="< 5%",
            threshold_warn="5-10%",
            threshold_fail="≥ 10%",
            tooltip=(
                "Percentage of tasks whose actual or forecast finish "
                "is later than baseline finish."
            ),
            authority="DCMA 14-point §11 (Missed Tasks)",
        ),
        _dcma_card(
            slug="dcma_critical_path_test",
            display_name="Critical Path Test",
            severity=MetricSeverity.PASS,
            value="contiguous",
            value_display="contiguous",
            threshold_pass="contiguous to project finish",
            threshold_warn=None,
            threshold_fail="discontinuous",
            tooltip=(
                "Verifies a contiguous critical path exists from data "
                "date to project finish."
            ),
            authority="DCMA 14-point §12 (Critical Path Test)",
        ),
        _dcma_card(
            slug="dcma_cpli",
            display_name="Critical Path Length Index",
            severity=MetricSeverity.WARN,
            value=0.88,
            value_display="0.88",
            threshold_pass="≥ 0.95",
            threshold_warn="0.85-0.95",
            threshold_fail="< 0.85",
            tooltip=(
                "Ratio of remaining critical-path duration plus "
                "remaining float to remaining critical-path duration."
            ),
            authority="DCMA 14-point §13 (CPLI)",
        ),
        _dcma_card(
            slug="dcma_bei",
            display_name="Baseline Execution Index",
            severity=MetricSeverity.FAIL,
            value=0.78,
            value_display="0.78",
            threshold_pass="≥ 0.95",
            threshold_warn="0.85-0.95",
            threshold_fail="< 0.85",
            tooltip=(
                "Ratio of tasks actually completed to tasks baselined "
                "to be completed by the status date."
            ),
            authority="DCMA 14-point §14 (BEI)",
        ),
        _critical_path_card(
            severity=MetricSeverity.PASS,
            value="284 days, finish 2027-06-30",
            value_display="284 days; project finish 2027-06-30",
        ),
        _avg_total_float_card(
            severity=MetricSeverity.PASS,
            value=9.1,
            value_display="9.1 days",
        ),
        _constraint_driven_card(
            severity=MetricSeverity.FAIL,
            value=23,
            value_display="23",
        ),
    )


# ----------------------------------------------------------------------
# Sparkline factories per scenario
# ----------------------------------------------------------------------


def _healthy_sparklines() -> tuple[Sparkline, ...]:
    return (
        Sparkline(
            slug="dcma_bei",
            points=(0.94, 0.95, 0.96, 0.96, 0.97, 0.97),
            label=(
                "Baseline Execution Index over last 6 status periods"
            ),
            text_summary=(
                "BEI improved from 0.94 to 0.97 over 6 periods."
            ),
        ),
        Sparkline(
            slug="dcma_logic",
            points=(98.4, 98.6, 98.8, 99.0, 99.1, 99.2),
            label="Logic density over last 6 status periods",
            text_summary=(
                "Trended up from 98.4% to 99.2% over 6 periods."
            ),
        ),
        Sparkline(
            slug="critical_path_length",
            points=(320.0, 318.0, 316.0, 314.0, 313.0, 312.0),
            label="Critical path length over last 6 status periods",
            text_summary=(
                "Critical path shortened from 320 to 312 days over "
                "6 periods."
            ),
        ),
        Sparkline(
            slug="average_total_float",
            points=(20.1, 19.6, 19.2, 18.9, 18.6, 18.4),
            label="Average total float over last 6 status periods",
            text_summary=(
                "Average total float held steady near 18.4 days "
                "over 6 periods."
            ),
        ),
    )


def _borderline_sparklines() -> tuple[Sparkline, ...]:
    return (
        Sparkline(
            slug="dcma_high_float",
            points=(3.4, 3.8, 4.2, 4.4, 4.7, 4.9),
            label="High float percentage over last 6 status periods",
            text_summary=(
                "High float rose from 3.4% to 4.9% over 6 periods."
            ),
        ),
        Sparkline(
            slug="dcma_negative_float",
            points=(0.0, 0.8, 1.6, 2.4, 3.6, 4.8),
            label="Negative float percentage over last 6 status periods",
            text_summary=(
                "Negative float increased from 0% to 4.8% over 6 "
                "periods."
            ),
        ),
        Sparkline(
            slug="dcma_bei",
            points=(0.96, 0.95, 0.94, 0.93, 0.92, 0.91),
            label=(
                "Baseline Execution Index over last 6 status periods"
            ),
            text_summary=(
                "BEI declined from 0.96 to 0.91 over 6 periods."
            ),
        ),
        Sparkline(
            slug="constraint_driven_successors",
            points=(2.0, 3.0, 4.0, 5.0, 5.0, 6.0),
            label=(
                "Constraint-driven successor count over last 6 "
                "status periods"
            ),
            text_summary=(
                "Constraint-driven successor count rose from 2 to 6 "
                "over 6 periods."
            ),
        ),
    )


def _manipulation_sparklines() -> tuple[Sparkline, ...]:
    return (
        Sparkline(
            slug="dcma_bei",
            points=(0.94, 0.91, 0.87, 0.84, 0.81, 0.78),
            label=(
                "Baseline Execution Index over last 6 status periods"
            ),
            text_summary=(
                "BEI collapsed from 0.94 to 0.78 over 6 periods, with "
                "the steepest drop in the last two periods."
            ),
        ),
        Sparkline(
            slug="dcma_hard_constraints",
            points=(3.6, 4.1, 5.2, 6.4, 7.5, 8.7),
            label="Hard constraints percentage over last 6 status periods",
            text_summary=(
                "Hard constraints rose from 3.6% to 8.7% over 6 "
                "periods."
            ),
        ),
        Sparkline(
            slug="dcma_negative_float",
            points=(2.1, 3.6, 5.4, 7.8, 9.6, 11.2),
            label="Negative float percentage over last 6 status periods",
            text_summary=(
                "Negative float climbed from 2.1% to 11.2% over 6 "
                "periods."
            ),
        ),
        Sparkline(
            slug="constraint_driven_successors",
            points=(4.0, 6.0, 9.0, 13.0, 18.0, 23.0),
            label=(
                "Constraint-driven successor count over last 6 status "
                "periods"
            ),
            text_summary=(
                "Constraint-driven successor count grew from 4 to 23 "
                "over 6 periods, with the steepest rise in the last "
                "two periods."
            ),
        ),
    )


# ----------------------------------------------------------------------
# Pair-analysis presentation fixture (series_comparison_for_many)
# ----------------------------------------------------------------------


def _synthetic_project_finishes(
    period_a_status_date: datetime,
    period_b_status_date: datetime,
) -> tuple[datetime, datetime]:
    """Derive one pair's tz-aware project finishes from its anchors.

    Period B's finish slips relative to Period A's so the pair panel
    has a non-zero finish delta to render; the same two datetimes feed
    the mock finish ``FieldDelta`` so the receipt reads as "the project
    finish moved because this task's finish slipped".
    """
    return (
        period_a_status_date + _SYNTHETIC_PROJECT_FINISH_OFFSET,
        period_b_status_date
        + _SYNTHETIC_PROJECT_FINISH_OFFSET
        + _SYNTHETIC_PROJECT_FINISH_SLIP,
    )


def _mock_comparator_result(
    period_a_status_date: datetime,
    period_b_status_date: datetime,
) -> ComparatorResult:
    """Fixed comparator receipts for one mock pair.

    Shapes mirror what :func:`app.engine.comparator.compare_schedules`
    emits on a real window so the later pair view can render comparator
    receipts without knowing which provider is active: one deleted
    link, one added link, one matched link with a lag change, plus two
    matched tasks — a slack erosion (4800 -> 0 minutes, i.e. joined the
    critical path) and a finish slip. Non-``MATCHED`` rows always carry
    empty ``field_deltas``, matching producer behaviour (a structural
    add / delete already carries its field values on the underlying
    snapshot). Only the VALUES are mock.
    """
    finish_a, finish_b = _synthetic_project_finishes(
        period_a_status_date, period_b_status_date
    )
    return ComparatorResult(
        period_a_status_date=period_a_status_date,
        period_b_status_date=period_b_status_date,
        task_deltas=(
            TaskDelta(
                unique_id=12,
                presence=TaskPresence.MATCHED,
                period_a_name="Mock Task 12",
                period_b_name="Mock Task 12",
                field_deltas=(
                    FieldDelta(
                        field_name="total_slack_minutes",
                        period_a_value=4800,
                        period_b_value=0,
                        delta_type=DeltaType.VALUE_CHANGE,
                    ),
                ),
                is_legitimate_actual=False,
            ),
            TaskDelta(
                unique_id=19,
                presence=TaskPresence.MATCHED,
                period_a_name="Mock Task 19",
                period_b_name="Mock Task 19",
                field_deltas=(
                    FieldDelta(
                        field_name="finish",
                        period_a_value=finish_a,
                        period_b_value=finish_b,
                        delta_type=DeltaType.VALUE_CHANGE,
                    ),
                ),
                is_legitimate_actual=False,
            ),
        ),
        relationship_deltas=(
            RelationshipDelta(
                predecessor_unique_id=106,
                successor_unique_id=135,
                presence=RelationshipPresence.DELETED_FROM_A,
                field_deltas=(),
            ),
            RelationshipDelta(
                predecessor_unique_id=131,
                successor_unique_id=142,
                presence=RelationshipPresence.ADDED_IN_B,
                field_deltas=(),
            ),
            RelationshipDelta(
                predecessor_unique_id=48,
                successor_unique_id=56,
                presence=RelationshipPresence.MATCHED,
                field_deltas=(
                    FieldDelta(
                        field_name="lag_minutes",
                        period_a_value=0,
                        period_b_value=480,
                        delta_type=DeltaType.VALUE_CHANGE,
                    ),
                ),
            ),
        ),
        added_task_uids=frozenset(),
        deleted_task_uids=frozenset(),
        matched_task_count=2,
    )


def _mock_manipulation_summary() -> ManipulationScoringSummary:
    """The all-zero scoring summary — an all-clean window scores 0."""
    return ManipulationScoringSummary(
        total_score=0,
        uid_count_high=0,
        uid_count_medium=0,
        uid_count_low=0,
        uid_count_joined_primary=0,
        uid_count_eroding_toward_primary=0,
        uid_count_stable=0,
        uid_count_recovering=0,
        per_uid_results=(),
    )


# ----------------------------------------------------------------------
# Provider
# ----------------------------------------------------------------------


class MockMetricsProvider:
    """Synthetic-data provider used until the real parser ships.

    Stateless. Pure function of ``(file_id, original_filename)``;
    does not consult the FileStore. The view layer is responsible for
    verifying ``file_id`` is in the active session before calling
    :meth:`metrics_for`.
    """

    def is_available(self) -> bool:
        return False

    def metrics_for(
        self,
        *,
        file_id: str,
        original_filename: str,
    ) -> DashboardMetrics:
        if not isinstance(file_id, str) or not _FILE_ID_RE.match(file_id):
            raise ValueError(
                "file_id must be a 32-character lowercase hex string."
            )
        if not isinstance(original_filename, str) or not original_filename:
            raise ValueError("original_filename must be a non-empty string.")

        scenario_index = int(file_id[:8], 16) % 3
        scenario = SCENARIOS[scenario_index]

        if scenario == SCENARIO_HEALTHY:
            health = HealthScore(
                score=88,
                tier=HealthTier.HEALTHY,
                headline=HEALTHY_HEADLINE,
            )
            cards = _healthy_cards()
            sparklines = _healthy_sparklines()
            summary = HEALTHY_SUMMARY
        elif scenario == SCENARIO_BORDERLINE:
            health = HealthScore(
                score=64,
                tier=HealthTier.AT_RISK,
                headline=BORDERLINE_HEADLINE,
            )
            cards = _borderline_cards()
            sparklines = _borderline_sparklines()
            summary = BORDERLINE_SUMMARY
        else:
            health = HealthScore(
                score=38,
                tier=HealthTier.CRITICAL,
                headline=MANIPULATION_HEADLINE,
            )
            cards = _manipulation_cards()
            sparklines = _manipulation_sparklines()
            summary = MANIPULATION_SUMMARY

        return DashboardMetrics(
            file_id=file_id,
            original_filename=original_filename,
            generated_at=datetime.now(tz=UTC),
            parser_available=False,
            mock_scenario=scenario,
            health=health,
            cards=cards,
            sparklines=sparklines,
            executive_summary=summary,
        )

    def metrics_for_many(
        self,
        files: Sequence[tuple[str, str]],
    ) -> DashboardSeries:
        """Wrap each file's synthetic metrics in one ordered series.

        Mirrors the real provider's surface (so a multi-file view can
        call either) without consulting the FileStore: every file is run
        through :meth:`metrics_for` and wrapped in a successful
        :class:`ScheduleSnapshot`. The mock carries no real status dates,
        so each snapshot is dated with a synthetic, strictly-increasing
        tz-aware status date (``_SYNTHETIC_STATUS_DATE_BASE`` plus one day
        per file index) — distinct and orderable so the
        :class:`DashboardSeries` non-decreasing-status_date invariant
        always holds and the snapshots stay in the supplied file order.
        """
        snapshots = tuple(
            ScheduleSnapshot(
                file_id=file_id,
                original_filename=original_filename,
                status_date=_SYNTHETIC_STATUS_DATE_BASE + timedelta(days=index),
                metrics=self.metrics_for(
                    file_id=file_id,
                    original_filename=original_filename,
                ),
                error=None,
            )
            for index, (file_id, original_filename) in enumerate(files)
        )
        return DashboardSeries(
            snapshots=snapshots,
            generated_at=datetime.now(tz=UTC),
            file_count=len(files),
            warnings=(),
        )

    def series_comparison_for_many(
        self,
        files: Sequence[tuple[str, str]],
    ) -> SeriesComparison:
        """Pair consecutive synthetic snapshots into a deterministic fixture.

        Pairs are consecutive status-date windows per BUILD-PLAN §2.9;
        Period A = earlier snapshot. The mock runs no engine and parses
        nothing: each pair's anchors reuse the SAME synthetic
        strictly-increasing status-date scheme :meth:`metrics_for_many`
        assigns (``_SYNTHETIC_STATUS_DATE_BASE`` plus one day per file
        index), so snapshot panels and pair panels agree file-for-file.
        N files yield N - 1 success pairs (fewer than two files yield
        zero pairs), each carrying the fixed comparator receipts and
        the all-zero manipulation summary so every pair-panel visual
        state is reachable in a single demo. Deterministic: identical
        inputs produce identical output modulo ``generated_at``.
        """
        for file_id, original_filename in files:
            if not isinstance(file_id, str) or not _FILE_ID_RE.match(file_id):
                raise ValueError(
                    "file_id must be a 32-character lowercase hex string."
                )
            if not isinstance(original_filename, str) or not original_filename:
                raise ValueError(
                    "original_filename must be a non-empty string."
                )

        pairs: list[SnapshotPairAnalysis] = []
        for index in range(len(files) - 1):
            file_id_a, filename_a = files[index]
            file_id_b, filename_b = files[index + 1]
            anchor_a = _SYNTHETIC_STATUS_DATE_BASE + timedelta(days=index)
            anchor_b = _SYNTHETIC_STATUS_DATE_BASE + timedelta(days=index + 1)
            finish_a, finish_b = _synthetic_project_finishes(anchor_a, anchor_b)
            pairs.append(
                SnapshotPairAnalysis(
                    period_a_file_id=file_id_a,
                    period_a_original_filename=filename_a,
                    period_b_file_id=file_id_b,
                    period_b_original_filename=filename_b,
                    period_a_status_date=anchor_a,
                    period_b_status_date=anchor_b,
                    period_a_project_finish=finish_a,
                    period_b_project_finish=finish_b,
                    comparator_result=_mock_comparator_result(anchor_a, anchor_b),
                    manipulation_summary=_mock_manipulation_summary(),
                    error=None,
                )
            )
        return SeriesComparison(
            pairs=tuple(pairs),
            excluded=(),
            generated_at=datetime.now(tz=UTC),
            pair_count=len(pairs),
            warnings=(),
        )


__all__ = [
    "BORDERLINE_HEADLINE",
    "BORDERLINE_SUMMARY",
    "HEALTHY_HEADLINE",
    "HEALTHY_SUMMARY",
    "MANIPULATION_HEADLINE",
    "MANIPULATION_SUMMARY",
    "MockMetricsProvider",
    "SCENARIOS",
    "SCENARIO_BORDERLINE",
    "SCENARIO_HEALTHY",
    "SCENARIO_MANIPULATION",
]
