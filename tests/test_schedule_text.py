"""The bridge from a parsed schedule to text a model reads.

Each test names a way the text could mislead rather than a line it must
contain: a figure with no unit, a row with no header, a count that takes
in work that is not in the plan.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from app.costelements import assess, load_catalog
from app.documents.schedule_text import (
    MAX_BLOCK_CHARS,
    NO_STATUS_DATE,
    NOT_READ,
    schedule_sections,
)
from app.knowledge.corpus import DEFAULT_MAX_CHUNK_CHARS, chunk_plain_text
from app.models import (
    ConstraintType,
    ReadCheck,
    Relation,
    RelationType,
    Resource,
    ResourceAssignment,
    Schedule,
    Task,
)

STATUS = datetime(2026, 3, 31, 17, 0, tzinfo=UTC)


def _task(uid: int, **kwargs: Any) -> Task:
    return Task(**{"unique_id": uid, "task_id": uid, "name": f"Task {uid}", **kwargs})


def _schedule(tasks: list[Task], **kwargs: Any) -> Schedule:
    return Schedule(**{"project_calendar_hours_per_day": 8.0, "tasks": tasks, **kwargs})


def _text(schedule: Schedule) -> str:
    """What a workspace stores: section text, no labels, no warnings."""
    return "\n\n".join(s.text for s in schedule_sections(schedule, reader="A Reader"))


def _rows(schedule: Schedule) -> dict[str, dict[str, str]]:
    """The task table read back by its own headers, keyed by UID."""
    section = next(
        s for s in schedule_sections(schedule, reader="r") if s.label == "Tasks"
    )
    rows: dict[str, dict[str, str]] = {}
    header: list[str] = []
    for line in section.text.splitlines():
        if line.startswith("Columns: "):
            header = line.removeprefix("Columns: ").split(" | ")
        elif " | " in line:
            row = dict(zip(header, line.split(" | "), strict=True))
            rows[row["UID"]] = row
    return rows


def _check(schedule: Schedule, label: str) -> str:
    text = next(
        s.text for s in schedule_sections(schedule, reader="r") if s.label == "Points to check"
    )
    return next(line for line in text.splitlines() if line.startswith(f"- {label}"))


# ---------------------------------------------------------------------------
# What must be in the text because labels and warnings do not travel
# ---------------------------------------------------------------------------


def test_reader_units_and_missing_status_date_are_in_the_text_itself() -> None:
    text = _text(_schedule([_task(1)], project_calendar_hours_per_day=10.0))
    assert "Read by: A Reader" in text
    assert "working days of 10 hours" in text
    assert "one elapsed day reads as 2.4 days" in text
    assert NO_STATUS_DATE in text


def test_what_was_never_asked_for_is_declared() -> None:
    """Asked about notes, a model should say "not read", not "none"."""
    text = _text(_schedule([_task(1)]))
    assert NOT_READ in text
    for left_out in (
        "notes",
        "units of resource assignments",
        "custom fields",
        "early and late dates",
        "Level-of-effort",
    ):
        assert left_out in NOT_READ


def test_stop_and_resume_are_shown_and_not_taken_for_the_parts_of_a_split() -> None:
    """A split inside the finished part leaves both dates looking ordinary.

    The operator's file has such a task. "Resume follows Stop" would then be
    read as "this task is not split".
    """
    started = _task(
        1,
        percent_complete=40.0,
        stop=datetime(2026, 3, 31, 17, 0, tzinfo=UTC),
        resume=datetime(2026, 4, 1, 8, 0, tzinfo=UTC),
    )
    rows = _rows(_schedule([started, _task(2)]))
    # The meaning is in the heading: a workspace hands out table passages
    # without the summary.
    stop = "Stop (end of the completed part; not so on a summary row)"
    resume = "Resume (start of the rest; not so on a summary row)"
    assert (rows["1"][stop], rows["1"][resume]) == ("2026-03-31 17:00", "2026-04-01 08:00")
    assert (rows["2"][stop], rows["2"][resume]) == ("", "")

    text = _text(_schedule([started, _task(2)]))
    for said in (
        "Stop is where the completed part of a task ends",
        "Resume is where the rest is scheduled to begin",
        "both are blank until progress is entered",
        "a night or a weekend between them is not a split",
        "On a completed task both show its finish",
        "On a summary row neither says how far it has got",
        "A split inside the completed part, or inside the rest, does not show",
    ):
        assert said in text
    assert "the parts of a split task" in NOT_READ

    # Nothing in progress: the two columns go, and the text says so.
    untouched = _text(_schedule([_task(1), _task(2)]))
    dropped = next(line for line in untouched.splitlines() if "empty for every row" in line)
    assert stop in dropped and resume in dropped


def test_start_and_finish_are_the_right_way_round_and_identify_the_file() -> None:
    schedule = _schedule(
        [_task(1)],
        project_start=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
        project_finish=datetime(2027, 2, 6, 17, 0, tzinfo=UTC),
    )
    text = _text(schedule)
    assert "Project start: 2026-01-05 08:00" in text
    assert "Project finish: 2027-02-06 17:00" in text
    assert "TASKS (no status date, project finish 2027-02-06 17:00)" in text


def test_a_status_date_is_stated_and_the_missing_notice_is_not() -> None:
    text = _text(_schedule([_task(1)], status_date=STATUS))
    assert "Status date: 2026-03-31 17:00" in text
    assert "NOT SET" not in text


def test_what_the_reader_could_not_read_is_in_the_text() -> None:
    text = _text(_schedule([_task(1)], reader_notes=["UID 1: a link\n\nwas not read"]))
    assert "THE READER COULD NOT READ EVERYTHING" in text
    assert "- Not read: UID 1: a link was not read." in text
    assert "COULD NOT READ EVERYTHING" not in _text(_schedule([_task(1)]))


def test_the_schedules_own_name_is_never_printed() -> None:
    """Microsoft Project reports the scratch file's name there."""
    assert "8588d2bc" not in _text(_schedule([_task(1)], name="8588d2bc.mpp"))


