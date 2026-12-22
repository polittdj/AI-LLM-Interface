"""No figure counts an inactive task (``BUILD-PLAN.md §2.32``)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.documents.schedule_text import schedule_sections
from app.engine import compute_cpm
from app.engine.comparator import compare_schedules
from app.metrics.base import MetricResult
from app.metrics.baseline_execution_index import run_bei
from app.metrics.dashboard.real_metrics_builder import build_dashboard_metrics
from app.metrics.dashboard.real_provider import RealMetricsProvider
from app.metrics.high_duration import run_high_duration
from app.metrics.high_float import run_high_float
from app.metrics.logic import run_logic
from app.metrics.missed_tasks import run_missed_tasks
from app.models.calendar import Calendar
from app.models.enums import ConstraintType, RelationType
from app.models.relation import Relation
from app.models.schedule import Schedule
from app.models.task import Task
from app.overlay.nasa_overlay import (
    apply_rolling_wave_window_check,
    apply_schedule_margin_exclusion,
)
from app.web.dashboard_render import _task_receipts

ANCHOR = datetime(2026, 4, 20, 8, 0, tzinfo=UTC)
STATUS = datetime(2026, 4, 22, 8, 0, tzinfo=UTC)
LATER = datetime(2026, 5, 20, 8, 0, tzinfo=UTC)
DAY = 480


def _task(uid: int, days: float = 1, **fields) -> Task:
    values = {
        "unique_id": uid,
        "task_id": uid,
        "name": f"T{uid}",
        "duration_minutes": int(days * DAY),
        "baseline_start": ANCHOR,
        "baseline_finish": LATER,
        "resource_count": 1,
    }
    return Task(**(values | fields))


def _link(pred: int, succ: int, **fields) -> Relation:
    return Relation(predecessor_unique_id=pred, successor_unique_id=succ, **fields)


def _schedule(tasks: list[Task], relations: list[Relation], **fields) -> Schedule:
    values = {
        "project_calendar_hours_per_day": 8.0,
        "project_start": ANCHOR,
        "status_date": STATUS,
        "calendars": [Calendar(name="Standard")],
    }
    return Schedule(tasks=tasks, relations=relations, **(values | fields))


# Six active tasks in a chain between two milestones. Task 2 was due by the
# status date and is done, so Metrics 11 and 14 have something to divide by.
_TASKS = [
    _task(1, 0, is_milestone=True),
    _task(
        2,
        baseline_finish=ANCHOR,
        percent_complete=100,
        actual_start=ANCHOR,
        actual_finish=STATUS,
    ),
    *[_task(uid, 5) for uid in range(3, 7)],
    _task(7, 0, is_milestone=True),
]
_LINKS = [_link(uid, uid + 1) for uid in range(1, 7)]

# One bad task per metric: what an inactive task must not contribute.
_JUNK: dict[str, tuple[dict, list[Relation]]] = {
    "DCMA-1": ({}, []),
    "DCMA-2": ({}, [_link(3, 90, lag_minutes=-DAY)]),
    "DCMA-3": ({}, [_link(3, 90, lag_minutes=DAY)]),
    "DCMA-4": ({}, [_link(3, 90, relation_type=RelationType.SS)]),
    "DCMA-5": (
        {"constraint_type": ConstraintType.MUST_START_ON, "constraint_date": LATER},
        [],
    ),
    "DCMA-6": ({"days": 100}, [_link(6, 90)]),
    "DCMA-7": (
        {"constraint_type": ConstraintType.FINISH_NO_LATER_THAN, "constraint_date": ANCHOR},
        [_link(6, 90)],
    ),
    "DCMA-8": ({"days": 100}, []),
    "DCMA-9": ({"actual_start": LATER}, []),
    "DCMA-10": ({"resource_count": 0}, []),
    "DCMA-11": ({"baseline_finish": ANCHOR}, []),
    "DCMA-12": (
        {"constraint_type": ConstraintType.FINISH_NO_LATER_THAN, "constraint_date": ANCHOR},
        [],
    ),
    "DCMA-13": (
        {"days": 100, "constraint_type": ConstraintType.FINISH_NO_LATER_THAN,
         "constraint_date": LATER},
        [_link(6, 90)],
    ),
    "DCMA-14": ({"baseline_finish": ANCHOR}, []),
}


def _with_junk(metric_id: str, *, is_active: bool) -> Schedule:
    fields, links = _JUNK[metric_id]
    fields = dict(fields)
    junk = _task(90, fields.pop("days", 1), is_active=is_active, **fields)
    return _schedule([*_TASKS, junk], [*_LINKS, *links])


def _figures(schedule: Schedule, metric_id: str) -> MetricResult:
    result = RealMetricsProvider().provide(schedule, compute_cpm(schedule))[metric_id]
    return replace(result, notes="")


@pytest.mark.parametrize("metric_id", _JUNK)
def test_an_inactive_task_changes_no_metric(metric_id: str) -> None:
    clean = _figures(_schedule(_TASKS, _LINKS), metric_id)

    assert _figures(_with_junk(metric_id, is_active=False), metric_id) == clean


@pytest.mark.parametrize("metric_id", _JUNK)
def test_the_same_task_would_change_that_metric_if_it_were_active(metric_id) -> None:
    """Otherwise the test above passes with nothing excluded."""
    clean = _figures(_schedule(_TASKS, _LINKS), metric_id)
    counted = _figures(_with_junk(metric_id, is_active=True), metric_id)

    assert counted != clean


def test_missing_a_baseline_on_an_inactive_task_does_not_disable_two_metrics() -> None:
    """Project does not baseline inactive tasks, so they often have none."""
    off = _task(90, is_active=False, baseline_start=None, baseline_finish=None)
    schedule = _schedule([*_TASKS, off], _LINKS)

    assert run_missed_tasks(schedule).denominator == 1
    assert run_bei(schedule).computed_value == 1.0


def test_cutting_late_work_from_the_plan_is_reported_with_the_better_score() -> None:
    late = [
        _task(90, baseline_finish=ANCHOR, is_active=False),
        _task(91, baseline_finish=ANCHOR, is_active=False),
        # Neither metric ever counted these two, so nothing was cut.
        _task(92, baseline_finish=ANCHOR, is_active=False, is_summary=True),
        _task(93, baseline_finish=ANCHOR, is_active=False, is_milestone=True),
    ]
    schedule = _schedule([*_TASKS, *late], _LINKS)
    note = "2 inactive task(s) baselined to finish by the status date are left out"

    assert run_missed_tasks(schedule).numerator == 0
    assert note in run_missed_tasks(schedule).notes
    assert note in run_bei(schedule).notes
    # Also when nothing is left to divide by, where the result is a pass.
    only_late = _schedule([_task(3), *late], [])
    assert note in run_missed_tasks(only_late).notes
    assert note in run_bei(only_late).notes
    assert "inactive" not in run_bei(_schedule(_TASKS, _LINKS)).notes


def test_an_open_end_that_shows_a_link_in_project_is_explained() -> None:
    # Task 5 is open in the file itself, so there is nothing to explain.
    schedule = _schedule(
        [_task(1), _task(2, is_active=False), _task(3), _task(4), _task(5)],
        [_link(1, 2), _link(2, 3), _link(3, 4), _link(5, 4)],
    )
    result = run_logic(schedule)

    assert [(o.unique_id, o.value) for o in result.offenders] == [
        (1, "missing_predecessor_and_successor"),
        (3, "missing_predecessor"),
        (4, "missing_successor"),
        (5, "missing_predecessor"),
    ]
    assert result.notes.startswith("2 of these have a link in the file")
    assert result.notes.endswith("[1, 3]")


def test_chat_and_the_metric_name_the_same_open_ends() -> None:
    """Two surfaces answering one question drift apart (``§8.1o``)."""
    schedule = _schedule(
        [_task(1), _task(2, is_active=False), _task(3), _task(4)],
        [_link(1, 2), _link(2, 3), _link(3, 4)],
    )
    text = "\n".join(s.text for s in schedule_sections(schedule, reader="test"))
    offenders = run_logic(schedule).offenders
    for word in ("predecessor", "successor"):
        (line,) = [
            row
            for row in text.splitlines()
            if row.startswith(f"- Tasks with no {word} link of their own")
        ]
        named = ", ".join(f"UID {o.unique_id}" for o in offenders if word in o.value)
        assert line.endswith(f". {named}")


def test_the_nasa_rules_leave_inactive_tasks_out() -> None:
    margin = _task(90, 100, is_active=False, is_schedule_margin=True)
    wave = _task(91, is_active=False, is_rolling_wave=True, start=STATUS)
    schedule = _schedule([*_TASKS, margin, wave], _LINKS)

    high_float = run_high_float(schedule, compute_cpm(schedule))
    adjusted = apply_schedule_margin_exclusion(high_float, schedule)
    assert adjusted.adjusted_denominator == high_float.denominator == 6
    assert adjusted.tasks_excluded_from_denominator == ()

    notes = apply_rolling_wave_window_check(run_high_duration(schedule), schedule)
    assert notes.informational_notes == ()


def test_taking_a_task_out_of_the_plan_is_a_change_between_versions() -> None:
    """It moves the finish and leaves every other compared field alone."""
    before = _schedule([_task(1), _task(2, 100)], [_link(1, 2)])
    after = _schedule([_task(1), _task(2, 100, is_active=False)], [_link(1, 2)])
    assert compute_cpm(after).project_finish < compute_cpm(before).project_finish

    result = compare_schedules(before, after)
    assert result.deleted_task_uids == frozenset()
    assert _task_receipts(result) == [
        {"task": "UID 2 — T2", "deltas": ["is_active: True -> False"]}
    ]


def test_the_dashboard_says_how_many_tasks_it_left_out() -> None:
    def summary(schedule: Schedule) -> str:
        return build_dashboard_metrics(
            file_id="a" * 32,
            original_filename="x.mpp",
            schedule=schedule,
            cpm_result=compute_cpm(schedule),
        ).executive_summary

    assert "inactive" not in summary(_schedule(_TASKS, _LINKS))
    assert summary(_with_junk("DCMA-8", is_active=False)).endswith(
        "1 inactive task(s) in the file are out of the plan and are counted in "
        "none of these figures."
    )
