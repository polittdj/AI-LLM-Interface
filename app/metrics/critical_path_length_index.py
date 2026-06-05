"""DCMA Metric 13 — Critical Path Length Index (CPLI).

**Formula** (corrected total-float convention — DCMA / RonWinter 2011,
``dcma-14-point-assessment §4.13``):

    CPLI = (CPL_minutes + project_total_float_minutes) / CPL_minutes

    threshold = ≥ 0.95 (configurable via
                MetricOptions.cpli_threshold_value).

Where:

* ``CPL_minutes`` is the **working-time** length of the critical path
  from the data date to the project finish, measured on the project
  default calendar with
  :func:`app.engine.calendar_math.working_minutes_between` — i.e.
  computed identically to how the CPM engine measures every duration
  and slack, so the ratio is unit-consistent. "from" =
  :attr:`Schedule.status_date` if present, else
  :attr:`CPMResult.project_start`; "to" = the early finish of the
  project-finish sink (the critical-path task carrying the latest
  :attr:`TaskCPMResult.early_finish`).
* ``project_total_float_minutes`` is the **binding** (minimum) total
  slack across the critical-path tasks that co-finish at that latest
  ``early_finish`` (:attr:`TaskCPMResult.total_slack_minutes`). The CPM
  engine emits total slack in **working minutes** (``cpm.py`` computes it
  with ``working_minutes_between``), the same unit as ``CPL_minutes``.
  Because the engine puts every task with ``total_slack_minutes <= 0`` on
  the critical path (``cpm.py``), two co-finishing critical tasks can
  carry **different** total slack — e.g. one terminal behind a hard
  finish deadline (negative float) and a parallel terminal that is not
  (zero float). Taking the minimum binds CPLI to the worst deadline at the
  co-finish and prevents a false PASS when a parallel terminal is behind a
  deadline. It is ``0`` when no co-finishing critical task is constrained
  and **negative** when any of them runs past a hard finish deadline (a
  must-finish / no-later-than constraint earlier than the calculated early
  finish).

A schedule on track to its data-date-relative finish, with no deadline
pressure, carries zero total float on the critical path → CPLI = 1.0.
Negative total float (the CP is behind a deadline) drives CPLI below
1.0; the lower the ratio, the deeper the compression required to
recover. A CPLI above 1.0 reflects positive float to the deadline.

**No baseline dependence.** Unlike the superseded baseline-variance
formula, CPLI is computed purely from the CPM result and the project
calendar. It does **not** read :attr:`Task.baseline_start` /
:attr:`Task.baseline_finish`, :attr:`Schedule.project_finish`, or any
helper in :mod:`app.metrics.baseline`.

**Indicator-only WARN.** When the project-finish endpoint cannot be
resolved (the critical path is empty, or no critical task carries an
``early_finish``), when the data date is unavailable (no
:attr:`Schedule.status_date` and no :attr:`CPMResult.project_start` to
anchor the critical-path length on), or when ``CPL_minutes <= 0`` (the
endpoint finishes at or before the data date), the metric returns an
indicator-only :class:`~app.metrics.base.MetricResult` with
``severity=Severity.WARN`` and ``computed_value=None`` and an explanatory
``notes`` string. It does **not** raise per BUILD-PLAN §§2.15, 3.7.

**CPMResult required.** ``cpm_result is None`` raises
:class:`~app.metrics.exceptions.MissingCPMResultError`.

**Forensic read.** Per ``§4.13``: "CPLI is the single most sensitive
lagging indicator of programmatic compression. A drop from 1.02 to
0.94 across two periods is a more serious finding than a drop from
1.50 to 1.40, even though the delta is smaller." Metric 13 is read
in trend; the offender list is by design a single row (the critical
path itself) carrying evidence fields rather than a drill-down of
individual tasks.
"""

from __future__ import annotations

