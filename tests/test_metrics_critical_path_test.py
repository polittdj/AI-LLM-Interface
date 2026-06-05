"""Unit tests for DCMA Metric 12 — Critical Path Test, reimplemented as
the DECM 06A401a constraint-vs-driving set-difference.

``X = constraint_cp - driving`` where ``constraint_cp`` is the
total-float critical set (``CPMResult.critical_path_uids``, TS<=0) and
``driving`` is the set of nodes the driving-path tracer reaches from the
project-finish Focus Point. PASS iff ``X`` is empty; a non-empty ``X``
flags constraint-faked criticality.

Coverage: clean PASS (constraint set == driving set), hard-constraint
FAIL (a MUST_FINISH_ON pin lands a task on the total-float path but off
the driving path), the three indicator-only WARN paths (no critical
path, unresolvable finish, untraceable driving path), CPMResult=None
raises, provenance/threshold parity, the class-form wrapper, and
mutation invariance on both Schedule and CPMResult.
"""

from __future__ import annotations

import pytest

from app.metrics import Severity
from app.metrics.critical_path_test import (
    CriticalPathTestMetric,
    run_critical_path_test,
)
from app.metrics.exceptions import MissingCPMResultError
from tests._utils import cpm_result_snapshot
from tests.fixtures.metric_schedules import (
    cpt_clean_pass_schedule,
    cpt_empty_critical_path_schedule,
    cpt_hard_constraint_fail_schedule,
    cpt_uncomputable_driving_path_schedule,
    cpt_unresolvable_finish_schedule,
)


class TestPass:
    def test_constraint_set_equals_driving_set_passes(self) -> None:
        sched, cpm = cpt_clean_pass_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.PASS
        assert r.numerator == 1
        assert r.denominator == 1
        assert r.computed_value == 100.0
        assert r.offenders == ()


class TestFail:
    def test_hard_constraint_off_driving_path_fails(self) -> None:
        sched, cpm = cpt_hard_constraint_fail_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.FAIL
        assert r.numerator == 0
        assert r.denominator == 1
        assert r.computed_value == 0.0

    def test_offender_is_exactly_the_pinned_task(self) -> None:
        sched, cpm = cpt_hard_constraint_fail_schedule()
        r = run_critical_path_test(sched, cpm)
        # Task 2 is pinned by MUST_FINISH_ON onto the total-float
        # critical path but is not on the driving path to the finish.
        assert [o.unique_id for o in r.offenders] == [2]
        assert r.offenders[0].value.startswith(
            "TS<=0 (constraint critical) but not on driving/longest path"
        )
        assert "not on the driving path: [2]" in r.notes


class TestWarn:
    def test_empty_critical_path_warns(self) -> None:
        sched, cpm = cpt_empty_critical_path_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.WARN
        assert r.computed_value is None
        assert r.offenders == ()
        assert "no critical path" in r.notes

    def test_unresolvable_finish_warns(self) -> None:
        sched, cpm = cpt_unresolvable_finish_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.WARN
        assert r.computed_value is None
        assert "endpoint not resolvable" in r.notes

    def test_uncomputable_driving_path_warns(self) -> None:
        # Non-empty critical set but a dateless CPMResult: the tracer
        # raises DrivingPathError, which the metric catches → WARN (it
        # must never let an engine exception escape into the provider).
        sched, cpm = cpt_uncomputable_driving_path_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.severity is Severity.WARN
        assert r.computed_value is None


class TestMissingCPMResult:
    def test_none_raises_missing_cpm_result_error(self) -> None:
        sched, _ = cpt_clean_pass_schedule()
        with pytest.raises(MissingCPMResultError):
            run_critical_path_test(sched, None)


class TestProvenance:
    def test_metric_id_and_structural_direction(self) -> None:
        sched, cpm = cpt_clean_pass_schedule()
        r = run_critical_path_test(sched, cpm)
        assert r.metric_id == "DCMA-12"
        assert r.threshold.direction == "structural-pass-fail"
        assert r.threshold.value == 1.0


class TestMutationInvariance:
    def test_schedule_unchanged(self) -> None:
        sched, cpm = cpt_hard_constraint_fail_schedule()
        before = sched.model_dump_json()
        run_critical_path_test(sched, cpm)
        assert sched.model_dump_json() == before

    def test_cpm_result_unchanged(self) -> None:
        sched, cpm = cpt_hard_constraint_fail_schedule()
        before = cpm_result_snapshot(cpm)
        run_critical_path_test(sched, cpm)
        assert cpm_result_snapshot(cpm) == before


class TestBaseMetricWrapper:
    def test_class_form_matches_functional(self) -> None:
        sched, cpm = cpt_clean_pass_schedule()
        a = run_critical_path_test(sched, cpm)
        b = CriticalPathTestMetric().run(sched, cpm_result=cpm)
        assert a == b
