"""Ten tasks as the reader read them, to hold against Project's own window.

Whether the reader's values are right can only be seen on the machine that
has Microsoft Project (``mpp-parsing-com-automation §4``). Each value is
written the way Project shows it, under the name of Project's column, so
the comparison is by eye and not by arithmetic.

The ten are chosen to differ: a value that is right on an ordinary task
says little about one that is late, inactive or tied by a lag. Task names
are left out. Dates are not, so the output is the file's own content and
stays on the machine (``cui-compliance-constraints §2a``).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterator
from datetime import datetime

from app.engine.duration import minutes_to_working_days
from app.models import ConstraintType, Relation, Schedule, Task

HOW_MANY = 10


def _date(value: datetime | None) -> str:
    return "NA" if value is None else value.strftime("%a %Y-%m-%d %H:%M")


def chosen(schedule: Schedule) -> list[tuple[str, Task]]:
    """Up to ten tasks, each with why it was picked, no task twice."""
    lagged = {r.successor_unique_id for r in schedule.relations if r.lag_minutes}
    work = [t for t in schedule.tasks if not t.is_summary and t.is_active]
    unfinished = [t for t in work if t.percent_complete < 100]
    dated = (ConstraintType.AS_SOON_AS_POSSIBLE, ConstraintType.AS_LATE_AS_POSSIBLE)
    kinds: list[tuple[str, list[Task]]] = [
        (
            "least slack",
            sorted(unfinished, key=lambda t: t.total_slack_minutes),
        ),
        ("most slack", sorted(unfinished, key=lambda t: -t.total_slack_minutes)),
        ("in progress", [t for t in work if 0 < t.percent_complete < 100]),
        ("complete", [t for t in work if t.percent_complete >= 100]),
        ("a link with a lag", [t for t in work if t.unique_id in lagged]),
        ("a constraint", [t for t in work if t.constraint_type not in dated]),
        ("a deadline", [t for t in work if t.deadline is not None]),
        ("a milestone", [t for t in work if t.is_milestone]),
        ("inactive", [t for t in schedule.tasks if not t.is_active]),
        ("a summary", [t for t in schedule.tasks if t.is_summary]),
    ]
    picked: list[tuple[str, Task]] = []
    seen: set[int] = set()
    for why, candidates in kinds:
        first = next((t for t in candidates if t.unique_id not in seen), None)
        if first is not None:
            picked.append((why, first))
            seen.add(first.unique_id)
    # A file without a kind gets ordinary tasks from its middle instead.
    rest = [t for t in work if t.unique_id not in seen]
    short = min(HOW_MANY - len(picked), len(rest))
    picked += [
        ("an ordinary task", rest[len(rest) * (n + 1) // (short + 1)]) for n in range(short)
    ]
    return picked


def _link(link: Relation, days: Callable[[int], str]) -> str:
    lag = f"{'+' if link.lag_minutes > 0 else '-'}{days(abs(link.lag_minutes))}"
    return (
        f"{link.predecessor_unique_id}{link.relation_type.name}"
        f"{lag if link.lag_minutes else ''}"
    )


def rows(schedule: Schedule) -> Iterator[str]:
    """The lines to print, one task to a paragraph."""

    def days(minutes: int) -> str:
        value = minutes_to_working_days(minutes, schedule.project_calendar_hours_per_day)
        return f"{round(value, 2):g} days"

    into: dict[int, list[Relation]] = defaultdict(list)
    for link in schedule.relations:
        into[link.successor_unique_id].append(link)

    yield f"Status date: {_date(schedule.status_date)}"
    yield f"Project finish: {_date(schedule.project_finish)}"
    for number, (why, task) in enumerate(chosen(schedule), start=1):
        links = ", ".join(_link(link, days) for link in into[task.unique_id]) or "none"
        constraint = task.constraint_type.name.replace("_", " ").title()
        yield ""
        yield f"{number}. UNIQUE ID {task.unique_id}, row {task.task_id} ({why})"
        for column, value in (
            ("Duration", days(task.duration_minutes)),
            ("% Complete", f"{task.percent_complete:g}%"),
            ("Start", _date(task.start)),
            ("Finish", _date(task.finish)),
            ("Stop", _date(task.stop)),
            ("Resume", _date(task.resume)),
            ("Total Slack", days(task.total_slack_minutes)),
            ("Critical", "Yes" if task.is_critical_from_msp else "No"),
            ("Unique ID Predecessors", links),
            ("Baseline Start", _date(task.baseline_start)),
            ("Baseline Finish", _date(task.baseline_finish)),
            ("Constraint Type", constraint),
            ("Constraint Date", _date(task.constraint_date)),
            ("Deadline", _date(task.deadline)),
        ):
            yield f"     {column + ':':<24}{value}"


__all__ = ["chosen", "rows"]
