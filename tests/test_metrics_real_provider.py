"""Unit tests for ``app.metrics.dashboard.real_provider`` — M13b Block 1a.

Covers AM18 §2.26 acceptance criteria 1a-1 … 1a-8. The provider is
parser-independent: every fixture is a synthetic :class:`Schedule` +
:class:`CPMResult` built inline (no parsed .mpp content —
``cui-compliance-constraints §2e``).
"""

from __future__ import annotations

import dataclasses
import pathlib

import pytest

from app.engine.result import CPMResult, TaskCPMResult
from app.metrics.base import MetricResult, Severity
from app.metrics.dashboard.real_provider import RealMetricsProvider
from app.models.calendar import Calendar
from app.models.relation import Relation
from app.models.schedule import Schedule
from app.models.task import Task

_CANONICAL_KEYS = {f"DCMA-{i}" for i in range(1, 15)}
_VALID_SEVERITIES = {Severity.PASS, Severity.WARN, Severity.FAIL, Severity.ERROR}


def _make_schedule_and_cpm() -> tuple[Schedule, CPMResult]:
    """Compact synthetic Schedule + CPMResult for provider dispatch.

    Rich enough that all 14 DCMA ``run_*`` functions return a finding
    (PASS / WARN / FAIL) without raising, and that the CPM-consuming
    metrics (DCMA-6/7/12/13) read real CPM content: UID 2 carries high
    float (21125 min ≈ 44.01 WD) and UID 3 carries negative float
    (-480 min), so High Float and Negative Float exercise the
    ``cpm_result.tasks`` lookups rather than passing vacuously.

    Synthetic only — no parsed .mpp data (``cui-compliance-constraints
    §2e``).
    """
    tasks = [
        Task(
            unique_id=100,
            task_id=100,
            name="Start",
            duration_minutes=0,
            is_milestone=True,
        ),
        Task(unique_id=1, task_id=1, name="T1", duration_minutes=480),
        Task(unique_id=2, task_id=2, name="T2", duration_minutes=480),
        Task(unique_id=3, task_id=3, name="T3", duration_minutes=480),
        Task(
            unique_id=200,
            task_id=200,
            name="Finish",
            duration_minutes=0,
            is_milestone=True,
        ),
    ]
    relations = [
        Relation(predecessor_unique_id=100, successor_unique_id=1),
        Relation(predecessor_unique_id=1, successor_unique_id=2),
        Relation(predecessor_unique_id=2, successor_unique_id=3),
        Relation(predecessor_unique_id=3, successor_unique_id=200),
    ]
    schedule = Schedule(
        project_calendar_hours_per_day=8.0,
        name="real_provider_fixture",
        tasks=tasks,
        relations=relations,
        calendars=[Calendar(name="Standard")],
    )
    cpm = CPMResult(
        tasks={
            100: TaskCPMResult(unique_id=100, total_slack_minutes=0),
            1: TaskCPMResult(unique_id=1, total_slack_minutes=0),
            2: TaskCPMResult(unique_id=2, total_slack_minutes=21125),
            3: TaskCPMResult(unique_id=3, total_slack_minutes=-480),
            200: TaskCPMResult(unique_id=200, total_slack_minutes=0),
        },
    )
    return schedule, cpm


def test_provider_returns_14_canonical_keys() -> None:
    """AC 1a-1 — exactly the 14 canonical "DCMA-N" keys, no more."""
    schedule, cpm = _make_schedule_and_cpm()
    results = RealMetricsProvider().provide(schedule, cpm, None)
    assert set(results.keys()) == _CANONICAL_KEYS
    assert len(results) == 14


def test_provider_values_are_metricresults_with_valid_severity() -> None:
    """AC 1a-2 — every value is a MetricResult with a valid Severity."""
    schedule, cpm = _make_schedule_and_cpm()
    results = RealMetricsProvider().provide(schedule, cpm, None)
    for value in results.values():
        assert isinstance(value, MetricResult)
        assert isinstance(value.severity, Severity)
        assert value.severity in _VALID_SEVERITIES