from app.engine.calendar_math import working_minutes_between
from app.engine.duration import minutes_to_working_days
from app.engine.result import CPMResult, TaskCPMResult
from app.metrics.base import (
    BaseMetric,
    MetricResult,
    Offender,
    Severity,
    ThresholdConfig,
)
from app.metrics.exceptions import MissingCPMResultError
from app.metrics.options import MetricOptions
from app.models.calendar import Calendar
from app.models.schedule import Schedule

_METRIC_ID = "DCMA-13"
_METRIC_NAME = "Critical Path Length Index"
_SOURCE_SKILL = "dcma-14-point-assessment §4.13"
_SOURCE_DECM = (
    "DECM sheet Metrics, Guideline 6 — Critical Path Length Index "
    "(CPLI); threshold ≥ 0.95"
)


def _default_calendar(schedule: Schedule) -> Calendar:
    """Resolve the project default calendar the way the CPM engine does
    (:func:`app.engine.cpm._find_calendar`): match
    :attr:`Schedule.default_calendar_name`, else fall back to the first
    calendar, else synthesize a ``Standard`` calendar. Using the same
    calendar the engine ran on keeps the working-minute CPL consistent
    with the engine-emitted ``total_slack_minutes``."""
    for cal in schedule.calendars:
        if cal.name == schedule.default_calendar_name:
            return cal
    if schedule.calendars:
        return schedule.calendars[0]
    return Calendar(name=schedule.default_calendar_name or "Standard")


def _project_finish_endpoint(cpm_result: CPMResult) -> TaskCPMResult | None:
    """Return a representative critical-path project-finish task — one of
    the critical-path tasks carrying the latest ``early_finish``.

    Returns ``None`` when the critical path is empty or no critical task
    carries an ``early_finish``. Ties on ``early_finish`` are broken by the
    largest ``unique_id`` purely for determinism (so the finish milestone
    wins over a co-finishing predecessor regardless of frozenset iteration
    order). The returned task supplies only the endpoint ``early_finish``
    — identical across every tie — and the offender-row ``unique_id``; it
    does **not** supply the project total float. Co-finishing critical
    tasks may carry **different** total slack (the engine puts every task
    with ``total_slack_minutes <= 0`` on the critical path), so the binding
    project total float is the MINIMUM across the co-finishing ties — see
    :func:`_binding_total_float` — not the slack at this representative
    task."""
    candidates = [
        cpm_result.tasks[uid]
        for uid in cpm_result.critical_path_uids
        if uid in cpm_result.tasks
        and cpm_result.tasks[uid].early_finish is not None
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda t: (t.early_finish, t.unique_id))


def _binding_total_float(
    cpm_result: CPMResult, endpoint: TaskCPMResult
) -> int:
    """Return the binding (minimum) total slack across the critical-path
    tasks that co-finish with ``endpoint`` — those sharing its latest
    ``early_finish``.

    The CPM engine puts every task with ``total_slack_minutes <= 0`` on the
    critical path (``app/engine/cpm.py``), so two critical-path tasks can
    tie on the latest ``early_finish`` while carrying **different** total
    slack — e.g. one co-finishing terminal behind a hard finish deadline
    (negative float) and a parallel co-finishing terminal that is not (zero
    float). The project total float at the co-finish is the worst
    (minimum) of those ties, the binding deadline — **not** the value at
    whichever tied task owns the largest ``unique_id``. Taking the minimum
    prevents a false PASS when a parallel terminal is behind a deadline.

    ``endpoint`` is itself a critical-path task carrying that
    ``early_finish``, so the minimum is taken over a non-empty set."""
    return min(
        cpm_result.tasks[uid].total_slack_minutes
        for uid in cpm_result.critical_path_uids
        if uid in cpm_result.tasks
        and cpm_result.tasks[uid].early_finish == endpoint.early_finish
    )


