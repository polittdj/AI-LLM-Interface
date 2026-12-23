"""The driving path to a task the question names, calculated and put into words.

On 2026-12-23 the operator asked how many tasks on the driving path to one task
were not complete. The model answered that it had been given no driving path,
which was true, and offered to walk the links by hand, which is how such a
count comes out wrong. The count is arithmetic over the file's links, dates and
calendars, so this tool does it, and the model says it.

It is worked out when a question names the task, because each of the thousands
of tasks in a file has a path of its own.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from app.documents.schedule_text import (
    _cell,
    _date,
    _listing,
    _number,
    _table,
    identity,
)
from app.engine.driving_trace import (
    DrivingPaths,
    DrivingTrace,
    MeasuredLink,
    last_to_finish_under,
    summary_links,
)
from app.models import Relation, Schedule

HEADING = "DRIVING PATH TO UID"
MOST_PATHS = 6
"""Paths given with one question. The latest named come first."""

# A number, whole, that is not the start of a date, a time or a decimal.
_NUMBER = r"\d{1,9}(?!\d|[./:-]\d|[a-z])"
# ... and that does not count something.
_NO_COUNT = (
    r"(?!\s*(?:%|percent\b|[dwh]\b|(?:working |calendar |elapsed )?(?:days?|weeks?|months?|"
    r"hours?|minutes?|years?|tasks?|activities|milestones|predecessors|successors|links)\b))"
)
_NAMED = re.compile(
    r"\bu(?:nique)?[\s_-]*(?:task[\s_-]*)?(?:ids?|identifiers?)(?![a-z])"
    r"(?:[\s:#=*_()\[\]\"'`-]|\b(?:is|are|of|no|numbers?)\b\.?)*"
    rf"({_NUMBER}(?:\s*(?:,|;|/|&|\band\b|\bor\b|\bto\b|\bvs\b\.?)\s*(?:(?:and|or)\s+)?"
    rf"{_NUMBER}{_NO_COUNT})*)",
    re.IGNORECASE,
)
# "the driving path to 42", "what drives task 42". Not "task ID 42" and not
# "row 42": that is the other number, and the model asks.
_ONE = rf"(?:the\s+)?(?:(?:task|activity|milestone)\s+)?#?({_NUMBER}){_NO_COUNT}"
_MEANT = re.compile(
    rf"\bpath\b[^.?!\n]{{0,60}}?\b(?:to|for|of|into)\s+{_ONE}|\bdriv(?:e|es|en|ing)\s+{_ONE}",
    re.IGNORECASE,
)


def tasks_named(questions: Iterable[str]) -> tuple[int, ...]:
    """The Unique IDs the analyst's questions name, the latest question's first.

    "Unique ID 42" and "UID 42" always. A number without those words only
    where a path goes to it or something drives it.
    """
    found: dict[int, None] = {}
    for question in reversed(list(questions)):
        named = [n for match in _NAMED.finditer(question) for n in re.findall(r"\d+", match[1])]
        named += [match[1] or match[2] for match in _MEANT.finditer(question)]
        found.update(dict.fromkeys(int(n) for n in named))
    return tuple(found)


_HOW = (
    "Calculated by this tool from the dates, links and calendars that Microsoft Project "
    "gave for this file. From the task itself backwards: a predecessor is on the path when "
    "its link has no working time to spare, lag counted, and every such link is followed. "
    "Completed tasks are followed too. The calendars of resources were not read: where one "
    "moved a task, a link can show slack that nobody has, and the path can end there too "
    "early. The number is read as the Unique ID, not as the row "
    "number, which Project calls ID. Give these figures as they stand. Do not count again "
    "from the task list, and do not add tasks from there."
)


def driving_path_text(schedule: Schedule, target: int, *, file: str) -> str:
    """The path to ``target`` in ``file``, its counts first and then its tasks."""
    heading = f"{HEADING} {target} in {_cell(file)} ({identity(schedule)})"
    tasks = {t.unique_id: t for t in schedule.tasks}
    if target not in tasks:
        return f"{heading}\nThis file has no task with Unique ID {target}."
    paths = DrivingPaths(schedule)
    if target not in paths:
        return (
            f"{heading}\nUID {target} is inactive in this file. An inactive task is not "
            f"scheduled, so nothing drives it."
        )
    if tasks[target].is_summary:
        last = last_to_finish_under(schedule, target)
        return (
            f"{heading}\nUID {target} is a summary task. Its dates are those of the tasks under "
            f"it, so it has no driving path of its own. Ask the analyst whether the path to one "
            f"of these is meant, and do not count one yourself.\n"
            + _listing("Under it, the work that finishes last", _uids(last), 0)
        )
    trace = paths.to(target)
    on_path = [tasks[uid] for uid in trace.tasks]
    complete = [t for t in on_path if t.percent_complete >= 100]
    incomplete = [t for t in on_path if t.percent_complete < 100]
    started = [t for t in incomplete if t.percent_complete > 0 or t.actual_start is not None]
    itself = "complete" if tasks[target].percent_complete >= 100 else "not complete"

    doubts = _doubts(schedule, trace)

    drives: dict[int, list[str]] = {uid: [] for uid in trace.tasks}
    for link in trace.driving:
        drives[link.relation.predecessor_unique_id].append(_into(link))
    columns = [
        ("UID", lambda t: str(t.unique_id)),
        ("Name", lambda t: t.name),
        ("Start", lambda t: _date(t.start)),
        ("Finish", lambda t: _date(t.finish)),
        ("Complete (%)", lambda t: _number(t.percent_complete)),
        ("Drives (UID, link type)", lambda t: ", ".join(drives[t.unique_id])),
    ]
    parts = [
        f"{heading}\n{_HOW}",
        f"Tasks on the driving path to UID {target}, UID {target} itself included: "
        f"{len(on_path)}.\n"
        f"Of these, not 100% complete: {len(incomplete)} ({len(started)} started and "
        f"{len(incomplete) - len(started)} not started). 100% complete: {len(complete)}. "
        f"UID {target} itself is {itself} and is in these counts."
        + (
            " THESE COUNTS ARE NOT CERTAIN. Say so with them, and why: the reasons follow."
            if doubts
            else ""
        ),
        *doubts,
        _listing("On the path and not 100% complete", _uids(t.unique_id for t in incomplete), 0),
        _table(f"{heading}: its tasks in order of start, and itself last", columns, on_path),
    ]
    return "\n\n".join(parts)


def _uids(unique_ids: Iterable[int]) -> list[str]:
    return [f"UID {uid}" for uid in unique_ids]


def _into(link: MeasuredLink) -> str:
    said = f"{link.relation.successor_unique_id} {link.relation.relation_type.name}"
    if link.through:
        said += f" through inactive UID {', '.join(map(str, link.through))}"
    return said


def _doubts(schedule: Schedule, trace: DrivingTrace) -> list[str]:
    """Why the path could be longer or shorter than this, each with its links."""

    def pairs(links: Iterable[Relation]) -> list[str]:
        return [
            f"UID {x.predecessor_unique_id} to UID {x.successor_unique_id}" for x in links
        ]

    measured = (*trace.driving, *trace.others)
    unread = set(schedule.tasks_with_unread_links)
    reasons = (
        (
            "Tasks on the path with a predecessor link that this tool could not read",
            _uids(uid for uid in trace.tasks if uid in unread),
        ),
        (
            "Links into the path that could not be measured, because a date, a calendar or "
            "the kind of a lag is not known. What lies behind them is not in the counts",
            pairs(x.relation for x in trace.not_measured),
        ),
        (
            "Links whose slack is not certain, because the working hours of a day between "
            "the tasks were not understood, or a lag runs between two calendars",
            pairs(x.relation for x in measured if not x.certain),
        ),
        (
            "Links whose successor began or ended before the link allows. They are followed "
            "where that is still to come, and not where it has happened. SSI's way with "
            "these is not known",
            pairs(x.relation for x in measured if x.slack_minutes < 0),
        ),
        (
            "Links on summary tasks over or before the path. They hold the work under the "
            "summary as well, and are not followed down to it",
            pairs(summary_links(schedule, trace.tasks)),
        ),
    )
    return [_listing(said, found, 0) for said, found in reasons if found]


def paths_asked_for(schedules: Sequence[tuple[str, Schedule]], questions: Iterable[str]) -> str:
    """What to send beside ``questions`` about these files, or ``""``."""
    if not schedules:
        return ""
    named = tasks_named(questions)
    in_a_file = {t.unique_id for _, schedule in schedules for t in schedule.tasks}
    found = [uid for uid in named if uid in in_a_file]
    unknown = [uid for uid in named if uid not in in_a_file]
    said = [
        driving_path_text(schedule, uid, file=file)
        for uid in (*found[:MOST_PATHS], *unknown[:MOST_PATHS])
        for file, schedule in schedules
    ]
    if len(found) > MOST_PATHS:
        said.append(
            f"The questions name {len(found)} tasks. The paths to the {MOST_PATHS} named "
            f"last are given. For another one, ask the analyst to name it again."
        )
    return "\n\n".join(said)


__all__ = ["HEADING", "driving_path_text", "paths_asked_for", "tasks_named"]
