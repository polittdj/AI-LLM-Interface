"""Unit tests for DCMA Metric 13 (CPLI) — corrected total-float contract.

CPLI = (CPL_minutes + project_total_float_minutes) / CPL_minutes, where
CPL is the working-time critical-path length from the data date to the
project-finish sink and project_total_float is that sink's total slack
(0 when unconstrained, negative when the CP runs past a deadline).

Coverage: on-track PASS (CPLI 1.0), deadline-driven negative-float FAIL
(CPLI 0.8), indicator-only WARN (empty critical path; non-positive CPL),
CPMResult=None raises, threshold override, mutation-invariance, and the
calendar / status-date fallbacks. The old baseline-variance and
no-baseline-coverage cases are obsolete under the corrected contract and
were removed — CPLI no longer reads any baseline field (see
TestWarnCases for the replacement WARN coverage).

Every expected value is an independent hand-computed literal (the
working-minute math is documented in the fixture docstrings); none are
produced by calling the production helpers under test.
"""

from __future__ import annotations

import dataclasses

import pytest

from app.engine.result import CPMResult, TaskCPMResult
from app.metrics import MetricOptions, Severity
from app.metrics.critical_path_length_index import CPLIMetric, run_cpli
from app.metrics.exceptions import MissingCPMResultError
from app.models.calendar import Calendar
from app.models.schedule import Schedule
from app.models.task import Task
from tests._utils import cpm_result_snapshot
from tests.fixtures.metric_schedules import (
    ANCHOR,
    cpli_on_track_schedule,
    cpli_slip_fail_schedule,
)


class TestOnTrack:
    def test_on_track_schedule_passes_with_cpli_1_0(self) -> None:
        sched, cpm = cpli_on_track_schedule()
        r = run_cpli(sched, cpm)
        assert r.severity is Severity.PASS
        # CP total float is 0 → CPLI = (CPL + 0) / CPL = 1.0 exactly.
        assert r.computed_value == 1.0

    def test_offender_row_carries_cpli_evidence(self) -> None:
        sched, cpm = cpli_on_track_schedule()
        r = run_cpli(sched, cpm)
        assert len(r.offenders) == 1
        assert "CPLI=" in r.offenders[0].value
        assert "critical_path_length" in r.offenders[0].value


class TestDeadlineFail:
    def test_negative_float_to_deadline_yields_cpli_below_threshold(
        self,
    ) -> None:
        sched, cpm = cpli_slip_fail_schedule()
        r = run_cpli(sched, cpm)
        assert r.severity is Severity.FAIL
        # CPL = 4800 min (10 WD); project_total_float = -960 min (-2 WD)
        # → CPLI = (4800 - 960) / 4800 = 0.8 exactly.
        assert r.computed_value == pytest.approx(0.8, abs=1e-9)
        assert r.computed_value < 0.95


class TestWarnCases:
    """Indicator-only WARN paths under the corrected contract.

    Replaces the obsolete 'no baseline coverage' WARN test — CPLI no
    longer consumes a baseline, so that case cannot occur. The valid
    WARN cases are now an empty critical path (no finish endpoint to
    resolve) and a non-positive working-time CPL (the finish endpoint
    is at or before the data date).
    """

    def test_empty_critical_path_warns(self) -> None:
        sched, cpm = cpli_on_track_schedule()
        empty = dataclasses.replace(cpm, critical_path_uids=frozenset())
        r = run_cpli(sched, empty)
        assert r.severity is Severity.WARN
        assert r.computed_value is None
        assert "endpoint" in r.notes

    def test_nonpositive_cpl_warns(self) -> None:
        # Finish endpoint's early_finish == the data date → CPL = 0 →
        # non-positive → WARN. Hand-built CPM keeps the geometry explicit.
        sched = Schedule(
            project_calendar_hours_per_day=8.0,
            name="cpli_zero_cpl",
            status_date=ANCHOR,
            project_start=ANCHOR,
            tasks=[
                Task(
                    unique_id=1,
                    task_id=1,
                    name="M",
                    duration_minutes=0,
                    is_milestone=True,
                )
            ],
            calendars=[Calendar(name="Standard")],
        )
        cpm = CPMResult(
            tasks={
                1: TaskCPMResult(
                    unique_id=1, early_finish=ANCHOR, total_slack_minutes=0
                )
            },
            critical_path_uids=frozenset({1}),
            project_start=ANCHOR,
        )
        r = run_cpli(sched, cpm)
        assert r.severity is Severity.WARN
        assert r.computed_value is None
        assert "non-positive" in r.notes


class TestMissingCPMResult:
    def test_none_raises(self) -> None:
        sched, _ = cpli_on_track_schedule()
        with pytest.raises(MissingCPMResultError):
            run_cpli(sched, None)


class TestOverride:
    def test_override_changes_verdict(self) -> None:
        sched, cpm = cpli_slip_fail_schedule()
        r = run_cpli(
            sched,
            cpm,
            options=MetricOptions(cpli_threshold_value=0.5),
        )
        # 0.8 >= 0.5 → PASS under the override (default 0.95 → FAIL).
        assert r.severity is Severity.PASS
        assert r.threshold.is_overridden is True


class TestMutationInvariance:
    def test_schedule_unchanged(self) -> None:
        sched, cpm = cpli_slip_fail_schedule()
        before = sched.model_dump_json()
        run_cpli(sched, cpm)
        assert sched.model_dump_json() == before

    def test_cpm_result_unchanged(self) -> None:
        sched, cpm = cpli_slip_fail_schedule()
        before = cpm_result_snapshot(cpm)
        run_cpli(sched, cpm)
        assert cpm_result_snapshot(cpm) == before


class TestProvenance:
    def test_metric_id_and_direction(self) -> None:
        sched, cpm = cpli_on_track_schedule()
        r = run_cpli(sched, cpm)
        assert r.metric_id == "DCMA-13"
        assert r.threshold.direction == ">="
        assert r.threshold.value == 0.95


class TestBaseMetricWrapper:
    def test_class_form_matches_functional(self) -> None:
        sched, cpm = cpli_on_track_schedule()
        assert run_cpli(sched, cpm) == CPLIMetric().run(sched, cpm_result=cpm)


class TestEdgeCases:
    def test_calendar_fallback_when_name_mismatches(self) -> None:
        # default_calendar_name points at a missing calendar → the
        # working-minute helper falls back to the first calendar and the
        # result is still computed.
        sched, cpm = cpli_on_track_schedule()
        mutated = sched.model_copy(
            update={"default_calendar_name": "Nonexistent"}
        )
        r = run_cpli(mutated, cpm)
        assert r.computed_value == 1.0

    def test_status_date_absent_falls_back_to_cpm_project_start(self) -> None:
        # No status_date on the schedule → CPL anchors on
        # cpm_result.project_start; the on-track CP still yields CPLI 1.0.
        sched, cpm = cpli_on_track_schedule()
        mutated = sched.model_copy(update={"status_date": None})
        r = run_cpli(mutated, cpm)
        assert r.computed_value == 1.0
        assert r.severity is Severity.PASS