def _threshold_config(opts: MetricOptions) -> ThresholdConfig:
    return ThresholdConfig(
        value=opts.cpli_threshold_value,
        direction=">=",
        source_skill_section=_SOURCE_SKILL,
        source_decm_row=_SOURCE_DECM,
        is_overridden=opts.cpli_threshold_value != 0.95,
    )


def _warn(threshold: ThresholdConfig, note: str) -> MetricResult:
    """Build the indicator-only WARN result (no computed value)."""
    return MetricResult(
        metric_id=_METRIC_ID,
        metric_name=_METRIC_NAME,
        severity=Severity.WARN,
        threshold=threshold,
        numerator=0,
        denominator=0,
        offenders=(),
        computed_value=None,
        notes=note,
    )


def run_cpli(
    schedule: Schedule,
    cpm_result: CPMResult | None = None,
    options: MetricOptions | None = None,
) -> MetricResult:
    """Compute DCMA Metric 13 (CPLI).

    See module docstring for the corrected total-float formula, the
    units, and the WARN / missing-CPM behaviour.
    """
    if cpm_result is None:
        raise MissingCPMResultError(_METRIC_ID)

    opts = options if options is not None else MetricOptions()
    threshold = _threshold_config(opts)

    endpoint = _project_finish_endpoint(cpm_result)
    if endpoint is None or endpoint.early_finish is None:
        return _warn(
            threshold,
            "critical-path finish endpoint could not be resolved "
            "(empty critical path or no dated critical-path task); CPLI "
            "not computable (dcma-14-point-assessment §4.13)",
        )

    start_anchor = (
        schedule.status_date
        if schedule.status_date is not None
        else cpm_result.project_start
    )
    if start_anchor is None:
        return _warn(
            threshold,
            "data date unavailable (no status_date and no CPM "
            "project_start); CPLI not computable",
        )

    cal = _default_calendar(schedule)
    cpl_minutes = working_minutes_between(start_anchor, endpoint.early_finish, cal)
    if cpl_minutes <= 0:
        return _warn(
            threshold,
            "critical-path working-minute length is non-positive "
            "(project-finish endpoint at or before the data date); CPLI "
            "not computable",
        )

    project_total_float_minutes = _binding_total_float(cpm_result, endpoint)
    numerator = cpl_minutes + project_total_float_minutes
    denominator = cpl_minutes

    cpli = numerator / denominator
    severity = (
        Severity.PASS if cpli >= opts.cpli_threshold_value else Severity.FAIL
    )

    hpd = cal.hours_per_day
    cpl_wd = minutes_to_working_days(cpl_minutes, hours_per_day=hpd)
    tf_wd = minutes_to_working_days(
        project_total_float_minutes, hours_per_day=hpd
    )

    # Single-row offender carrying the evidence fields. On PASS the
    # offender list is still populated — the single row acts as the
    # transparency record per BUILD-PLAN §6 AC bar #3. The narrative
    # layer renders it as the critical-path summary. ``unique_id`` is the
    # project-finish sink UID so the row traces back to a concrete task.
    offenders = (
        Offender(
            unique_id=endpoint.unique_id,
            name="critical path",
            value=(
                f"CPLI={cpli:.4f}; "
                f"critical_path_length={cpl_wd:.2f} WD; "
                f"project_total_float={tf_wd:.2f} WD"
            ),
        ),
    )

    return MetricResult(
        metric_id=_METRIC_ID,
        metric_name=_METRIC_NAME,
        severity=severity,
        threshold=threshold,
        numerator=numerator,
        denominator=denominator,
        offenders=offenders,
        computed_value=cpli,
        notes=(
            f"CPLI = (critical_path_length + project_total_float) / "
            f"critical_path_length = {cpli:.4f}; "
            f"critical_path_length={cpl_wd:.2f} WD, "
            f"project_total_float={tf_wd:.2f} WD"
        ),
    )


class CPLIMetric(BaseMetric):
    """Class wrapper around :func:`run_cpli`."""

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
        return run_cpli(schedule, cpm_result, options)
