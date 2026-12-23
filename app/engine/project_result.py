"""Microsoft Project's own dates and slack, as a :class:`CPMResult`.

:func:`~app.engine.cpm.compute_cpm` works from links, durations, lags and
constraint dates on one calendar, Monday to Friday. It does not use
actual dates, remaining duration, the status date, deadlines, holidays or
a task's own calendar. On a schedule with progress its total slack is
therefore not the file's: a task fifteen days behind its deadline came
out at zero (``BUILD-PLAN.md §2.33``).

Project has already done that calculation with all of them, and the
reader brings its result along on every task. A figure that asks how much
slack a task *has* takes it from here.

What is not here is the driving path. It follows gaps between linked
tasks, and Project's dates have holidays in them that ``compute_cpm``
cannot tell from slack; :mod:`app.engine.driving_trace` can.
``driving-slack-and-paths §8`` allows a driving path from this tool's own
calculation only when that agrees with Project's, which is
what :func:`compare_critical` measures.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.engine.network import scheduling_network
from app.engine.result import CPMResult, TaskCPMResult
from app.engine.topology import topological_order
from app.models.schedule import Schedule
from app.models.task import Task


def without_summaries(schedule: Schedule) -> Schedule:
    """The rows that are work. A summary's dates are roll-ups of others.

    Left in, a summary that spans the project is the latest finish there
    is, and no link leads back from it.
    """
    summaries = {t.unique_id for t in schedule.tasks if t.is_summary}
    if not summaries:
        return schedule
    return schedule.model_copy(
        update={
            "tasks": [t for t in schedule.tasks if not t.is_summary],
            "relations": [
                r
                for r in schedule.relations
                if summaries.isdisjoint(
                    (r.predecessor_unique_id, r.successor_unique_id)
                )
            ],
            "assignments": [
                a for a in schedule.assignments if a.task_unique_id not in summaries
            ],
        }
    )


def _can_be_critical(task: Task) -> bool:
    return task.is_active and not task.is_summary and task.percent_complete < 100.0


def undated_work(schedule: Schedule) -> tuple[int, ...]:
    """UniqueIDs of unfinished tasks that lack an early or a late date.

    A date Project answers with "NA" is not a failed read, so
    ``Schedule.slack_is_from_project`` does not see it.
    """
    return tuple(
        sorted(
            t.unique_id
            for t in schedule.tasks
            if _can_be_critical(t)
            and None in (t.early_start, t.early_finish, t.late_start, t.late_finish)
        )
    )


def result_from_project(schedule: Schedule) -> CPMResult | None:
    """What Project calculated, or ``None`` if any of it is missing.

    One undated task is enough: it may be the one that finishes last, and
    CPLI would then measure to another. Finished and inactive tasks and
    summaries are not looked at, because no figure here uses their dates.

    Critical means the same as in :func:`compute_cpm`: no slack, and not
    complete. Project's own flag is not used, because a file can set it to
    mark tasks that do have some slack. A task in a loop of links is skipped
    there, and is here: whatever slack is stated for it, no order of work
    supports it.
    """
    if not schedule.slack_is_from_project or undated_work(schedule):
        return None
    network = scheduling_network(schedule)
    in_a_loop = topological_order(network.tasks, network.relations).cycle_nodes
    critical = frozenset(
        t.unique_id
        for t in schedule.tasks
        if _can_be_critical(t)
        and t.total_slack_minutes <= 0
        and t.unique_id not in in_a_loop
    )
    return CPMResult(
        tasks={
            t.unique_id: TaskCPMResult(unique_id=t.unique_id, skipped_due_to_cycle=True)
            if t.unique_id in in_a_loop
            else TaskCPMResult(
                unique_id=t.unique_id,
                early_start=t.early_start,
                early_finish=t.early_finish,
                late_start=t.late_start,
                late_finish=t.late_finish,
                total_slack_minutes=t.total_slack_minutes,
                free_slack_minutes=t.free_slack_minutes,
                on_critical_path=t.unique_id in critical,
            )
            if t.is_active
            else TaskCPMResult(unique_id=t.unique_id, skipped_inactive=True)
            for t in schedule.tasks
        },
        project_start=schedule.project_start,
        project_finish=schedule.project_finish,
        cycles_detected=in_a_loop,
        critical_path_uids=critical,
    )


@dataclass(frozen=True, slots=True)
class CriticalComparison:
    """This tool's critical tasks against Project's, over unfinished work."""

    compared: int
    differing: tuple[int, ...]
    """UniqueIDs that one of the two calls critical and the other does not."""


def compare_critical(
    schedule: Schedule, project: CPMResult, computed: CPMResult
) -> CriticalComparison:
    """Do ``project`` and this tool agree on which tasks are critical?"""
    comparable = {t.unique_id for t in schedule.tasks if _can_be_critical(t)}
    differing = (
        project.critical_path_uids ^ computed.critical_path_uids
    ) & comparable
    return CriticalComparison(len(comparable), tuple(sorted(differing)))


__all__ = [
    "CriticalComparison",
    "compare_critical",
    "result_from_project",
    "undated_work",
    "without_summaries",
]
