"""Render a parsed :class:`~app.models.Schedule` as labelled prompt text.

The forensic parser produces a computable schedule; a model reads text.
This module is the bridge, and it is independent of which reader produced
the schedule: a function of the model object and a sentence naming the
reader.

Four properties, each chosen against a failure this repository has
already met:

**Nothing load-bearing lives in a label or a warning.** A project
workspace stores section *text* and drops the labels, and neither chat
nor a workspace sends :attr:`ExtractedDocument.warnings` to the model. So
the units, the reader, the missing status date and the list of what was
not read are sentences in the text.

**Rows survive being cut up.** Workspace retrieval splits stored text on
blank lines into passages of about six thousand characters and hands the
model six of them. A table whose header is in another passage is a row of
unlabelled numbers, so rows are written in blocks under that size and
each block repeats the header.

**The headline comes first.** A caller that caps the text cuts from the
end, so the summary and the points to check precede the task list.

**Omission is declared.** Fields the reader does not supply are named,
because a model asked about task notes should answer "not read", not
"there are none".

The schedule's own ``name`` is deliberately not rendered. Microsoft
Project reports the *file* name there, and every upload path hands the
parser a scratch copy with a generated name, so it would put
``8588d2bc….mpp`` into the evidence.

Pure computation: no I/O, no logging. The text inherits the source file's
classification (``cui-compliance-constraints §2a``).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import datetime

from app.documents.base import DocumentSection
from app.engine.duration import minutes_to_working_days
from app.models import (
    HARD_CONSTRAINTS,
    CalendarInUse,
    ConstraintType,
    DaysThatDiffer,
    ReadCheck,
    Relation,
    RelationType,
    ResourceType,
    Schedule,
    Task,
    WorkingTime,
)

MAX_BLOCK_CHARS = 4000
"""Characters of rows written under one repeated header.