def test_an_empty_schedule_says_so_instead_of_extracting_nothing() -> None:
    sections = schedule_sections(_schedule([]), reader="r")
    assert [s.label for s in sections] == ["Schedule summary"]
    assert "Rows: 0" in sections[0].text


def test_the_summary_comes_before_the_task_list() -> None:
    """A capped prompt cuts from the end."""
    labels = [s.label for s in schedule_sections(_schedule([_task(1)]), reader="r")]
    assert labels[0] == "Schedule summary"
    assert labels[-1] == "Tasks"


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


def test_minutes_become_the_projects_own_days_with_signs_kept() -> None:
    row = _rows(
        _schedule(
            [
                _task(
                    1,
                    duration_minutes=2400,
                    remaining_duration_minutes=1500,
                    total_slack_minutes=-900,
                )
            ],
            project_calendar_hours_per_day=10.0,
        )
    )["1"]
    assert row["Duration (days)"] == "4"
    assert row["Remaining (days)"] == "2.5"
    assert row["Total slack (days)"] == "-1.5"


@pytest.mark.parametrize(
    ("kind", "lag", "expected"),
    [
        (RelationType.FS, 0, "5FS"),
        (RelationType.SS, 960, "5SS+2d"),
        (RelationType.FF, -480, "5FF-1d"),
        (RelationType.SF, 240, "5SF+0.5d"),
    ],
)
def test_links_name_the_uid_the_type_and_the_lag(
    kind: RelationType, lag: int, expected: str
) -> None:
    """By UID, not by row number: task 5 sits on row 1 here."""
    schedule = _schedule(
        [_task(5, task_id=1), _task(9, task_id=2)],
        relations=[
            Relation(
                predecessor_unique_id=5,
                successor_unique_id=9,
                relation_type=kind,
                lag_minutes=lag,
            )
        ],
    )
    assert _rows(schedule)["9"]["Predecessors (UID, link type, lag)"] == expected


