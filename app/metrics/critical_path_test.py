"""DCMA Metric 12 — Critical Path Test (DECM 06A401a set-difference).

**Formula** (``dcma-14-point-assessment §4.12``; DECM metric
``06A401a``):

Compare the two ways of naming a "critical" task and report the tasks
the two methods disagree on:

* **Constraint-method critical set** — every task the total-float CPM
  pass marks critical (``total_slack_minutes <= 0``). The M4 engine
  publishes this as ``CPMResult.critical_path_uids``.
* **Driving / longest-path critical set** — the tasks the M10
  driving-path tracer reaches walking backward from the project-finish
  Focus Point (``trace_driving_path(..., PROJECT_FINISH).nodes``).
  These are critical because they actually drive the finish.

Let ``X = constraint_cp - driving`` — the tasks that are critical by
total float but are **not** on the driving path. The metric PASSes iff
``X`` is empty. A non-empty ``X`` is the 06A401a signal: a task is
total-float-critical only because a hard constraint or a float artefact
pins it there, not because it drives the project finish ("constraint-
faked criticality").

**Relationship to the canonical DCMA probe.** DCMA's hand procedure
adds +600 working days to a critical task's remaining duration,
re-runs CPM on a copy, and checks the finish moves by the full delay.
That mutation-based probe is the equivalent **manual** cross-check
(skill §4.12); Phase 1 ships the automated 06A401a set-difference,
which reaches the same forensic question — does the total-float
critical path coincide with the path that actually drives the finish?
— from ``CPMResult`` plus one read-only driving-path trace, with no
schedule mutation.

**Result encoding.** Binary pass/fail via ``MetricResult`` with:

* ``numerator=1, denominator=1`` and ``computed_value=100.0`` on PASS;
  ``numerator=0, denominator=1`` and ``computed_value=0.0`` on FAIL.
* One :class:`~app.metrics.base.Offender` per UID in ``X`` on FAIL,
  each carrying the constraint-faked-criticality value string.
* ``threshold.direction="structural-pass-fail"`` so downstream
  consumers switch on the structural case without comparing floats;
  ``threshold.value=1.0`` and ``threshold.is_overridden=False`` because
  CPT has no numeric threshold. The threshold metadata is unchanged
  from the prior structural implementation (the 14-metric
  threshold-parity guard depends on it).

**Indicator-only WARN.** The metric returns a WARN
(``computed_value=None``) rather than raising when the comparison
cannot be made: when there is no critical path at all (no ``TS<=0``
tasks), when the project-finish Focus Point cannot be resolved
(:class:`~app.engine.exceptions.FocusPointError`), or when the
driving-path trace cannot materialise the finish node because the CPM
pass left it without dates / skipped it as a cycle participant
(:class:`~app.engine.exceptions.DrivingPathError`). Catching both
engine errors keeps the metric safe inside the dispatch provider,
which surfaces only declared ``MetricError`` subclasses.

**Mutation invariance.** The metric reads ``CPMResult.critical_path_uids``
and traces the driving path read-only; no copy, no rebuild
(BUILD-PLAN §3.5; ``tests/_utils.cpm_result_snapshot``).
"""

from __future__ import annotations

from app.engine.driving_path import trace_driving_path
from app.engine.driving_path_types import FocusPointAnchor
from app.engine.exceptions import DrivingPathError, FocusPointError
from app.engine.result import CPMResult
from app.metrics.base import (
    BaseMetric,
    MetricResult,
    Offender,
    Severity,
    ThresholdConfig,
)
from app.metrics.exceptions import MissingCPMResultError
from app.metrics.options import MetricOptions
from app.models.schedule import Schedule

_METRIC_ID = "DCMA-12"
_METRIC_NAME = "Critical Path Test"
_SOURCE_SKILL = "dcma-14-point-assessment §4.12"
_SOURCE_DECM = (
    "DECM sheet Metrics, Guideline 6 — Critical Path Test "
    "(structural zero-slack chain; DECM does not publish a row, "
    "threshold is binary pass/fail per DCMA protocol)"
)


def _threshold_config() -> ThresholdConfig:
    return ThresholdConfig(
        value=1.0,
        direction="structural-pass-fail",
        source_skill_section=_SOURCE_SKILL,
        source_decm_row=_SOURCE_DECM,
        is_overridden=False,
    )


