"""Status-aware critical-path regression — BUILD-PLAN §5, Milestone 4
AC1 (MSP-validation, ``driving-slack-and-paths §4``) exercised on a
STATUSED schedule.

M4 AC1 pins the engine's critical-path classification to "MS Project's
own Critical flag". MS Project computes that flag as::

    Critical  <=>  (TotalSlack <= 0)  AND  (PercentComplete < 100)

A *completed* task is therefore never critical, even when its as-planned
total slack is zero: finished work can no longer drive the project
finish, so MS Project drops it from the critical path.

The original M4 synthetic fixture (``tests/test_engine_golden.py``) only
ever ran an UNSTATUSED chain, where every zero-slack task was also
incomplete. On that input the engine's status-blind rule
(``on_critical = ts_min <= 0`` in ``app/engine/cpm.py``) and MS Project's
rule coincide, so the gap was invisible. This fixture statuses the same
five-task chain and pins the two rules apart.

It captures the **completion-exclusion (over-identification)** half of
the defect: the status-blind engine keeps the two COMPLETE zero-slack
tasks on ``critical_path_uids``, over-reporting the critical path. The
**data-date re-routing (under-identification)** half — where the data
date forces the path onto remaining work that as-planned slack alone
would not flag — gets its own fixture alongside the engine fix in the
next session.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.engine.cpm import compute_cpm
from app.models.calendar import Calendar
from app.models.relation import Relation
from app.models.schedule import Schedule
from app.models.task import Task

# Mon 2026-04-20 08:00 — an 8h working-day anchor, identical to the M4
# golden fixture so the as-planned CPM arithmetic is the same five-task
# FS chain (every task zero total slack, every task on the as-planned
# critical path).
ANCHOR = datetime(2026, 4, 20, 8, 0, tzinfo=UTC)

# Forward-pass ES/EF of the first two links, reproduced from the golden
# fixture. T1 and T2 are COMPLETE; their actual dates mirror these
# computed dates so the as-built record is self-consistent.
_T1_ACTUAL_START = datetime(2026, 4, 20, 8, tzinfo=UTC)   # Mon
_T1_ACTUAL_FINISH = datetime(2026, 4, 21, 8, tzinfo=UTC)  # Tue
_T2_ACTUAL_START = _T1_ACTUAL_FINISH                       # Tue
_T2_ACTUAL_FINISH = datetime(2026, 4, 22, 8, tzinfo=UTC)  # Wed

# Data date strictly after T2's actual finish (Wed 08:00): the schedule
# is statused as of Wed noon — T1/T2 complete, T3-T5 not yet started.
STATUS_DATE = datetime(2026, 4, 22, 12, tzinfo=UTC)


def _statused_chain() -> tuple[Schedule, list[Task]]:
    """Five-task FS chain T1->T2->T3->T4->T5, each 1 working day, no lags,
    one Standard calendar — sized so every task sits on the zero-slack
    as-planned critical path. T1/T2 are marked COMPLETE.

    ``is_critical_from_msp`` on each task is the oracle: MS Project's own
    Critical flag = (total_slack <= 0 AND percent_complete < 100). Every
    task here has as-planned total slack 0, so the flag reduces to
    "incomplete" -> {T1, T2} False, {T3, T4, T5} True.
    """
    tasks = [
        Task(
            unique_id=1, task_id=1, name="T1", duration_minutes=480,
            percent_complete=100.0,
            actual_start=_T1_ACTUAL_START, actual_finish=_T1_ACTUAL_FINISH,
            is_critical_from_msp=False,  # zero-slack but COMPLETE -> MSP drops it
        ),
        Task(
            unique_id=2, task_id=2, name="T2", duration_minutes=480,
            percent_complete=100.0,
            actual_start=_T2_ACTUAL_START, actual_finish=_T2_ACTUAL_FINISH,
            is_critical_from_msp=False,  # zero-slack but COMPLETE -> MSP drops it
        ),
        Task(
            unique_id=3, task_id=3, name="T3", duration_minutes=480,
            percent_complete=0.0, is_critical_from_msp=True,
        ),
        Task(
            unique_id=4, task_id=4, name="T4", duration_minutes=480,
            percent_complete=0.0, is_critical_from_msp=True,
        ),
        Task(
            unique_id=5, task_id=5, name="T5", duration_minutes=480,
            percent_complete=0.0, is_critical_from_msp=True,
        ),
    ]
    schedule = Schedule(
        project_calendar_hours_per_day=8.0,
        name="status-aware-critical-path",
        project_start=ANCHOR,
        status_date=STATUS_DATE,
        tasks=tasks,
        relations=[
            Relation(predecessor_unique_id=1, successor_unique_id=2),
            Relation(predecessor_unique_id=2, successor_unique_id=3),
            Relation(predecessor_unique_id=3, successor_unique_id=4),
            Relation(predecessor_unique_id=4, successor_unique_id=5),
        ],
        calendars=[Calendar(name="Standard")],
    )
    return schedule, tasks


def test_status_aware_critical_path_excludes_completed_tasks() -> None:
    """compute_cpm must classify the critical path exactly as MS Project's
    own Critical flag does on a statused schedule (M4 AC1).

    Oracle: each Task's ``is_critical_from_msp``. Expected critical set is
    {T3, T4, T5}; T1/T2 are zero-slack but COMPLETE, so MS Project drops
    them. The status-blind engine (``on_critical = ts_min <= 0``) keeps
    T1/T2, making ``computed`` a strict superset of ``expected``.
    """
    schedule, tasks = _statused_chain()

    computed = set(compute_cpm(schedule).critical_path_uids)
    expected = {t.unique_id for t in tasks if t.is_critical_from_msp}

    assert computed == expected, (
        f"computed={sorted(computed)} "
        f"expected={sorted(expected)} "
        f"symmetric_difference="
        f"{sorted(computed.symmetric_difference(expected))}"
    )