def test_no_baseline_is_blank_and_not_a_zero_length_baseline() -> None:
    rows = _rows(
        _schedule(
            [
                _task(1),
                _task(2, baseline_start=STATUS, baseline_finish=STATUS),
            ]
        )
    )
    assert rows["1"]["Baseline duration (days)"] == ""
    assert rows["2"]["Baseline duration (days)"] == "0"


def test_a_name_cannot_forge_a_column_or_a_row() -> None:
    schedule = _schedule([_task(1, name="Pour | slab\n99 | 99 | fake"), _task(2)])
    rows = _rows(schedule)
    assert set(rows) == {"1", "2"}
    assert rows["1"]["Name"] == "Pour / slab 99 / 99 / fake"


def test_a_column_nobody_filled_is_named_rather_than_vanishing() -> None:
    text = _text(_schedule([_task(1)]))
    assert "empty for every row, so not shown" in text
    dropped = next(x for x in text.splitlines() if x.startswith("TASKS") and "empty" in x)
    assert "Deadline" in dropped


def test_every_column_that_can_be_filled_is_shown() -> None:
    row = _rows(
        _schedule(
            [
                _task(
                    1,
                    wbs="1.2",
                    start=STATUS,
                    finish=STATUS,
                    baseline_start=STATUS,
                    baseline_finish=STATUS,
                    actual_start=STATUS,
                    actual_finish=STATUS,
                    deadline=STATUS,
                    percent_complete=100,
                    is_critical_from_msp=True,
                    is_active=False,
                    constraint_type=ConstraintType.MUST_START_ON,
                    constraint_date=STATUS,
                )
            ],
            resources=[Resource(unique_id=3, resource_id=1, name="Crane")],
            assignments=[
                ResourceAssignment(resource_unique_id=3, task_unique_id=1, work_minutes=90)
            ],
        )
    )["1"]
    assert row["WBS"] == "1.2"
    assert row["Flags"] == "INACTIVE"
    assert row["Critical"] == "yes"
    assert row["Constraint (blank = As Soon As Possible)"] == "Must Start On 2026-03-31 17:00"
    assert row["Resources"] == "Crane"
    for column in ("Start", "Finish", "Baseline start", "Actual finish", "Deadline"):
        assert row[column] == "2026-03-31 17:00"


# ---------------------------------------------------------------------------
# Counts
# ---------------------------------------------------------------------------


def test_summary_and_inactive_rows_are_left_out_of_every_count() -> None:
    schedule = _schedule(
        [
            _task(1, is_summary=True, total_slack_minutes=-480, is_critical_from_msp=True),
            _task(2, is_active=False, total_slack_minutes=-480, is_critical_from_msp=True),
            _task(3, total_slack_minutes=-480, is_critical_from_msp=True),
            _task(4),
        ]
    )
    text = _text(schedule)
    assert "Rows: 4, of which 1 are summary tasks and 1 are inactive" in text
    assert "Tasks: 2, of which 0 are milestones." in text
    assert _check(schedule, "Incomplete tasks with negative total slack").endswith(": 1. UID 3")
    assert _check(schedule, "Incomplete tasks Microsoft Project flags").endswith(": 1. UID 3")


def test_progress_counts_add_up() -> None:
    schedule = _schedule(
        [
            _task(1, percent_complete=100, actual_start=STATUS, actual_finish=STATUS),
            _task(2, percent_complete=40),
            _task(3, actual_start=STATUS),
            _task(4),
        ]
    )
    assert "Complete: 1. Started and not complete: 2. Not started: 1." in _text(schedule)


def test_open_ends_and_leads_are_listed_by_uid() -> None:
    schedule = _schedule(
        [_task(1), _task(2), _task(3)],
        relations=[
            Relation(predecessor_unique_id=1, successor_unique_id=2, lag_minutes=-480)
        ],
    )
    assert _check(schedule, "Tasks with no predecessor").endswith("2. UID 1, UID 3")
    assert _check(schedule, "Tasks with no successor").endswith("2. UID 2, UID 3")
    assert _check(schedule, "Links with a lead").endswith("1. 1FS-1d into UID 2")
    assert _check(schedule, "Links with a lag").endswith("none.")