def _warn(threshold: ThresholdConfig, notes: str) -> MetricResult:
    """Build the indicator-only WARN result (shared shape)."""
    return MetricResult(
        metric_id=_METRIC_ID,
        metric_name=_METRIC_NAME,
        severity=Severity.WARN,
        threshold=threshold,
        numerator=0,
        denominator=1,
        offenders=(),
        computed_value=None,
        notes=notes,
    )


def run_critical_path_test(
    schedule: Schedule,
    cpm_result: CPMResult | None = None,
    options: MetricOptions | None = None,
) -> MetricResult:
    """Compute DCMA Metric 12 (Critical Path Test) as DECM 06A401a.

    Raises :class:`~app.metrics.exceptions.MissingCPMResultError`
    when ``cpm_result is None`` — the metric cannot compute without
    engine output. See the module docstring for the constraint-vs-
    driving set-difference and the WARN (not-computable) cases.
    """
    # options unused today — reserved for future CPT knobs; accept it
    # to match the metric calling convention without invoking
    # MetricOptions validation.
    del options
    if cpm_result is None:
        raise MissingCPMResultError(_METRIC_ID)

    threshold = _threshold_config()

    # Constraint-method critical set: every task the total-float pass
    # marks critical (TS <= 0), as published by the engine.
    constraint_cp = set(cpm_result.critical_path_uids)
    if not constraint_cp:
        return _warn(
            threshold,
            "critical path test not computable: no critical path "
            "(no TS<=0 tasks on the total-float pass)",
        )

    # Driving / longest-path critical set: the tasks the driving-path
    # tracer reaches walking back from the project-finish Focus Point.
    # Both engine errors mean the comparison cannot be made — return an
    # indicator-only WARN rather than letting an engine exception escape
    # into the MetricError-only dispatch provider.
    try:
        dp = trace_driving_path(schedule, FocusPointAnchor.PROJECT_FINISH, cpm_result)
        driving = set(dp.nodes.keys())
    except FocusPointError:
        return _warn(
            threshold,
            "critical path test not computable: project finish "
            "endpoint not resolvable",
        )
    except DrivingPathError:
        return _warn(
            threshold,
            "critical path test not computable: project-finish driving "
            "path not traceable (CPM forward/backward-pass dates "
            "unavailable for the finish node)",
        )

    # 06A401a: tasks on the constraint critical path that are NOT on the
    # driving / longest path.
    x_uids = sorted(constraint_cp - driving)
    if not x_uids:
        return MetricResult(
            metric_id=_METRIC_ID,
            metric_name=_METRIC_NAME,
            severity=Severity.PASS,
            threshold=threshold,
            numerator=1,
            denominator=1,
            offenders=(),
            computed_value=100.0,
            notes=(
                "critical path test passed: the total-float critical "
                "set is contained in the driving/longest path (X=0)"
            ),
        )

    tasks_by_uid = {t.unique_id: t for t in schedule.tasks}
    offenders = tuple(
        Offender(
            unique_id=uid,
            name=tasks_by_uid[uid].name if uid in tasks_by_uid else "",
            value=(
                "TS<=0 (constraint critical) but not on driving/longest "
                "path — possible constraint-faked criticality"
            ),
        )
        for uid in x_uids
    )
    return MetricResult(
        metric_id=_METRIC_ID,
        metric_name=_METRIC_NAME,
        severity=Severity.FAIL,
        threshold=threshold,
        numerator=0,
        denominator=1,
        offenders=offenders,
        computed_value=0.0,
        notes=(
            f"{len(x_uids)} task(s) on the total-float critical path are "
            f"not on the driving path: {x_uids}"
        ),
    )


class CriticalPathTestMetric(BaseMetric):
    """Class wrapper around :func:`run_critical_path_test`.

    Exposes the CPMResult argument as a keyword to match the M6
    High-Float / Negative-Float wrapper convention.
    """

    metric_id = _METRIC_ID
    metric_name = _METRIC_NAME
    source_skill_section = _SOURCE_SKILL
    source_decm_row = _SOURCE_DECM

    def run(
        self,
        schedule: Schedule,
        options: MetricOptions | None = None,
        cpm_result: CPMResult | None = None,
    ) -> MetricResult:
        return run_critical_path_test(schedule, cpm_result, options)
