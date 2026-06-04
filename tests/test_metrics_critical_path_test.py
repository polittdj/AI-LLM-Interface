"""Unit tests for DCMA Metric 12 (Critical Path Test, structural) —
M7 Block 4.

Coverage: linear PASS, gap FAIL with evidence, parallel-critical
branches, CPMResult=None raises, missing endpoints indicator-only,
mutation invariance on both Schedule and CPMResult (per §3.5 /
BUILD-PLAN recommendation for Metric 12).
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.engine.result import CPMResult, TaskCPMResult
from app.metrics import Severity
from app.metrics.critical_path_test import (
    CriticalPathTestMetric,
    run_critical_path_test,
)
from app.metrics.exceptions import MissingCPMResultError
from app.models.calendar import Calendar
from app.models.relation import Relation
from app.models.schedule import Schedule
from app.models.task import Task
from tests._utils import cpm_result_snapshot
from tests.fixtures.metric_schedules import (
    ANCHOR,
    cpt_finish_not_critical_schedule,
    cpt_gap_fail_schedule,
    cpt_linear_pass_schedule,
    cpt_no_endpoints_schedule,
    cpt_parallel_critical_paths_schedule,
)


class TestLinearPass:
    def test_simple_linear_schedule_passes(self) -> None:
        sched, cpm = cpt_linear_pass_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.PASS
        assert r.numerator == 1
        assert r.denominator == 1
        assert r.computed_value == 100.0
        assert r.offenders == ()

    def test_notes_mention_start_and_finish_uids(self) -> None:
        sched, cpm = cpt_linear_pass_schedule()
        r = run_critical_path_test(sched, cpm)
        assert "start_uid=100" in r.notes
        assert "finish_uid=200" in r.notes


class TestGapFail:
    def test_float_break_in_middle_fails(self) -> None:
        sched, cpm = cpt_gap_fail_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.FAIL
        assert r.numerator == 0
        assert r.computed_value == 0.0

    def test_gap_evidence_identifies_the_gap_task(self) -> None:
        sched, cpm = cpt_gap_fail_schedule()
        r = run_critical_path_test(sched, cpm)
        # T4 is the first backward-walk task whose only predecessor
        # (T3) is non-critical.
        gap_uids = {o.unique_id for o in r.offenders}
        assert 4 in gap_uids


class TestParallelCriticalPaths:
    def test_parallel_branches_both_pass(self) -> None:
        sched, cpm = cpt_parallel_critical_paths_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.PASS
        assert r.numerator == 1


class TestMissingCPMResult:
    def test_none_raises_missing_cpm_result_error(self) -> None:
        sched, _ = cpt_linear_pass_schedule()
        with pytest.raises(MissingCPMResultError):
            run_critical_path_test(sched, None)


class TestStructuralEndpoints:
    def test_schedule_without_milestones_uses_structural_endpoints(self) -> None:
        # Pre-change this fixture WARNed (no bracketing milestones).
        # Endpoint detection is now structural: task 1 is the only
        # source, task 2 the only sink, and the critical 1→2 chain
        # connects them — so the metric resolves real endpoints and
        # PASSes instead of returning the indicator-only WARN.
        sched, cpm = cpt_no_endpoints_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.PASS
        assert r.numerator == 1
        assert r.denominator == 1
        assert r.computed_value == 100.0
        assert r.offenders == ()
        assert "start_uid=1" in r.notes
        assert "finish_uid=2" in r.notes


class TestFinishNotCritical:
    def test_finish_milestone_with_positive_slack_fails(self) -> None:
        sched, cpm = cpt_finish_not_critical_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.FAIL
        gap_uids = {o.unique_id for o in r.offenders}
        assert 200 in gap_uids
        assert r.offenders[0].value.startswith("project finish milestone")


class TestMutationInvariance:
    def test_schedule_unchanged(self) -> None:
        sched, cpm = cpt_gap_fail_schedule()
        before = sched.model_dump_json()
        run_critical_path_test(sched, cpm)
        assert sched.model_dump_json() == before

    def test_cpm_result_unchanged(self) -> None:
        sched, cpm = cpt_gap_fail_schedule()
        before = cpm_result_snapshot(cpm)
        run_critical_path_test(sched, cpm)
        assert cpm_result_snapshot(cpm) == before


class TestProvenance:
    def test_metric_id_and_structural_direction(self) -> None:
        sched, cpm = cpt_linear_pass_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.metric_id == "DCMA-12"
        assert r.threshold.direction == "structural-pass-fail"
        assert r.threshold.value == 1.0


class TestBaseMetricWrapper:
    def test_class_form_matches_functional(self) -> None:
        sched, cpm = cpt_linear_pass_schedule()
        a = run_critical_path_test(sched, cpm)
        b = CriticalPathTestMetric().run(sched, cpm_result=cpm)
        assert a == b


def _milestone_preferred_start_schedule() -> tuple[Schedule, CPMResult]:
    """Two no-predecessor sources compete for the start endpoint: a
    plain task (uid 10) with the *earlier* early_start and a start
    milestone (uid 100) with a later one. Both feed T1 → Finish and
    every task is critical, so the chain resolves. The milestone-first
    tie-break must keep uid 100 as the start endpoint despite uid 10's
    earlier date."""
    tasks = [
        Task(
            unique_id=100,
            task_id=100,
            name="Start",
            duration_minutes=0,
            is_milestone=True,
        ),
        Task(unique_id=10, task_id=10, name="EarlyTask", duration_minutes=480),
        Task(unique_id=1, task_id=1, name="T1", duration_minutes=480),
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
        Relation(predecessor_unique_id=10, successor_unique_id=1),
        Relation(predecessor_unique_id=1, successor_unique_id=200),
    ]
    sched = Schedule(
        project_calendar_hours_per_day=8.0,
        name="cpt_milestone_preferred_start",
        project_start=ANCHOR,
        tasks=tasks,
        relations=relations,
        calendars=[Calendar(name="Standard")],
    )
    # uid 10 (plain) starts earliest; the start milestone uid 100 later.
    early = {
        10: ANCHOR,
        100: ANCHOR + timedelta(days=5),
        1: ANCHOR + timedelta(days=6),
        200: ANCHOR + timedelta(days=7),
    }
    cpm = CPMResult(
        tasks={
            uid: TaskCPMResult(
                unique_id=uid,
                total_slack_minutes=0,
                on_critical_path=True,
                early_start=early[uid],
            )
            for uid in (100, 10, 1, 200)
        },
        critical_path_uids=frozenset({100, 10, 1, 200}),
    )
    return sched, cpm


class TestMilestonePreference:
    def test_milestone_start_beats_earlier_plain_source(self) -> None:
        # uid 10 (plain) has an earlier early_start than the start
        # milestone uid 100; the milestone-first tie-break must still
        # report uid 100 as the start endpoint.
        sched, cpm = _milestone_preferred_start_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.PASS
        assert "start_uid=100" in r.notes