def test_dates_are_compared_with_the_status_date_by_day() -> None:
    """Work done on the status date is not in the future."""
    same_day = datetime(2026, 3, 31, 18, 0, tzinfo=UTC)
    next_day = datetime(2026, 4, 1, 8, 0, tzinfo=UTC)
    day_before = datetime(2026, 3, 30, 17, 0, tzinfo=UTC)
    schedule = _schedule(
        [
            _task(1, actual_start=same_day, finish=next_day),
            _task(2, actual_start=next_day, finish=next_day),
            _task(3, finish=day_before),
            _task(4, finish=same_day.replace(hour=1)),
        ],
        status_date=STATUS,
    )
    assert _check(schedule, "Tasks with an actual date after").endswith("1. UID 2")
    assert _check(schedule, "Incomplete tasks whose finish is before").endswith("1. UID 3")


def test_without_a_status_date_nothing_is_compared_with_one() -> None:
    text = _text(_schedule([_task(1, actual_start=STATUS, finish=STATUS)]))
    assert "after the status date" not in text
    assert "before the status date" not in text


def test_links_and_assignments_of_inactive_work_are_not_counted() -> None:
    schedule = _schedule(
        [_task(2), _task(3, is_active=False), _task(4)],
        relations=[
            Relation(predecessor_unique_id=2, successor_unique_id=3, lag_minutes=-960),
            Relation(predecessor_unique_id=2, successor_unique_id=4),
        ],
        resources=[Resource(unique_id=1, resource_id=1, name="Crew")],
        assignments=[
            ResourceAssignment(resource_unique_id=1, task_unique_id=2, work_minutes=480),
            ResourceAssignment(resource_unique_id=1, task_unique_id=3, work_minutes=4800),
        ],
    )
    text = _text(schedule)
    assert "Links: 1 (FS 1)." in text
    assert "Assignments: 1." in text
    assert _check(schedule, "Links with a lead").endswith("none.")
    assert "1 | Crew | work | 1 | 8" in text


def test_a_task_whose_link_was_not_read_is_not_called_an_open_end() -> None:
    schedule = _schedule([_task(1), _task(2)], tasks_with_unread_links=[2])
    assert _check(schedule, "Tasks with no predecessor").endswith(": 1. UID 1")
    assert _check(schedule, "Tasks with a predecessor link this tool").endswith(": 1. UID 2")
    assert "may include tasks whose successor link" in _check(schedule, "Tasks with no successor")


def test_a_small_slack_is_not_printed_as_none() -> None:
    schedule = _schedule(
        [_task(1, total_slack_minutes=-2, free_slack_minutes=0), _task(2)],
        relations=[Relation(predecessor_unique_id=1, successor_unique_id=2, lag_minutes=1)],
    )
    rows = _rows(schedule)
    assert rows["1"]["Total slack (days)"] == "-0.0042"
    assert rows["1"]["Free slack (days)"] == "0"
    assert rows["2"]["Predecessors (UID, link type, lag)"] == "1FS+0.0021d"


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------


def test_no_passage_of_a_large_schedule_is_a_row_without_its_header() -> None:
    """A workspace hands the model six passages, not the document."""
    assert MAX_BLOCK_CHARS < DEFAULT_MAX_CHUNK_CHARS
    schedule = _schedule(
        [
            _task(
                uid,
                name=f"Install and test unit number {uid}",
                wbs=f"1.{uid}",
                start=STATUS,
                finish=STATUS,
                total_slack_minutes=-480,
                duration_minutes=480,
            )
            for uid in range(1, 3001)
        ],
        status_date=STATUS,
    )
    chunks = chunk_plain_text(_text(schedule), source_id="s.mpp")
    assert len(chunks) > 50
    for chunk in chunks:
        first = chunk.text.splitlines()[0]
        assert first.startswith(("SCHEDULE SUMMARY", "POINTS", "TASKS", "- ")), first
        rows = [x for x in chunk.text.splitlines() if x.split(" | ")[0].isdigit()]
        assert not rows or "Columns: UID | " in chunk.text
        assert not rows or "status date 2026-03-31" in chunk.text
    seen = [
        x.split(" | ")[0]
        for c in chunks
        for x in c.text.splitlines()
        if x.split(" | ")[0].isdigit()
    ]
    assert seen == [str(uid) for uid in range(1, 3001)]


