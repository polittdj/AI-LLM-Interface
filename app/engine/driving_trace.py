"""The driving path to one task, from the dates Microsoft Project worked out.

:mod:`app.engine.driving_path` walks the dates of this tool's own CPM pass,
which knows no holidays, no task calendars and no progress
(:mod:`app.engine.project_result`). On a real file those are not the file's
dates. This walks the file's own: it asks of each link how much working time
lies between its two ends, and follows every link with none.

The time is counted on the predecessor's calendar, because the slack of a link
is how far the predecessor can move. Held against a real file on 2026-12-23:
the path to one task was the one SSI's add-on gives, 76 tasks of 76, and the
smallest slack of a task's links was the free slack Project states, to the
minute, for 1,014 of 1,016 unfinished tasks. Counted on the successor's
calendar, five more differed. The two that do are tied to finished work. That
file has no elapsed lag, none between two calendars, no link on a summary task
and no broken link, so it says nothing about those.

The rule is SSI's (``driving-slack-and-paths §§3 to 5``): a predecessor
drives when the link has no slack, every such link is followed, and none is
dropped.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.engine.network import carried_links, link_key, scheduling_network
from app.engine.working_hours import WorkingHours
from app.models import Relation, RelationType, Schedule, Task

_FROM_FINISH = (RelationType.FS, RelationType.FF)
_INTO_START = (RelationType.FS, RelationType.SS)


@dataclass(frozen=True, slots=True)
class MeasuredLink:
    """One link, and the working time that is left in it."""

    relation: Relation
    slack_minutes: int | None
    """``None`` when an end has no date or the calendar was not read."""
    certain: bool = True
    """False when a day between the two ends was not understood, or when a lag
    gives slack on the calendar of one end and none on that of the other."""
    through: tuple[int, ...] = ()
    """The inactive tasks a carried link passes through. The file has no such link."""
    too_late: bool = False
    """The end that the link arrives at has already happened."""

    @property
    def drives(self) -> bool:
        """No slack. Less than none is a link that was broken: it still holds
        work that is to come, and did not drive what went ahead without it."""
        if self.slack_minutes is None:
            return False
        return self.slack_minutes == 0 or (self.slack_minutes < 0 and not self.too_late)


@dataclass(frozen=True, slots=True)
class DrivingTrace:
    """Every task on the driving path to ``target``, and the links that make it."""

    target: int
    tasks: tuple[int, ...]
    """UniqueIDs in order of start, and the target last."""
    driving: tuple[MeasuredLink, ...]
    others: tuple[MeasuredLink, ...]
    """Links into a task on the path that have slack."""
    not_measured: tuple[MeasuredLink, ...]


class DrivingPaths:
    """Measures the links of one schedule. Ask it for as many targets as needed."""

    def __init__(self, schedule: Schedule) -> None:
        network = scheduling_network(schedule)
        self._through = {link_key(c.relation): c.through for c in carried_links(schedule)}
        # The lags of a carried link are added up, and elapsed ones cannot be
        # told apart in the sum.
        self._elapsed = {
            uid
            for r in schedule.relations
            if r.lag_is_elapsed
            for uid in (r.predecessor_unique_id, r.successor_unique_id)
        }
        self._tasks = {t.unique_id: t for t in network.tasks}
        self._into: dict[int, list[Relation]] = defaultdict(list)
        for relation in network.relations:
            self._into[relation.successor_unique_id].append(relation)
        self._hours: dict[int, WorkingHours] = {}
        self._projects: WorkingHours | None = None
        for calendar in schedule.calendars_in_use:
            hours = WorkingHours(calendar)
            if calendar.is_projects:
                self._projects = hours
            for uid in calendar.task_unique_ids:
                self._hours[uid] = hours
        self._unread = set(schedule.tasks_with_unread_calendars)

    def __contains__(self, unique_id: int) -> bool:
        return unique_id in self._tasks

    def hours_of(self, unique_id: int) -> WorkingHours | None:
        if unique_id in self._unread:
            return None
        return self._hours.get(unique_id, self._projects)

    def measure(self, relation: Relation) -> MeasuredLink:
        before = self._tasks[relation.predecessor_unique_id]
        after = self._tasks[relation.successor_unique_id]
        through = self._through.get(link_key(relation), ())
        leaves = _end(before, finish=relation.relation_type in _FROM_FINISH)
        arrives = _end(after, finish=relation.relation_type not in _INTO_START)
        if leaves is None or arrives is None or self._elapsed.intersection(through):
            return MeasuredLink(relation, None, through=through)
        if leaves == arrives and not relation.lag_minutes:
            return MeasuredLink(relation, 0, through=through)
        hours = self.hours_of(before.unique_id)
        if hours is None:
            return MeasuredLink(relation, None, through=through)
        lag = relation.lag_minutes
        if relation.lag_is_elapsed:
            leaves, lag = leaves + timedelta(minutes=lag), 0
        minutes, certain = hours.between(leaves, arrives)
        slack = minutes - lag
        if lag and (other := self.hours_of(after.unique_id)) is not hours:
            # Microsoft does not say on whose calendar a lag runs.
            there = None if other is None else other.between(leaves, arrives)[0] - lag
            certain = certain and there is not None and (there <= 0) == (slack <= 0)
        return MeasuredLink(
            relation, slack, certain, through, _has_happened(after, relation.relation_type)
        )

    def to(self, target: int) -> DrivingTrace:
        """The driving path to ``target``. ``KeyError`` if it is not in the plan."""
        path: set[int] = {self._tasks[target].unique_id}
        waiting = [target]
        driving: list[MeasuredLink] = []
        others: list[MeasuredLink] = []
        not_measured: list[MeasuredLink] = []
        while waiting:
            for relation in self._into[waiting.pop()]:
                link = self.measure(relation)
                if link.slack_minutes is None:
                    not_measured.append(link)
                elif not link.drives:
                    others.append(link)
                else:
                    driving.append(link)
                    if relation.predecessor_unique_id not in path:
                        path.add(relation.predecessor_unique_id)
                        waiting.append(relation.predecessor_unique_id)
        return DrivingTrace(
            target=target,
            tasks=(*sorted(path - {target}, key=self._in_time), target),
            driving=_ordered(driving),
            others=_ordered(others),
            not_measured=_ordered(not_measured),
        )

    def _in_time(self, unique_id: int) -> tuple[str, str, int]:
        task = self._tasks[unique_id]
        # Text, so that a date and a missing one can be compared. "~" is last.
        start, finish = (each.isoformat() if each else "~" for each in (task.start, task.finish))
        return start, finish, unique_id


def _end(task: Task, *, finish: bool) -> datetime | None:
    return task.finish if finish else task.start


def _has_happened(task: Task, kind: RelationType) -> bool:
    if kind in _INTO_START:
        return task.actual_start is not None or task.percent_complete > 0
    return task.actual_finish is not None or task.percent_complete >= 100


def _summaries_over(schedule: Schedule) -> dict[int, tuple[int, ...]]:
    """For each task, the summary tasks it is under, the outermost first."""
    found: dict[int, tuple[int, ...]] = {}
    over: list[Task] = []
    for task in sorted(schedule.tasks, key=lambda t: t.task_id):
        while over and over[-1].outline_level >= task.outline_level:
            over.pop()
        found[task.unique_id] = tuple(t.unique_id for t in over)
        if task.is_summary:
            over.append(task)
    return found


def summary_links(schedule: Schedule, path: Iterable[int]) -> tuple[Relation, ...]:
    """Links on summary tasks that bear on ``path`` and that the walk does not
    take down to the work under them."""
    on_path = set(path)
    summaries = {t.unique_id for t in schedule.tasks if t.is_summary}
    linked = [
        r
        for r in schedule.relations
        if r.predecessor_unique_id in summaries or r.successor_unique_id in summaries
    ]
    if not linked:
        return ()
    over = _summaries_over(schedule)
    above = {uid for task in on_path for uid in over.get(task, ())}
    return tuple(
        r
        for r in linked
        if r.successor_unique_id in above
        or (r.predecessor_unique_id in summaries and r.successor_unique_id in on_path)
    )


def last_to_finish_under(schedule: Schedule, summary: int) -> tuple[int, ...]:
    """The work under a summary task that gives it its finish."""
    over = _summaries_over(schedule)
    work = [
        t
        for t in schedule.tasks
        if t.is_active and not t.is_summary and t.finish and summary in over[t.unique_id]
    ]
    last = max((t.finish for t in work), default=None)
    return tuple(sorted(t.unique_id for t in work if t.finish == last))


def _ordered(links: list[MeasuredLink]) -> tuple[MeasuredLink, ...]:
    return tuple(
        sorted(
            links,
            key=lambda x: (x.relation.successor_unique_id, x.relation.predecessor_unique_id),
        )
    )


__all__ = [
    "DrivingPaths",
    "DrivingTrace",
    "MeasuredLink",
    "last_to_finish_under",
    "summary_links",
]
