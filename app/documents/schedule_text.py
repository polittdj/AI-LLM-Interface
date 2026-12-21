"""Render a parsed :class:`app.models.Schedule` as labelled text.

The parsers produce a computable schedule; a model reads text. This is
the bridge between them, and it does not know which reader produced the
schedule: the reader's name and what it cannot see are handed in and
written into the text, because :meth:`ExtractedDocument.to_prompt_text`
carries sections to a model and leaves warnings behind.

Four choices are worth knowing before changing anything here:

* **Summary first, then checks, then tasks.** Anything that cuts the
  text cuts it from the end, so the headline survives.
* **Every task line names its own fields.** A bare table would be
  shorter, but a project workspace is retrieved in pieces, and a piece
  of a table without its header row is a list of unlabelled dates. For
  the same reason tasks are separated by blank lines: the chunker in
  :mod:`app.knowledge.corpus` splits on those, so a task is never cut
  in half. A task with hundreds of links gets further paragraphs, each
  naming it again. Every section opens by saying what it is, because a
  workspace stores section text without its label, and every row of a
  check states its own finding.
* **A check that found nothing says so, and a check that could not run
  says that instead.** Silence would leave a model to guess which.
* **``Schedule.name`` is never written.** Microsoft Project names a
  project after the file it opened, and that file is a scratch copy with
  a generated name (:meth:`ExtractedDocument.renamed`).

The lists below are plain selections from the file, not DCMA metrics:
those have their own definitions and exclusions, in :mod:`app.metrics`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import datetime

from app.documents.base import DocumentSection
from app.engine.units import format_days, minutes_to_days
from app.models import HARD_CONSTRAINTS, Relation, Schedule, Task
from app.models.enums import ConstraintType, ResourceType

_CONSTRAINT_WORDS: dict[ConstraintType, str] = {
    ConstraintType.AS_SOON_AS_POSSIBLE: "As Soon As Possible",
    ConstraintType.AS_LATE_AS_POSSIBLE: "As Late As Possible",
    ConstraintType.MUST_START_ON: "Must Start On",
    ConstraintType.MUST_FINISH_ON: "Must Finish On",
    ConstraintType.START_NO_EARLIER_THAN: "Start No Earlier Than",
    ConstraintType.START_NO_LATER_THAN: "Start No Later Than",
    ConstraintType.FINISH_NO_EARLIER_THAN: "Finish No Earlier Than",
    ConstraintType.FINISH_NO_LATER_THAN: "Finish No Later Than",
}


#: Longest paragraph written, in characters. Below the chunker's own limit
#: (:data:`app.knowledge.corpus.DEFAULT_MAX_CHUNK_CHARS`), so it never has
#: to cut one.
MAX_PARAGRAPH_CHARS = 4000


def _number(value: float) -> str:
    """Without rounding a quantity: ``:g`` alone keeps six digits."""
    return f"{value:.10g}"


def _one_line(value: str) -> str:
    """Collapse whitespace, so a name cannot start a line of its own.

    A task name may hold a line break. Written as it is, the second line
    would read as a new task, or as a section label this tool wrote.
    """
    return " ".join(value.split())


def _when(value: datetime) -> str:
    """The clock time the file holds. The model's UTC tag is a formality
    of the parser boundary, not a time zone the file states."""
    return value.strftime("%Y-%m-%d %H:%M")


def _identity(task: Task) -> str:
    return (
        f"Task UID {task.unique_id} (row {task.task_id}) "
        f'"{_one_line(task.name) or "(no name)"}"'
    )


def _is_complete(task: Task) -> bool:
    return task.percent_complete >= 100


def _hours(value: float) -> str:
    return f"{_number(value)}-hour"


class _Renderer:
    def __init__(self, schedule: Schedule) -> None:
        self.schedule = schedule
        self.active = [t for t in schedule.tasks if t.is_active]
        self.detail = [t for t in self.active if not t.is_summary]
        self.open_detail = [t for t in self.detail if not _is_complete(t)]
        self.inactive_uids = {t.unique_id for t in schedule.tasks if not t.is_active}
        self.predecessors: dict[int, list[Relation]] = defaultdict(list)
        self.successors: dict[int, list[Relation]] = defaultdict(list)
        for relation in schedule.relations:
            self.predecessors[relation.successor_unique_id].append(relation)
            self.successors[relation.predecessor_unique_id].append(relation)
        resources = {r.unique_id: r for r in schedule.resources}
        self.assigned: dict[int, list[str]] = defaultdict(list)
        self.assignment_count: dict[int, int] = defaultdict(int)
        for assignment in schedule.assignments:
            self.assignment_count[assignment.resource_unique_id] += 1
            resource = resources.get(assignment.resource_unique_id)
            if resource is None:
                text = f"resource UID {assignment.resource_unique_id}"
            else:
                text = _one_line(resource.name) or f"resource UID {resource.unique_id}"
                if resource.resource_type is ResourceType.WORK:
                    text += f" {_number(assignment.units * 100)}%"
                elif resource.resource_type is ResourceType.MATERIAL:
                    text += f" {_number(assignment.units)} units"
            self.assigned[assignment.task_unique_id].append(text)

    # -- pieces ------------------------------------------------------------

    def _days(self, minutes: int, task: Task | None = None) -> str:
        project = self.schedule.project_calendar_hours_per_day
        own = task.calendar_hours_per_day if task is not None else None
        text = format_days(minutes_to_days(minutes, own or project))
        if own is not None and own != project:
            text += f" of {_hours(own)} days"
        return text

    def _link(self, other_uid: int, relation: Relation) -> str:
        text = f"UID {other_uid} {relation.relation_type.name}"
        if relation.lag_minutes > 0:
            text += f" lag {self._days(relation.lag_minutes)}"
        elif relation.lag_minutes < 0:
            text += f" lead {self._days(-relation.lag_minutes)}"
        if other_uid in self.inactive_uids:
            text += " (inactive)"
        return text

    def _is_driven(self, task: Task) -> bool:
        """Has a predecessor that still counts: an inactive one does not."""
        return any(
            r.predecessor_unique_id not in self.inactive_uids
            for r in self.predecessors[task.unique_id]
        )

    def _drives(self, task: Task) -> bool:
        return any(
            r.successor_unique_id not in self.inactive_uids
            for r in self.successors[task.unique_id]
        )

    @staticmethod
    def _constraint(task: Task) -> str:
        text = _CONSTRAINT_WORDS[task.constraint_type]
        if task.constraint_date is not None:
            text += f" {_when(task.constraint_date)}"
        if task.constraint_type in HARD_CONSTRAINTS:
            text += " (hard)"
        return text

    # -- sections ----------------------------------------------------------

    def summary(self, reader: str, caveats: Iterable[str]) -> DocumentSection:
        s = self.schedule
        summaries = len(self.active) - len(self.detail)
        inactive = len(s.tasks) - len(self.active)
        milestones = sum(1 for t in self.detail if t.is_milestone)
        complete = len(self.detail) - len(self.open_detail)
        started = sum(
            1
            for t in self.open_detail
            if t.actual_start is not None or t.percent_complete > 0
        )
        critical = sum(1 for t in self.open_detail if t.is_critical_from_msp)
        baselined = sum(1 for t in self.detail if t.baseline_finish is not None)
        hours = _hours(s.project_calendar_hours_per_day)
        elapsed = format_days(minutes_to_days(24 * 60, s.project_calendar_hours_per_day))
        dead_links = sum(
            1
            for r in s.relations
            if r.predecessor_unique_id in self.inactive_uids
            or r.successor_unique_id in self.inactive_uids
        )
        dead_assignments = sum(
            1 for a in s.assignments if a.task_unique_id in self.inactive_uids
        )

        def of_which(count: int) -> str:
            return f" ({count} on inactive tasks)" if count else ""


        lines = [
            "Summary of a Microsoft Project schedule, written by this tool "
            "from the file. Counts are tallies of what the file holds.",
            f"Read by: {reader}",
            "Status date: "
            + (
                _when(s.status_date)
                if s.status_date is not None
                else "the reader returned none. Do not assume one: without it, "
                "nothing here shows whether progress is current."
            ),
            f"Project start: {_when(s.project_start) if s.project_start else 'not given'}",
            f"Project finish: {_when(s.project_finish) if s.project_finish else 'not given'}",
            f"Working day used to convert durations: {hours} days",
        ]
        if not s.tasks:
            lines.append("The file holds no tasks.")
        else:
            lines += [
                f"Tasks: {len(s.tasks)} in total, of which {summaries} summary "
                f"and {len(self.detail)} detail ({milestones} of the detail "
                f"tasks are milestones)"
                + (
                    f", and {inactive} inactive, which are listed but left "
                    f"out of the task counts and the checks"
                    if inactive
                    else ""
                ),
                f"Progress of detail tasks: {complete} complete, {started} in "
                f"progress, {len(self.open_detail) - started} not started",
                f"Incomplete detail tasks Microsoft Project marks critical: {critical}",
                f"Detail tasks with a baseline finish: {baselined} of {len(self.detail)}",
                f"Logic links: {len(s.relations)}{of_which(dead_links)}",
                f"Resources: {len(s.resources)}; assignments: "
                f"{len(s.assignments)}{of_which(dead_assignments)}",
            ]
        lines += [
            "",
            "How to read the rest:",
            "- UID is the task's Unique ID, which does not change when rows "
            "are added or moved. The row number does.",
            f"- Durations, slack, lag and lead are working days of {hours} "
            f"days unless a line says otherwise. An elapsed duration, lag or "
            f"lead cannot be told apart from a working one here, and reads "
            f"too long: one elapsed day is written as {elapsed}.",
            "- Dates are as Microsoft Project holds them, with no time zone.",
            "- Critical, start, finish and slack are Microsoft Project's own "
            "results. This tool did not recalculate them.",
            "- A task line that mentions no constraint is As Soon As "
            "Possible. A date, link or resource it does not mention was not "
            "returned by the reader.",
            "- FS is finish to start, SS start to start, FF finish to finish, "
            "SF start to finish.",
        ]
        lines += [f"- {_one_line(caveat)}" for caveat in caveats]
        return DocumentSection(label="Schedule summary", text="\n".join(lines))

    def _check(
        self,
        label: str,
        what: str,
        tasks: Iterable[Task],
        fact: Callable[[Task], str],
    ) -> DocumentSection:
        rows = [f"{_identity(t)} | {fact(t)}" for t in tasks]
        head = f"Schedule check. {what} Found: {len(rows)}."
        return DocumentSection(
            label=f"Schedule check: {label}",
            text="\n\n".join([head, *rows]),
            row_count=len(rows),
        )

    @staticmethod
    def _not_run(label: str, what: str, why: str) -> DocumentSection:
        return DocumentSection(
            label=f"Schedule check: {label}",
            text=f"Schedule check. {what} Not checked: {why}",
        )

    def checks(self) -> list[DocumentSection]:
        s = self.schedule
        out = [
            self._check(
                "negative total slack",
                "Incomplete detail tasks whose total slack is below zero.",
                (t for t in self.open_detail if t.total_slack_minutes < 0),
                lambda t: f"total slack {self._days(t.total_slack_minutes, t)}",
            ),
            self._check(
                "constraints",
                "Tasks with any constraint other than As Soon As Possible. "
                "Hard means Must Start On, Must Finish On, Start No Later "
                "Than or Finish No Later Than.",
                (
                    t
                    for t in self.active
                    if t.constraint_type is not ConstraintType.AS_SOON_AS_POSSIBLE
                ),
                self._constraint,
            ),
        ]

        summary_uids = {t.unique_id for t in s.tasks if t.is_summary}
        on_summaries = sum(
            1
            for r in s.relations
            if r.predecessor_unique_id in summary_uids
            or r.successor_unique_id in summary_uids
        )
        open_note = (
            "A link to an inactive task does not count. The first and last "
            "tasks of a schedule normally appear here."
            + (
                f" {on_summaries} link(s) in this file are on summary tasks, "
                f"and a task driven only through its summary also appears here."
                if on_summaries
                else ""
            )
        )
        out += [
            self._check(
                "no predecessor",
                f"Incomplete detail tasks with no predecessor. {open_note}",
                (t for t in self.open_detail if not self._is_driven(t)),
                lambda t: "no predecessor"
                + (
                    " except inactive tasks"
                    if self.predecessors[t.unique_id]
                    else ""
                ),
            ),
            self._check(
                "no successor",
                f"Incomplete detail tasks with no successor. {open_note}",
                (t for t in self.open_detail if not self._drives(t)),
                lambda t: "no successor"
                + (
                    " except inactive tasks" if self.successors[t.unique_id] else ""
                ),
            ),
        ]

        what = "Incomplete detail tasks with a finish at or before the status date."
        status = s.status_date
        if status is None:
            out.append(
                self._not_run(
                    "unfinished before the status date",
                    what,
                    "the reader returned no status date.",
                )
            )
        else:
            out.append(
                self._check(
                    "unfinished before the status date",
                    what,
                    (
                        t
                        for t in self.open_detail
                        if t.finish is not None and t.finish <= status
                    ),
                    lambda t: f"finish {_when(t.finish)} | "  # type: ignore[arg-type]
                    f"{t.percent_complete:g}% complete",
                )
            )

        what = "Detail tasks whose finish falls on a later day than the baseline finish."
        if not any(t.baseline_finish is not None for t in self.detail):
            out.append(
                self._not_run(
                    "finish later than baseline",
                    what,
                    "no detail task has a baseline finish.",
                )
            )
        else:
            out.append(
                self._check(
                    "finish later than baseline",
                    what,
                    (
                        t
                        for t in self.detail
                        if t.finish is not None
                        and t.baseline_finish is not None
                        and t.finish.date() > t.baseline_finish.date()
                    ),
                    self._slip,
                )
            )

        out.append(
            self._check(
                "finish after the deadline",
                "Tasks with a deadline whose finish is after it.",
                (
                    t
                    for t in self.active
                    if t.finish is not None
                    and t.deadline is not None
                    and t.finish > t.deadline
                ),
                lambda t: f"finish {_when(t.finish)} | "  # type: ignore[arg-type]
                f"deadline {_when(t.deadline)}",  # type: ignore[arg-type]
            )
        )
        return out

    @staticmethod
    def _slip(task: Task) -> str:
        assert task.finish is not None and task.baseline_finish is not None
        days = (task.finish.date() - task.baseline_finish.date()).days
        return (
            f"finish {_when(task.finish)} | baseline finish "
            f"{_when(task.baseline_finish)} | {days} calendar "
            f"day{'' if days == 1 else 's'} later"
        )

    def _task_paragraphs(self, t: Task) -> list[str]:
        parts = [_identity(t)]
        if _one_line(t.wbs):
            parts.append(f"WBS {_one_line(t.wbs)}")
        parts.append(f"outline level {t.outline_level}")
        for flag, word in (
            (not t.is_active, "INACTIVE"),
            (t.is_summary, "summary task"),
            (t.is_milestone, "milestone"),
            (t.is_critical_from_msp, "critical"),
            (t.is_loe, "level of effort"),
            (t.is_rolling_wave, "rolling wave"),
            (t.is_schedule_margin, "schedule margin"),
        ):
            if flag:
                parts.append(word)
        parts.append(f"{t.percent_complete:g}% complete")
        parts.append(f"duration {self._days(t.duration_minutes, t)}")
        if 0 < t.percent_complete < 100:
            parts.append(
                f"remaining duration {self._days(t.remaining_duration_minutes, t)}"
            )
        dates = [
            ("start", t.start),
            ("finish", t.finish),
            ("early start", t.early_start),
            ("early finish", t.early_finish),
            ("late start", t.late_start),
            ("late finish", t.late_finish),
            ("actual start", t.actual_start),
            ("actual finish", t.actual_finish),
            ("baseline start", t.baseline_start),
            ("baseline finish", t.baseline_finish),
        ]
        parts += [f"{name} {_when(value)}" for name, value in dates if value is not None]
        if t.baseline_start is not None or t.baseline_finish is not None:
            parts.append(
                f"baseline duration {self._days(t.baseline_duration_minutes, t)}"
            )
        parts.append(f"total slack {self._days(t.total_slack_minutes, t)}")
        parts.append(f"free slack {self._days(t.free_slack_minutes, t)}")
        if t.constraint_type is not ConstraintType.AS_SOON_AS_POSSIBLE:
            parts.append(f"constraint {self._constraint(t)}")
        if t.deadline is not None:
            parts.append(f"deadline {_when(t.deadline)}")
        paragraphs = [" | ".join(parts)]
        for word, items in (
            (
                "predecessors",
                [
                    self._link(r.predecessor_unique_id, r)
                    for r in self.predecessors[t.unique_id]
                ],
            ),
            (
                "successors",
                [
                    self._link(r.successor_unique_id, r)
                    for r in self.successors[t.unique_id]
                ],
            ),
            ("resources", self.assigned[t.unique_id]),
        ):
            for n, item in enumerate(items):
                joint = f" | {word}: " if n == 0 else ", "
                if len(paragraphs[-1]) + len(joint) + len(item) > MAX_PARAGRAPH_CHARS:
                    paragraphs.append(f"{_identity(t)} (continued)")
                    joint = f" | {word}: "
                paragraphs[-1] += joint + item
        return paragraphs

    def tasks(self) -> DocumentSection:
        rows = [p for t in self.schedule.tasks for p in self._task_paragraphs(t)]
        head = "Tasks of the schedule in file order, one per paragraph."
        return DocumentSection(
            label="Schedule tasks",
            text="\n\n".join([head, *rows]),
            row_count=len(self.schedule.tasks),
        )

    def resources(self) -> DocumentSection:
        rows = []
        for r in self.schedule.resources:
            parts = [
                f'Resource UID {r.unique_id} "{_one_line(r.name) or "(no name)"}"',
                r.resource_type.name.lower(),
            ]
            if _one_line(r.group):
                parts.append(f"group {_one_line(r.group)}")
            if r.resource_type is ResourceType.WORK:
                parts.append(f"maximum units {r.max_units * 100:g}%")
            parts.append(f"assignments {self.assignment_count[r.unique_id]}")
            rows.append(" | ".join(parts))
        head = "Resources of the schedule, one per paragraph."
        return DocumentSection(
            label="Schedule resources",
            text="\n\n".join([head, *rows]),
            row_count=len(rows),
        )


def render_schedule(
    schedule: Schedule, *, reader: str, caveats: Iterable[str] = ()
) -> tuple[DocumentSection, ...]:
    """Render ``schedule`` as sections, most important first.

    ``reader`` names what read the file, and ``caveats`` are sentences
    about what that reader does not see. Both go into the summary text,
    where a model will meet them, and not only into warnings.
    """
    renderer = _Renderer(schedule)
    sections = [renderer.summary(reader, caveats)]
    if schedule.tasks:
        sections += [*renderer.checks(), renderer.tasks()]
    if schedule.resources:
        sections.append(renderer.resources())
    return tuple(sections)


__all__ = ["render_schedule"]