def test_a_milestone_with_hundreds_of_predecessors_is_not_cut_mid_number() -> None:
    uids = range(10_001, 10_901)
    schedule = _schedule(
        [_task(uid) for uid in uids] + [_task(1, task_id=99_999)],
        relations=[
            Relation(predecessor_unique_id=uid, successor_unique_id=1, lag_minutes=2400)
            for uid in uids
        ],
    )
    chunks = chunk_plain_text(_text(schedule), source_id="s.mpp")
    pieces = [x for c in chunks for x in c.text.splitlines() if x.startswith("1 | ")]
    # Four thousand characters a row, less the marker in each other cell.
    assert 1 < len(pieces) <= 4
    cells = [cell for x in pieces for cell in x.split(" | ") if "FS+" in cell]
    listed = [item for cell in cells for item in cell.rstrip(",").split(", ")]
    assert listed == [f"{uid}FS+5d" for uid in uids]


@pytest.mark.parametrize(
    ("resources", "links", "name"),
    [
        (400, 0, "Pour"),
        # Two long cells in one row.
        (400, 900, "Pour"),
        # Every cell under a block, and the row over it.
        (100, 250, "Pour " * 200),
        # A long cell with nowhere to cut.
        (0, 0, "N" * 9_000),
    ],
)
def test_no_long_row_leaves_a_passage_without_its_uid_and_header(
    resources: int, links: int, name: str
) -> None:
    before = range(10_001, 10_001 + links)
    schedule = _schedule(
        [_task(uid) for uid in before] + [_task(77, task_id=99_999, name=name)],
        relations=[Relation(predecessor_unique_id=u, successor_unique_id=77) for u in before],
        resources=[
            Resource(unique_id=i, resource_id=i, name=f"Crew number {i}, night shift")
            for i in range(1, resources + 1)
        ],
        assignments=[
            ResourceAssignment(resource_unique_id=i, task_unique_id=77)
            for i in range(1, resources + 1)
        ],
    )
    section = next(s for s in schedule_sections(schedule, reader="r") if s.label == "Tasks")
    passages = chunk_plain_text(section.text, source_id="s.mpp")
    lines = [line for p in passages for line in p.text.splitlines()]
    for passage in passages:
        assert passage.text.startswith("TASKS (")
        assert "Columns: UID | " in passage.text or "so not shown" in passage.text
    header = next(x for x in lines if x.startswith("Columns: "))
    columns = header.removeprefix("Columns: ").split(" | ")
    rows = [line.split(" | ") for line in lines if line.startswith("77 | ")]
    assert len(rows) > 1
    assert all(len(row) == len(columns) for row in rows)
    assert all(
        line.startswith(("TASKS (", "Columns: ", "77 | ", "10")) for line in lines if line
    ), "a line lost its UID"

    def whole(column: str) -> str:
        index = columns.index(column)
        cells = [row[index] for row in rows if row[index] != "(row continued)"]
        return "".join("".join(cells).split())

    assert whole("Name") == "".join(name.split())
    if resources:
        wanted = "; ".join(f"Crew number {i}, night shift" for i in range(1, resources + 1))
        assert whole("Resources") == "".join(wanted.split())
        cells = [row[columns.index("Resources")] for row in rows]
        names = [n for cell in cells for n in cell.rstrip(";").split("; ")]
        assert set(names) - {"(row continued)"} == set(wanted.split("; ")), "a name was cut"
    if links:
        wanted = ", ".join(f"{u}FS" for u in before)
        assert whole("Predecessors (UID, link type, lag)") == "".join(wanted.split())