Below ``app.knowledge.corpus.DEFAULT_MAX_CHUNK_CHARS`` (6000) with room
for the header, so a block is never split mid-row by the workspace
index. ``tests/test_schedule_text.py`` asserts the relation rather than
the two numbers.
"""

NO_STATUS_DATE = (
    "Status date: NOT SET in this file. Do not infer one from the task "
    "dates. Whether work is late, or progress is current, cannot be judged "
    "against a status date this file does not state."
)

NOT_READ = (
    "Not included here, so their absence below says nothing about the file: "
    "notes, custom fields, money, earned value, the units of resource "
    "assignments, baselines 1 to 10, early and late dates, the calendars of "
    "resources, and the parts of a split task. "
    "Level-of-effort, rolling-wave and margin tasks are not identified."
)

DRIVING_PATHS = (
    "The driving path to a task is not in this text. For a file attached to the "
    "conversation, this tool calculates it when a question names the task's Unique ID, and "
    'gives it under "DRIVING PATH TO UID" and that number. For a file in a project '
    "workspace it cannot. Asked for a path that is not there, say which of the two is "
    "missing, the Unique ID or the attached file. Do not work a path out from the links."
)

NO_CALENDAR = (
    "No calendar was read either: neither the working hours of the week nor "
    "the holidays. Do not assume them."
)

CALENDARS = (
    "Microsoft Project works out dates and slack from these. A row of the task "
    "list follows the project's calendar unless it is listed under another one, or "
    "as having one that was not read. A day off, a day worked at hours of its own "
    "or a special work week replaces the usual week on its dates. One entry can "
    "stand for several days, or for a day in each of several years, so the number "
    "of entries is not a number of days. The calendars of resources were not "
    "read, and one can move a task that the resource is assigned to. Durations in "
    "days are not affected by the hours here: they use the project's setting, "
    "stated in the summary."
)

_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = (
    "January February March April May June July August September October November December"
).split()
_POSITIONS = ("first", "second", "third", "fourth", "last")
# PjExceptionItem names 3 to 9. 0 to 2 are only on the page of the XML form:
# learn.microsoft.com/office-project/xml-data-interchange/monthitem-element
_MONTH_ITEMS = ("day", "weekday", "weekend day", "Sunday", *_DAYS[:6])

STOP_AND_RESUME = (
    "Stop is where the completed part of a task ends and Resume is where the "
    "rest is scheduled to begin, as Microsoft Project gives them; both are "
    "blank until progress is entered. Resume is normally the next working "
    "time after Stop, so a night or a weekend between them is not a split. "
    "On a completed task both show its finish. On a summary row neither says "
    "how far it has got: both are an early date from the work under it. "
    "A split inside the completed part, or inside the rest, does not show in "
    "these two dates."
)

_CONSTRAINT_NAMES: dict[ConstraintType, str] = {
    ConstraintType.AS_SOON_AS_POSSIBLE: "As Soon As Possible",
    ConstraintType.AS_LATE_AS_POSSIBLE: "As Late As Possible",
    ConstraintType.MUST_START_ON: "Must Start On",
    ConstraintType.MUST_FINISH_ON: "Must Finish On",
    ConstraintType.START_NO_EARLIER_THAN: "Start No Earlier Than",
    ConstraintType.START_NO_LATER_THAN: "Start No Later Than",
    ConstraintType.FINISH_NO_EARLIER_THAN: "Finish No Earlier Than",
    ConstraintType.FINISH_NO_LATER_THAN: "Finish No Later Than",
}


def _cell(value: str) -> str:
    """One line of text that cannot be mistaken for a column boundary."""
    return " ".join(value.split()).replace("|", "/")


def _number(value: float) -> str:
    """Two decimals, or four for a value two would round to zero."""
    for places in (2, 4):
        text = f"{value:.{places}f}".rstrip("0").rstrip(".")
        if value == 0 or text not in ("0", "-0"):
            break
        # A two-minute slack is not zero slack, and the lists below say so.
    return "0" if text == "-0" else text


def _date(value: datetime | None) -> str:
    """Date and time as stored. The zone is not printed.

    The parser labels Project's local wall-clock times UTC because the
    model requires a zone (``mpp-parsing-com-automation §3.10``, AM1).
    Printing that label would state a zone the file does not.
    """
    return "" if value is None else value.strftime("%Y-%m-%d %H:%M")


_CONTINUED = "(row continued)"


def _split_long_row(cells: list[str]) -> list[list[str]]:
    """A row too long for one block, as several that repeat its first cell.

    A finish milestone can have nine hundred predecessors, or a task four
    hundred resources. Cut by length alone, UID 10474 becomes ``1`` in one
    passage and ``0474`` in the next, and the rest of the list belongs to
    no task. Every cell is cut to the same limit, the largest at which a
    row fits, so it does not matter which cell is long or how many are.
    """
    if len(" | ".join(cells)) <= MAX_BLOCK_CHARS:
        return [cells]
    # Room for the separators, and for the marker in every cell that has
    # nothing left to say on a later row.
    room = MAX_BLOCK_CHARS - len(cells) * (len(" | ") + len(_CONTINUED))
    limit, left = room, len(cells)
    for length in sorted(len(cell) for cell in cells):
        limit = room // left
        if length > limit:
            break
        room -= length
        left -= 1
    parts = [list(_cut(cell, limit)) for cell in cells]
    return [
        [
            cells[0]
            if i == 0
            else parts[i][number]
            if number < len(parts[i])
            else _CONTINUED
            for i in range(len(cells))
        ]
        for number in range(max(len(part) for part in parts))
    ]


def _cut(text: str, limit: int) -> Iterator[str]:
    """``text`` in pieces of at most ``limit``, between list items if it can."""
    while len(text) > limit:
        window = text[:limit]
        # Resources are joined with semicolons and may have commas inside a
        # name, so the semicolon is tried first.
        at = next(
            (at for sep in ("; ", ", ", " ") if (at := window.rfind(sep)) > 0), 0
        )
        # The separator stays with the piece before it: a comma may belong
        # to a name, and dropping it would change the file's own words.
        end = at + 1 if at > 0 else limit
        yield text[:end].rstrip()
        text = text[end:].lstrip()
    yield text


def _table(
    title: str,
    columns: Sequence[tuple[str, Callable[[object], str]]],
    rows: Sequence[object],
) -> str:
    """Rows under a repeated header, dropping columns that are all empty.

    The dropped columns are named once, on the first block. "No task has
    a deadline" is a fact about the file; a column that vanished without
    a word is not one.
    """
    rendered = [[_cell(read(row)) for _, read in columns] for row in rows]
    kept = [i for i in range(len(columns)) if any(row[i] for row in rendered)]
    dropped = [columns[i][0] for i in range(len(columns)) if i not in kept]
    header = "Columns: " + " | ".join(columns[i][0] for i in kept)
    lines = [
        " | ".join(piece)
        for row in rendered
        for piece in _split_long_row([row[i] for i in kept])
    ]

    blocks: list[list[str]] = [[]]
    used = 0
    for line in lines:
        if blocks[-1] and used + len(line) + 1 > MAX_BLOCK_CHARS:
            blocks.append([])
            used = 0
        blocks[-1].append(line)
        used += len(line) + 1

    out: list[str] = []
    for number, block in enumerate(blocks, start=1):
        heading = title if len(blocks) == 1 else f"{title}, part {number} of {len(blocks)}"
        out.append("\n".join([heading, header, *block]))
    if dropped:
        out.insert(0, f"{title}: empty for every row, so not shown: {', '.join(dropped)}.")
    return "\n\n".join(out)


def identity(schedule: Schedule) -> str:
    """What tells two versions of one schedule apart, for a heading."""
    if schedule.status_date is not None:
        return f"status date {_date(schedule.status_date)}"
    return f"no status date, project finish {_date(schedule.project_finish) or 'not stated'}"


class _View:
    """The lookups the sections share, computed once."""

    def __init__(self, schedule: Schedule) -> None:
        self.schedule = schedule
        self.hours = schedule.project_calendar_hours_per_day
        self.tasks = sorted(schedule.tasks, key=lambda t: (t.task_id, t.unique_id))
        # A summary's dates, slack and progress are roll-ups of the rows
        # beneath it. Counting both would count the same work twice.
        # An inactive task is out of the plan and counts toward nothing.
        self.work = [t for t in self.tasks if not t.is_summary and t.is_active]
        inactive = {t.unique_id for t in self.tasks if not t.is_active}
        # A link into work that is out of the plan is not in the plan. The
        # task list still shows it, on the inactive task's own row.
        self.links = [
            link
            for link in schedule.relations
            if inactive.isdisjoint((link.predecessor_unique_id, link.successor_unique_id))
        ]
        self.live_assignments = [
            a for a in schedule.assignments if a.task_unique_id not in inactive
        ]
        self.unread_links = set(schedule.tasks_with_unread_links)
        self.predecessors: dict[int, list[Relation]] = defaultdict(list)
        for link in schedule.relations:
            self.predecessors[link.successor_unique_id].append(link)
        self.has_predecessor = {link.successor_unique_id for link in self.links}
        self.has_successor = {link.predecessor_unique_id for link in self.links}
        self.resource_names = {r.unique_id: r.name for r in schedule.resources}
        self.assignments = defaultdict(list)
        for assignment in schedule.assignments:
            self.assignments[assignment.task_unique_id].append(assignment)

        # On every heading, because a workspace passage arrives alone. Two
        # revisions of one schedule differ here first.
        self.identity = identity(schedule)

    def days(self, minutes: int) -> str:
        return _number(minutes_to_working_days(minutes, self.hours))

    def link(self, link: Relation) -> str:
        text = f"{link.predecessor_unique_id}{link.relation_type.name}"
        if link.lag_minutes:
            sign = "+" if link.lag_minutes > 0 else "-"
            text += f"{sign}{self.days(abs(link.lag_minutes))}d"
        return text


def _held_to(check: ReadCheck) -> str:
    """What the read was held to, and what that does not cover.

    Scoped on purpose. It can stand beside a list of things that were not
    read, and "complete" by itself would contradict that list.
    """
    rows = f"{check.tasks} are tasks and {check.rows_blank} are blank"
    if check.rows_unanswered:
        rows += (
            f", and {check.rows_unanswered} more would not answer and are blank by "
            f"Microsoft Project's own count"
        )
    if check.leaves_out_external_tasks:
        difference = (
            f" Its count of tasks leaves out the {check.external_tasks} row(s) that stand "
            f"for tasks in other projects."
        )
    elif not check.counts_agree:
        difference = (
            " Every row of both tables was read, so nothing in them is missing here; what "
            "Project's count takes in is not known."
        )
    else:
        difference = ""
    nobody = (
        f"; {check.assignments_without_resource} of them name no resource"
        if check.assignments_without_resource
        else ""
    )
    another_way = (
        f"; {check.values_shown_another_way} of the answers could not be shown as given, "
        f"and the notes below say which"
        if check.values_shown_another_way
        else ""
    )
    links = (
        f"links, {check.links_not_followed} of which are not followed and are quoted below,"
        if check.links_not_followed
        else "links,"
    )
    return (
        f"Read check: the task table has {check.rows_before} rows; {rows}. Microsoft "
        f"Project counts {check.tasks_counted} tasks and {check.resources_counted} "
        f"resources, and this reader read {check.tasks} and {check.resources}.{difference} "
        f"The tasks list {check.assignments_listed} resource assignments and all "
        f"{check.assignments_read} were read{nobody}. Every value this tool asks "
        f"Microsoft Project for was given{another_way}. This check does not cover {links} "
        f"nor what this tool does not ask for, which is listed above."
    )


def _summary(view: _View, reader: str) -> str:
    schedule, work = view.schedule, view.work
    started = [t for t in work if t.actual_start is not None or t.percent_complete > 0]
    complete = [t for t in work if t.percent_complete >= 100]
    touched = {t.unique_id for t in started} | {t.unique_id for t in complete}
    not_started = [t for t in work if t.unique_id not in touched]
    summaries = [t for t in view.tasks if t.is_summary]
    inactive = [t for t in view.tasks if not t.is_active and not t.is_summary]
    links = Counter(link.relation_type for link in view.links)
    link_mix = ", ".join(f"{kind.name} {links[kind]}" for kind in RelationType if links[kind])

    lines = [
        f"SCHEDULE SUMMARY ({view.identity})",
        f"Read by: {reader}",
        "Tasks are identified by UID (Microsoft Project's Unique ID), which "
        "does not change between versions of a schedule. The ID column is "
        "the row number and does change.",
        f"Durations, slack and lags are in working days of "
        f"{_number(view.hours)} hours, the project's setting. Anything "
        f"entered as elapsed time is converted the same way, so one elapsed "
        f"day reads as {_number(24 / view.hours)} days. Dates and times are "
        f"as the file states them; it names no time zone.",
        "Dates, slack and the critical flag are Microsoft Project's own "
        "values. This tool did not recalculate the schedule. The counts and "
        "the points to check below were counted by this tool.",
        STOP_AND_RESUME,
        NOT_READ,
        DRIVING_PATHS,
        *([] if schedule.calendars_in_use else [NO_CALENDAR]),
        *([_held_to(schedule.read_check)] if schedule.read_check is not None else []),
        "",
        NO_STATUS_DATE
        if schedule.status_date is None
        else f"Status date: {_date(schedule.status_date)}",
        f"Project start: {_date(schedule.project_start) or 'not stated'}",
        f"Project finish: {_date(schedule.project_finish) or 'not stated'}",
        f"Rows: {len(view.tasks)}, of which {len(summaries)} are summary tasks "
        f"and {len(inactive)} are inactive. The task counts below leave both "
        f"out; the link and assignment counts leave out inactive tasks.",
        f"Tasks: {len(work)}, of which {sum(t.is_milestone for t in work)} "
        f"are milestones.",
        f"Complete: {len(complete)}. Started and not complete: "
        f"{len([t for t in started if t.percent_complete < 100])}. "
        f"Not started: {len(not_started)}.",
        f"Links: {len(view.links)}" + (f" ({link_mix})." if link_mix else "."),
        f"Resources: {len(schedule.resources)}. Assignments: "
        f"{len(view.live_assignments)}.",
    ]
    if schedule.reader_notes:
        lines += [
            "",
            "THE READER COULD NOT READ EVERYTHING. The task list below omits "
            "or approximates the following:",
        ]
    delayed = schedule.tasks_delayed_by_leveling
    # A blank line before each note lets an index split between them.
    return "\n\n".join(
        [
            "\n".join(lines),
            *(f"- Not read: {' '.join(note.split())}." for note in schedule.reader_notes),
            *(
                [
                    _listing(
                        "Delayed by resource leveling stored in the file, which their "
                        "dates include and no link explains",
                        [str(uid) for uid in delayed],
                        len(work),
                    )
                ]
                if delayed
                else []
            ),
        ]
    )


def _listing(label: str, items: Sequence[str], total: int, sep: str = ", ") -> str:
    """``label``, a count and every item, cut into blocks that repeat it.

    A list of two thousand UIDs is longer than one retrieval passage, and
    the second half of it without a label is two thousand bare numbers.
    """
    if not items:
        return f"- {label}: none."
    if len(items) == total and total > 1:
        return f"- {label}: all {total} tasks."
    blocks: list[list[str]] = [[]]
    used = 0
    for item in items:
        if blocks[-1] and used + len(item) + 2 > MAX_BLOCK_CHARS:
            blocks.append([])
            used = 0
        blocks[-1].append(item)
        used += len(item) + 2
    return "\n\n".join(
        f"- {label}: {len(items)}"
        + (f", part {number} of {len(blocks)}" if len(blocks) > 1 else "")
        + f". {sep.join(block)}"
        for number, block in enumerate(blocks, start=1)
    )


def _points_to_check(view: _View) -> str:
    """Conditions counted from the task list, each with its definition.

    These are not metric results. The DCMA assessment lives in
    ``app/metrics`` with its own exclusions and thresholds, and a count
    here that looked like one of those would be a second answer to the
    same question.
    """
    work, incomplete = view.work, [t for t in view.work if t.percent_complete < 100]
    no_baseline = [t for t in work if t.baseline_start is None and t.baseline_finish is None]
    checks: list[tuple[str, list[Task]]] = [
        (
            "Incomplete tasks Microsoft Project flags critical",
            [t for t in incomplete if t.is_critical_from_msp],
        ),
        (
            "Incomplete tasks with negative total slack",
            [t for t in incomplete if t.total_slack_minutes < 0],
        ),
        (
            "Tasks with no predecessor link of their own",
            [
                t
                for t in work
                if t.unique_id not in view.has_predecessor
                and t.unique_id not in view.unread_links
            ],
        ),
        (
            "Tasks with no successor link of their own"
            + (
                " (may include tasks whose successor link could not be read)"
                if view.unread_links
                else ""
            ),
            [t for t in work if t.unique_id not in view.has_successor],
        ),
        (
            "Tasks with a date constraint that can stop logic moving them "
            "(Must Start On, Must Finish On, Start or Finish No Later Than)",
            [t for t in work if t.constraint_type in HARD_CONSTRAINTS],
        ),
        ("Tasks with no baseline start or finish", no_baseline),
        (
            "Incomplete tasks with no resource assigned, milestones excluded",
            [
                t
                for t in incomplete
                if not t.is_milestone and not view.assignments[t.unique_id]
            ],
        ),
    ]
    if view.unread_links:
        checks.append(
            (
                "Tasks with a predecessor link this tool could not read, so not "
                "counted as having none",
                [t for t in work if t.unique_id in view.unread_links],
            )
        )
    if view.schedule.status_date is not None:
        # By day: the status date's time of day is a default nobody chose,
        # and work done on the day itself is not in the future.
        status = view.schedule.status_date.date()
        checks.append(
            (
                "Tasks with an actual date after the status date",
                [
                    t
                    for t in work
                    if (t.actual_start is not None and t.actual_start.date() > status)
                    or (t.actual_finish is not None and t.actual_finish.date() > status)
                ],
            )
        )
        checks.append(
            (
                "Incomplete tasks whose finish is before the status date",
                [t for t in incomplete if t.finish is not None and t.finish.date() < status],
            )
        )

    lines = [
        f"POINTS TO CHECK ({view.identity})",
        "Conditions this tool counted in the task list, with the UIDs that "
        "meet each. They are not DCMA or any other metric results, apply no "
        "threshold, and are not findings of error. Summary and inactive "
        "tasks are left out, and a link on a summary task is not credited "
        "to the tasks beneath it.",
    ]
    lines += [
        _listing(label, [f"UID {uid}" for uid in sorted(t.unique_id for t in found)], len(work))
        for label, found in checks
    ]

    links = sorted(
        view.links,
        key=lambda x: (x.successor_unique_id, x.predecessor_unique_id),
    )
    for label, wanted in (
        ("Links with a lead (negative lag)", [x for x in links if x.lag_minutes < 0]),
        ("Links with a lag", [x for x in links if x.lag_minutes > 0]),
    ):
        shown = [f"{view.link(x)} into UID {x.successor_unique_id}" for x in wanted]
        # No total: "all 3 tasks" would be the wrong noun for links.
        lines.append(_listing(label, shown, 0))
    # A blank line between conditions lets an index split between them.
    return "\n\n".join(lines)


def _task_table(view: _View) -> str:
    def kind(task: Task) -> str:
        if task.is_summary:
            return "summary"
        return "milestone" if task.is_milestone else "task"

    def flags(task: Task) -> str:
        # Only ever stated when true. A reader that cannot see these
        # fields leaves them false, and "not LOE" would then be a claim.
        named = (
            (not task.is_active, "INACTIVE"),
            (task.is_loe, "level of effort"),
            (task.is_rolling_wave, "rolling wave"),
            (task.is_schedule_margin, "schedule margin"),
        )
        return ", ".join(name for present, name in named if present)

    def baseline_duration(task: Task) -> str:
        # The parser stores 0 for "no baseline". Beside two empty dates
        # that zero would read as a baselined milestone.
        if task.baseline_start is None and task.baseline_finish is None:
            return ""
        return view.days(task.baseline_duration_minutes)

    def constraint(task: Task) -> str:
        if task.constraint_type is ConstraintType.AS_SOON_AS_POSSIBLE:
            return ""
        name = _CONSTRAINT_NAMES[task.constraint_type]
        return f"{name} {_date(task.constraint_date)}".strip()

    def resources(task: Task) -> str:
        return "; ".join(
            view.resource_names.get(a.resource_unique_id) or f"resource UID {a.resource_unique_id}"
            for a in view.assignments[task.unique_id]
        )

    columns: list[tuple[str, Callable[[Task], str]]] = [
        ("UID", lambda t: str(t.unique_id)),
        ("ID", lambda t: str(t.task_id)),
        ("WBS", lambda t: t.wbs),
        ("Outline level", lambda t: str(t.outline_level)),
        ("Name", lambda t: t.name),
        ("Kind", kind),
        ("Flags", flags),
        ("Duration (days)", lambda t: view.days(t.duration_minutes)),
        ("Start", lambda t: _date(t.start)),
        ("Finish", lambda t: _date(t.finish)),
        ("Complete (%)", lambda t: _number(t.percent_complete)),
        ("Remaining (days)", lambda t: view.days(t.remaining_duration_minutes)),
        ("Total slack (days)", lambda t: view.days(t.total_slack_minutes)),
        ("Free slack (days)", lambda t: view.days(t.free_slack_minutes)),
        ("Critical", lambda t: "yes" if t.is_critical_from_msp else "no"),
        ("Baseline start", lambda t: _date(t.baseline_start)),
        ("Baseline finish", lambda t: _date(t.baseline_finish)),
        ("Baseline duration (days)", baseline_duration),
        ("Actual start", lambda t: _date(t.actual_start)),
        ("Actual finish", lambda t: _date(t.actual_finish)),
        ("Stop (end of the completed part; not so on a summary row)", lambda t: _date(t.stop)),
        ("Resume (start of the rest; not so on a summary row)", lambda t: _date(t.resume)),
        ("Constraint (blank = As Soon As Possible)", constraint),
        ("Deadline", lambda t: _date(t.deadline)),
        (
            "Predecessors (UID, link type, lag)",
            lambda t: ", ".join(view.link(x) for x in view.predecessors[t.unique_id]),
        ),
        ("Resources", resources),
    ]
    return _table(f"TASKS ({view.identity})", columns, view.tasks)


def _and(items: Sequence[str]) -> str:
    return " and ".join(part for part in (", ".join(items[:-1]), *items[-1:]) if part)


def _hours(hours: Iterable[WorkingTime]) -> str:
    return _and(
        [
            "-".join(f"{m // 60:02d}:{m % 60:02d}" for m in (each.from_minute, each.to_minute))
            for each in hours
        ]
    )


def _week(week: Sequence[Sequence[WorkingTime]], without_hours: str) -> str:
    """The seven days from Monday, those with the same hours said once."""
    alike: dict[str, list[int]] = defaultdict(list)
    for day in range(7):
        alike[_hours(week[(day + 1) % 7])].append(day)  # the model starts on Sunday
    if len(alike) == 1:
        (hours,) = alike
        return f"every day {hours or without_hours}"
    said = []
    for hours, days in sorted(alike.items(), key=lambda item: not item[0]):
        runs: list[list[int]] = []
        for day in days:
            if runs and runs[-1][-1] == day - 1:
                runs[-1].append(day)
            else:
                runs.append([day])
        names = [
            f"{_DAYS[run[0]]} to {_DAYS[run[-1]]}"
            if len(run) > 2
            else _and([_DAYS[day] for day in run])
            for run in runs
        ]
        said.append(f"{_and(names)} {hours or without_hours}")
    return "; ".join(said)


def _pattern(each: DaysThatDiffer) -> str:
    """When it repeats, or "" for one this tool has no words for."""

    def every(unit: str) -> str:
        return f"every {unit}" if each.period <= 1 else f"every {each.period} {unit}s"

    month = _MONTHS[each.month - 1] if 1 <= each.month <= 12 else ""
    positional = (
        f"on the {_POSITIONS[each.month_position]} {_MONTH_ITEMS[each.month_item]}"
        if 0 <= each.month_position < len(_POSITIONS) and 0 <= each.month_item < len(_MONTH_ITEMS)
        else ""
    )
    days = _and([name for i, name in enumerate(_DAYS) if each.days_of_week & 1 << (i + 1) % 7])
    match each.kind:
        case 1 | 7:
            # Project gives no period with a daily one, so its own count has
            # to agree before the days between are called days off.
            step = max(1, each.period)
            agrees = each.occurrences == (each.finish - each.start).days // step + 1
            return every("day") if agrees else ""
        case 2 if month and 1 <= each.month_day <= 31:
            return f"every year on {each.month_day} {month}"
        case 3 if month and positional:
            return f"every year {positional} of {month}"
        case 4 if 1 <= each.month_day <= 31:
            return f"{every('month')} on day {each.month_day}"
        case 5 if positional:
            return f"{every('month')} {positional}"
        case 6 if days:
            return f"{every('week')} on {days}"
    return ""


def _when(each: DaysThatDiffer) -> str:
    """The days one exception stands for. Its bounds are not a run of days
    off unless it is a daily one, so a pattern is always said as one."""
    bounds = f"{each.start} to {each.finish}"
    pattern = _pattern(each)
    if pattern == "every day":
        said = str(each.start) if each.start == each.finish else bounds
    else:
        pattern = pattern or "in a repeating pattern this tool has no words for"
        said = f"{pattern}, {each.occurrences} times from {bounds}"
    return said + (f" ({_cell(each.name)})" if each.name else "")


def _calendars(view: _View) -> str:
    """The hours, the holidays and who follows them, in passages that each
    name their calendar: a workspace hands them out one by one."""

    def written(calendar: CalendarInUse) -> list[str]:
        name = f'Calendar "{_cell(calendar.name)}"'
        named = len(calendar.task_unique_ids)
        if calendar.is_projects:
            head = (
                f"{name}, the project's own. {named} row(s) of the task list name it and "
                f"{of_no_calendar}"
            )
            follow = []
        else:
            head = f"{name}. {named} row(s) of the task list name it"
            follow = [
                _listing(
                    f"{name}, tasks that follow it",
                    [f"UID {uid}" for uid in sorted(calendar.task_unique_ids)],
                    0,
                )
            ]
        exceptions = sorted(calendar.exceptions, key=lambda e: (e.start, e.finish))
        weeks = [
            f"{each.start} to {each.finish}"
            + (f" ({_cell(each.name)})" if each.name else "")
            + f": {_week(each.week, 'either off or at the usual hours')}"
            for each in sorted(calendar.work_weeks, key=lambda w: (w.start, w.finish))
        ]
        return [
            f"{head}. Where a row has a resource, a resource's calendar, which was not read, "
            f"can apply as well. Usual week: {_week(calendar.week, 'not worked')}.",
            _listing(
                f"{name}, entries for days off",
                [_when(e) for e in exceptions if not e.hours],
                0,
                "; ",
            ),
            _listing(
                f"{name}, entries for days worked at hours of their own",
                [f"{_when(e)} {_hours(e.hours)}" for e in exceptions if e.hours],
                0,
                "; ",
            ),
            *(
                [
                    _listing(f"{name}, special work weeks", weeks, 0, "; ")
                    + ". For a day said to be either, Microsoft Project does not say which"
                ]
                if weeks
                else []
            ),
            *follow,
        ]

    schedule = view.schedule
    unread = sorted(schedule.tasks_with_unread_calendars)
    none = len(view.tasks) - len(unread) - sum(
        len(calendar.task_unique_ids) for calendar in schedule.calendars_in_use
    )
    of_no_calendar = f"{none} name no calendar, which means the project's"
    if schedule.read_check is not None and schedule.read_check.external_tasks:
        of_no_calendar += (
            ". Rows for tasks of other projects are counted here too, and what those follow "
            "in their own file is not known"
        )
    gaps = []
    if not any(calendar.is_projects for calendar in schedule.calendars_in_use):
        gaps.append(
            "The project's own calendar was not read, so its hours and holidays are not "
            "known. Do not assume them, and do not take another calendar's for them. "
            f"{none} row(s) of the task list name no calendar, which means the project's."
        )
    if unread:
        gaps.append(
            _listing(
                "Tasks whose own calendar was not read, so their hours and holidays are not "
                "known and they do not follow the project's",
                [f"UID {uid}" for uid in unread],
                0,
            )
        )
    return "\n\n".join(
        [
            f"CALENDARS ({view.identity})\n{CALENDARS}",
            *gaps,
            *(said for calendar in schedule.calendars_in_use for said in written(calendar)),
        ]
    )


def _resource_table(view: _View) -> str:
    tasks: dict[int, set[int]] = defaultdict(set)
    work: Counter[int] = Counter()
    for assignment in view.live_assignments:
        tasks[assignment.resource_unique_id].add(assignment.task_unique_id)
        work[assignment.resource_unique_id] += assignment.work_minutes

    columns = [
        ("UID", lambda r: str(r.unique_id)),
        ("Name", lambda r: r.name),
        ("Type", lambda r: r.resource_type.name.lower()),
        ("Group", lambda r: r.group),
        ("Tasks assigned (inactive left out)", lambda r: str(len(tasks[r.unique_id]))),
        (
            # Project stores a quantity, not time, against a material and
            # nothing meaningful against a cost resource.
            "Work (hours, work resources only)",
            lambda r: _number(work[r.unique_id] / 60)
            if r.resource_type is ResourceType.WORK
            else "",
        ),
    ]
    ordered = sorted(view.schedule.resources, key=lambda r: (r.resource_id, r.unique_id))
    return _table(f"RESOURCES ({view.identity})", columns, ordered)


def schedule_sections(schedule: Schedule, *, reader: str) -> tuple[DocumentSection, ...]:
    """The schedule as sections, summary first and the task list last.

    ``reader`` is the sentence that says what read the file. Two readers
    of one file can disagree, so the text always says which one spoke.
    An empty schedule still yields its summary: "this file has no tasks"
    is a finding, and an empty extraction would be reported to the model
    as a file nobody could read.
    """
    view = _View(schedule)
    sections = [DocumentSection(label="Schedule summary", text=_summary(view, reader))]
    if view.tasks:
        sections.append(
            DocumentSection(label="Points to check", text=_points_to_check(view))
        )
    if schedule.calendars_in_use:
        sections.append(DocumentSection(label="Calendars", text=_calendars(view)))
    if schedule.resources:
        sections.append(
            DocumentSection(
                label="Resources",
                text=_resource_table(view),
                row_count=len(schedule.resources),
            )
        )
    if view.tasks:
        sections.append(
            DocumentSection(
                label="Tasks", text=_task_table(view), row_count=len(view.tasks)
            )
        )
    return tuple(sections)


__all__ = ["MAX_BLOCK_CHARS", "NOT_READ", "NO_STATUS_DATE", "schedule_sections"]