def test_provider_mutation_invariance() -> None:
    """AC 1a-3 — provide() does not mutate the Schedule or CPMResult.

    The fixture triggers CPM-consuming metrics (UID 2 high float, UID 3
    negative float), so the read-only contract is exercised on the
    CPMResult, not just the Schedule. Snapshot pattern inline per §2.26
    (no conftest helper).
    """
    schedule, cpm = _make_schedule_and_cpm()
    schedule_before = schedule.model_dump_json()
    cpm_before = dataclasses.asdict(cpm)

    results = RealMetricsProvider().provide(schedule, cpm, None)
    # Confirm a CPM-consuming metric actually ran (read cpm content)
    # rather than erroring — otherwise the invariant would be vacuous.
    assert results["DCMA-6"].severity is not Severity.ERROR

    assert schedule.model_dump_json() == schedule_before
    assert dataclasses.asdict(cpm) == cpm_before


def test_provider_graceful_error() -> None:
    """AC 1a-4 — a declared MetricError surfaces as Severity.ERROR.

    With ``cpm_result=None`` the CPM-consuming High Float metric raises
    MissingCPMResultError; provide() surfaces it as a fully-populated
    ERROR result instead of re-raising.
    """
    schedule, _ = _make_schedule_and_cpm()
    results = RealMetricsProvider().provide(schedule, None, None)

    r6 = results["DCMA-6"]
    assert r6.severity == Severity.ERROR
    assert r6.metric_id == "DCMA-6"
    assert r6.metric_name == "High Float"
    assert r6.numerator == 0
    assert r6.denominator == 0
    assert r6.offenders == ()
    assert r6.computed_value is None
    assert "DCMA-6" in r6.notes
    assert "MissingCPMResultError" in r6.notes
    assert r6.threshold is not None


def test_only_cpm_metrics_error_without_cpm() -> None:
    """AC 1a-4 corollary — with cpm_result=None exactly the four
    CPM-consuming metrics error; the other ten still produce findings."""
    schedule, _ = _make_schedule_and_cpm()
    results = RealMetricsProvider().provide(schedule, None, None)
    errored = {mid for mid, r in results.items() if r.severity is Severity.ERROR}
    assert errored == {"DCMA-6", "DCMA-7", "DCMA-12", "DCMA-13"}


def test_provider_propagates_unexpected_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC 1a-5 — undeclared exceptions propagate; provide() must not be
    misread as 'swallow ALL exceptions'.

    A RuntimeError (not a MetricError) raised inside a ``run_*`` must
    propagate out of provide() per §2.26. The provider binds the
    ``run_*`` names via ``from ... import``, so the patch targets the
    provider's own namespace (not ``app.metrics.logic``); ``_build_specs``
    re-reads that global on each call.
    """
    schedule, cpm = _make_schedule_and_cpm()

    def _boom(*args: object, **kwargs: object) -> MetricResult:
        raise RuntimeError("synthetic non-MetricError failure")

    monkeypatch.setattr("app.metrics.dashboard.real_provider.run_logic", _boom)
    with pytest.raises(RuntimeError, match="synthetic non-MetricError failure"):
        RealMetricsProvider().provide(schedule, cpm, None)


def test_no_severity_error_in_metric_modules() -> None:
    """AC 1a-6 grep-style guard — "Severity.ERROR" appears only in
    base.py (enum home) and dashboard/real_provider.py (sole emitter).

    Freezes the invariant: no individual metric module may emit
    Severity.ERROR. Walks app/metrics/ recursively.

    severity_bridge.py is permitted because it CONSUMES Severity.ERROR
    as a mapping key (engine→contract bridge) and never emits it; the
    invariant pins the sole EMITTER (real_provider.py).
    """
    metrics_root = pathlib.Path(__file__).resolve().parents[1] / "app" / "metrics"
    allowed = {
        metrics_root / "base.py",
        metrics_root / "dashboard" / "real_provider.py",
        metrics_root / "dashboard" / "severity_bridge.py",
    }
    offenders = [
        str(path)
        for path in sorted(metrics_root.rglob("*.py"))
        if path not in allowed and "Severity.ERROR" in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"Severity.ERROR found outside allowed modules: {offenders}"


def test_provider_exported_from_dashboard_package() -> None:
    """STEP 3b — the dashboard package re-exports RealMetricsProvider
    beside the existing M13a exports (extension, not replacement)."""
    from app.metrics import dashboard

    assert dashboard.RealMetricsProvider is RealMetricsProvider
    assert "RealMetricsProvider" in dashboard.__all__
    # Existing M13a exports preserved.
    assert {"MetricsProvider", "MockMetricsProvider", "get_active_provider"} <= set(
        dashboard.__all__
    )