def test_a_long_uid_list_repeats_its_label_in_every_part() -> None:
    schedule = _schedule(
        [_task(uid, total_slack_minutes=-480) for uid in range(1, 2001)] + [_task(2001)]
    )
    text = next(
        s.text for s in schedule_sections(schedule, reader="r") if s.label == "Points to check"
    )
    parts = [x for x in text.splitlines() if x.startswith("- Incomplete tasks with negative")]
    assert len(parts) > 1
    assert all(f"2000, part {n} of {len(parts)}" in x for n, x in enumerate(parts, 1))
    listed = [u for x in parts for u in x.split(". ", 1)[1].split(", ")]
    assert listed == [f"UID {uid}" for uid in range(1, 2001)]


def test_the_renderers_own_words_are_not_cost_elements() -> None:
    """Coverage searches this text for terms such as travel and materials.

    A schedule that says nothing about cost must not mark an element as
    found because of a column heading.
    """
    schedule = _schedule(
        [_task(1, name="x", is_active=False, constraint_type=ConstraintType.AS_LATE_AS_POSSIBLE)],
        reader_notes=["y"],
        resources=[Resource(unique_id=1, resource_id=1, name="z")],
    )
    coverage = assess(load_catalog(), {"s.mpp": _text(schedule)})
    assert coverage.mentions == ()


# ---------------------------------------------------------------------------
# What the reader was held to
# ---------------------------------------------------------------------------


def _held(**figures: int) -> ReadCheck:
    whole = {
        "rows_before": 4, "rows_after": 4, "tasks": 3, "rows_blank": 1, "tasks_counted": 3,
        "resource_rows_before": 2, "resource_rows_after": 2, "resources": 2,
        "resources_counted": 2, "assignments_listed": 5, "assignments_read": 5,
        "assignments_on_resources": 5, "predecessor_lists": 3, "links_followed": 2,
        "links_not_followed": 0,
    }
    return ReadCheck(**{**whole, **figures})


def test_the_model_is_told_what_the_read_was_held_to() -> None:
    schedule = _schedule([_task(1)], read_check=_held())
    summary = schedule_sections(schedule, reader="A Reader")[0].text
    (line,) = [line for line in summary.splitlines() if line.startswith("Read check: ")]
    assert line == (
        "Read check: the task table has 4 rows; 3 are tasks and 1 are blank. Microsoft "
        "Project counts 3 tasks and 2 resources, and this reader read 3 and 2. The tasks "
        "list 5 resource assignments and all 5 were read. Every value this tool asks "
        "Microsoft Project for was given. This check does not cover links, nor what this "
        "tool does not ask for, which is listed above."
    )
    # A reader with no counts to be held to must not seem to have passed.
    assert "Read check" not in _text(_schedule([_task(1)]))


@pytest.mark.parametrize(
    ("figures", "said"),
    [
        ({"rows_unanswered": 2, "rows_before": 6}, "1 are blank, and 2 more would not answer "
         "and are blank by Microsoft Project's own count."),
        ({"external_tasks": 1, "tasks_counted": 2}, "read 3 and 2. Its count of tasks leaves "
         "out the 1 row(s) that stand for tasks in other projects."),
        ({"tasks_counted": 4, "rows_blank": 0}, "read 3 and 2. Every row of both tables was "
         "read, so nothing in them is missing here;"),
        ({"assignments_without_resource": 2}, "all 5 were read; 2 of them name no resource."),
        ({"values_shown_another_way": 7}, "was given; 7 of the answers could not be shown as "
         "given, and the notes below say which."),
        ({"links_not_followed": 3}, "This check does not cover links, 3 of which are not "
         "followed and are quoted below,"),
    ],
)
def test_what_is_out_of_the_ordinary_in_a_read_is_in_the_sentence(
    figures: dict[str, int], said: str
) -> None:
    assert said not in _text(_schedule([_task(1)], read_check=_held()))
    assert said in _text(_schedule([_task(1)], read_check=_held(**figures)))
