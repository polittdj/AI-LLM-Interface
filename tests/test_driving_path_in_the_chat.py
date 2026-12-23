"""The driving path to a task the question names, from the file's own dates.

The operator's question of 2026-12-23 was how many tasks on the driving path to
one task are not complete, and the model had been given no path. Every task,
date and name here is made up.
"""

from __future__ import annotations

import pathlib
import zipfile
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.chat.conversation import Attachment, Conversation, Message, Role
from app.documents.driving_text import HEADING, driving_path_text, paths_asked_for, tasks_named
from app.documents.mpp import MppExtractor, ScheduleReader
from app.documents.registry import default_registry
from app.documents.schedule_text import schedule_sections
from app.engine.driving_trace import DrivingPaths
from app.models import CalendarInUse, DaysThatDiffer, Relation, RelationType, Schedule, Task
from app.parsers._predecessor_parser import parse_predecessor_string
from app.routes.chat import SYSTEM_PROMPT
from tests.test_engine_working_hours import OFFICE

FS, SS, FF, SF = RelationType.FS, RelationType.SS, RelationType.FF, RelationType.SF


def _at(day: int, hour: int) -> datetime:
    return datetime(2026, 3, day, hour, tzinfo=UTC)


def _task(uid: int, start: datetime | None, finish: datetime | None, **more: Any) -> Task:
    more.setdefault("name", f"T{uid}")
    more.setdefault("task_id", uid)
    return Task(unique_id=uid, start=start, finish=finish, **more)


def _link(before: int, after: int, kind: RelationType = FS, lag: int = 0) -> Relation:
    return Relation(
        predecessor_unique_id=before, successor_unique_id=after, relation_type=kind, lag_minutes=lag
    )


def _calendar(name: str = "Office", **more: Any) -> CalendarInUse:
    more.setdefault("week", [[], *[OFFICE] * 5, []])
    more.setdefault("is_projects", name == "Office")
    return CalendarInUse(name=name, **more)


def _schedule(tasks: list[Task], links: list[Relation], **more: Any) -> Schedule:
    more.setdefault("calendars_in_use", [_calendar()])
    return Schedule(project_calendar_hours_per_day=8.0, tasks=tasks, relations=links, **more)


def _chain() -> Schedule:
    """1 and 2 drive 4 over a weekend, 3 has a day to spare, 4 drives 5."""
    return _schedule(
        [
            _task(1, _at(2, 8), _at(6, 17), percent_complete=100),
            _task(2, _at(4, 8), _at(6, 17), percent_complete=40),
            _task(3, _at(2, 8), _at(5, 17)),
            _task(4, _at(9, 8), _at(9, 12)),
            _task(5, _at(9, 12), _at(9, 12), is_milestone=True),
            _task(6, _at(9, 13), _at(9, 17)),
        ],
        [_link(1, 4), _link(2, 4), _link(3, 4), _link(4, 5), _link(5, 6)],
    )


# ---------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------


def test_every_link_without_slack_is_followed_and_no_other() -> None:
    trace = DrivingPaths(_chain()).to(5)
    assert trace.tasks == (1, 2, 4, 5)
    assert [x.relation.predecessor_unique_id for x in trace.others] == [3]
    assert trace.others[0].slack_minutes == 480


@pytest.mark.parametrize(
    ("kind", "lag", "start", "finish", "drives"),
    [
        # The predecessor runs from the 2nd at 8 to the 3rd at 17.
        (FS, 0, _at(4, 8), _at(5, 17), True),
        (FS, 480, _at(5, 8), _at(5, 17), True),
        (FS, 480, _at(6, 8), _at(6, 17), False),
        (FS, -480, _at(3, 8), _at(5, 17), True),
        (SS, 0, _at(2, 8), _at(5, 17), True),
        (SS, 240, _at(2, 13), _at(5, 17), True),
        (SS, 0, _at(2, 13), _at(5, 17), False),
        (FF, 0, _at(2, 8), _at(3, 17), True),
        (FF, 0, _at(2, 8), _at(4, 17), False),
        (SF, 960, _at(2, 8), _at(3, 17), True),
        (SF, 0, _at(2, 8), _at(3, 17), False),
    ],
)
def test_each_kind_of_link_and_its_lag(
    kind: RelationType, lag: int, start: datetime, finish: datetime, drives: bool
) -> None:
    schedule = _schedule(
        [_task(1, _at(2, 8), _at(3, 17)), _task(2, start, finish)], [_link(1, 2, kind, lag)]
    )
    assert (1 in DrivingPaths(schedule).to(2).tasks) is drives


def test_a_holiday_between_two_tasks_is_no_slack() -> None:
    holiday = DaysThatDiffer(kind=1, start=date(2026, 3, 4), finish=date(2026, 3, 4), occurrences=1)
    tasks = [_task(1, _at(2, 8), _at(3, 17)), _task(2, _at(5, 8), _at(5, 17))]
    assert DrivingPaths(_schedule(tasks, [_link(1, 2)])).to(2).tasks == (2,)
    closed = _schedule(tasks, [_link(1, 2)], calendars_in_use=[_calendar(exceptions=[holiday])])
    assert DrivingPaths(closed).to(2).tasks == (1, 2)


def test_the_slack_is_what_the_predecessor_can_move_on_its_own_calendar() -> None:
    """A weekend is no slack to who does not work on it, and is to who does."""
    tasks = [_task(1, _at(2, 8), _at(6, 17)), _task(2, _at(9, 8), _at(9, 17))]
    for follows_it, slack in ((1, 960), (2, 0)):
        every_day = _calendar("Every day", week=[OFFICE] * 7, task_unique_ids=[follows_it])
        schedule = _schedule(tasks, [_link(1, 2)], calendars_in_use=[_calendar(), every_day])
        link = DrivingPaths(schedule).measure(schedule.relations[0])
        assert (link.slack_minutes, link.certain) == (slack, True)


def test_an_elapsed_lag_runs_through_the_weekend() -> None:
    """Three elapsed days from Friday at 17:00 end on Monday at 17:00."""
    tasks = [_task(1, _at(2, 8), _at(6, 17)), _task(2, _at(10, 8), _at(10, 17))]
    (elapsed,) = parse_predecessor_string("1FS+3 edays", successor_unique_id=2, id_map={1: 1})
    (working,) = parse_predecessor_string("1FS+3 days", successor_unique_id=2, id_map={1: 1})
    assert (elapsed.lag_is_elapsed, working.lag_is_elapsed) == (True, False)
    assert DrivingPaths(_schedule(tasks, [elapsed])).to(2).tasks == (1, 2)
    late = _schedule([tasks[0], _task(2, _at(11, 8), _at(11, 17))], [elapsed])
    assert DrivingPaths(late).to(2).others[0].slack_minutes == 480


def test_what_cannot_be_measured_is_neither_on_the_path_nor_passed_over() -> None:
    tasks = [_task(1, None, None), _task(2, _at(3, 8), _at(3, 17)), _task(3, _at(4, 8), _at(4, 17))]
    schedule = _schedule(tasks, [_link(1, 3), _link(2, 3)], tasks_with_unread_calendars=[2])
    trace = DrivingPaths(schedule).to(3)
    assert trace.tasks == (3,)
    assert [x.relation.predecessor_unique_id for x in trace.not_measured] == [1, 2]
    said = driving_path_text(schedule, 3, file="f.mpp")
    assert "could not be measured" in said
    assert "UID 1 to UID 3, UID 2 to UID 3" in said


def test_a_gap_over_days_that_are_not_understood_is_said_to_be_unsure() -> None:
    odd = DaysThatDiffer(kind=8, start=date(2026, 3, 4), finish=date(2026, 3, 4), occurrences=1)
    tasks = [_task(1, _at(2, 8), _at(3, 17)), _task(2, _at(5, 8), _at(5, 17))]
    unsure = _schedule(tasks, [_link(1, 2)], calendars_in_use=[_calendar(exceptions=[odd])])
    said = driving_path_text(unsure, 2, file="f.mpp")
    assert "lag runs between two calendars: 1. UID 1 to UID 2" in said
    assert "not certain" not in driving_path_text(_chain(), 5, file="f.mpp")


def test_logic_passes_through_an_inactive_task_and_the_path_says_so() -> None:
    tasks = [
        _task(1, _at(2, 8), _at(3, 17)),
        _task(2, _at(4, 8), _at(4, 17), is_active=False),
        _task(3, _at(4, 8), _at(5, 17)),
    ]
    schedule = _schedule(tasks, [_link(1, 2), _link(2, 3)])
    assert DrivingPaths(schedule).to(3).tasks == (1, 3)
    assert "3 FS through inactive UID 2" in driving_path_text(schedule, 3, file="f.mpp")
    assert "UID 2 is inactive" in driving_path_text(schedule, 2, file="f.mpp")


def test_the_task_asked_about_comes_last_of_those_at_one_instant() -> None:
    tasks = [_task(uid, _at(2, 8), _at(2, 8), is_milestone=True) for uid in (1, 2, 3)]
    assert DrivingPaths(_schedule(tasks, [_link(3, 2), _link(2, 1)])).to(1).tasks == (2, 3, 1)


def test_an_elapsed_lag_through_an_inactive_task_is_not_guessed_at() -> None:
    (elapsed,) = parse_predecessor_string("1FS+3 edays", successor_unique_id=2, id_map={1: 1})
    tasks = [
        _task(1, _at(2, 8), _at(6, 17)),
        _task(2, _at(10, 8), _at(10, 17), is_active=False),
        _task(3, _at(16, 8), _at(16, 17)),
    ]
    trace = DrivingPaths(_schedule(tasks, [elapsed, _link(2, 3)])).to(3)
    assert trace.tasks == (3,)
    assert [x.relation.predecessor_unique_id for x in trace.not_measured] == [1]


def test_a_lag_between_two_calendars_is_unsure_where_they_disagree() -> None:
    """Microsoft does not say on whose calendar a lag runs."""
    every_day = _calendar("Every day", week=[OFFICE] * 7, task_unique_ids=[1])
    before = _task(1, _at(2, 8), _at(6, 17))
    calendars = {"calendars_in_use": [_calendar(), every_day]}
    # Two working days after Friday: Sunday evening, or Tuesday evening.
    lag = [_link(1, 2, FS, 960)]
    odd = _schedule([before, _task(2, _at(11, 8), _at(11, 17))], lag, **calendars)
    link = DrivingPaths(odd).measure(odd.relations[0])
    assert (link.drives, link.certain) == (False, False)
    alike = _schedule([before, _task(2, _at(13, 8), _at(13, 17))], lag, **calendars)
    assert DrivingPaths(alike).measure(alike.relations[0]).certain


@pytest.mark.parametrize(
    ("after", "path"),
    [
        ({"percent_complete": 100}, (2,)),
        ({"percent_complete": 10}, (2,)),
        ({"actual_start": _at(5, 8)}, (2,)),
        ({}, (1, 2)),
    ],
)
def test_work_that_began_too_early_was_not_driven_by_what_it_did_not_wait_for(
    after: dict[str, Any], path: tuple[int, ...]
) -> None:
    schedule = _schedule(
        [_task(1, _at(2, 8), _at(13, 17)), _task(2, _at(5, 8), _at(6, 17), **after)], [_link(1, 2)]
    )
    assert DrivingPaths(schedule).to(2).tasks == path
    said = driving_path_text(schedule, 2, file="f.mpp")
    assert "began or ended before" in said
    assert "NOT CERTAIN" in said


def test_a_loop_of_links_ends() -> None:
    tasks = [_task(1, _at(2, 8), _at(2, 8)), _task(2, _at(2, 8), _at(2, 8))]
    assert DrivingPaths(_schedule(tasks, [_link(1, 2), _link(2, 1)])).to(2).tasks == (1, 2)


# ---------------------------------------------------------------------------
# What the model is given
# ---------------------------------------------------------------------------


def test_the_counts_are_the_tools_and_say_whether_the_task_itself_is_in_them() -> None:
    said = driving_path_text(_chain(), 5, file="made up.mpp")
    assert said.startswith("DRIVING PATH TO UID 5 in made up.mpp (no status date, project ")
    assert "Tasks on the driving path to UID 5, UID 5 itself included: 4." in said
    assert "not 100% complete: 3 (1 started and 2 not started). 100% complete: 1. " in said
    assert "UID 5 itself is not complete and is in these counts" in said
    assert "- On the path and not 100% complete: 3. UID 2, UID 4, UID 5" in said
    assert "1 | T1 | 2026-03-02 08:00 | 2026-03-06 17:00 | 100 | 4 FS" in said
    assert "UID 3" not in said
    assert "The calendars of resources were not read" in said


def _under_a_summary(*links: Relation) -> Schedule:
    return _schedule(
        [
            _task(1, _at(2, 8), _at(3, 17)),
            _task(2, _at(4, 8), _at(6, 17), is_summary=True, outline_level=1),
            _task(3, _at(4, 8), _at(5, 17), outline_level=2),
            _task(4, _at(4, 8), _at(6, 17), outline_level=2),
            _task(41, _at(4, 8), _at(13, 17), outline_level=2, is_active=False, task_id=4),
            _task(42, _at(4, 8), _at(6, 17), outline_level=2, is_summary=True, task_id=4),
            _task(5, _at(9, 8), _at(9, 17), outline_level=1),
        ],
        list(links),
    )


def test_a_summary_task_has_no_path_of_its_own_and_the_tasks_to_ask_for_are_named() -> None:
    said = driving_path_text(_under_a_summary(_link(4, 5)), 2, file="f.mpp")
    assert "UID 2 is a summary task" in said
    assert "finishes last: 1. UID 4" in said
    assert "Tasks on the driving path" not in said


def test_a_link_on_a_summary_over_or_on_the_path_makes_the_counts_uncertain() -> None:
    over = driving_path_text(_under_a_summary(_link(1, 2)), 4, file="f.mpp")
    assert "Links on summary tasks" in over and "UID 1 to UID 2" in over
    on = driving_path_text(_under_a_summary(_link(2, 5)), 5, file="f.mpp")
    assert "Links on summary tasks" in on and "UID 2 to UID 5" in on
    assert "NOT CERTAIN" in over and "NOT CERTAIN" in on
    without = driving_path_text(_under_a_summary(_link(4, 5)), 5, file="f.mpp")
    assert "summary" not in without and "NOT CERTAIN" not in without


def test_a_link_the_reader_left_out_is_said_beside_the_count() -> None:
    schedule = _chain().model_copy(update={"tasks_with_unread_links": [4, 6]})
    said = driving_path_text(schedule, 5, file="f.mpp")
    assert "this tool could not read: 1. UID 4" in said
    assert "NOT CERTAIN" in said


def test_a_number_that_is_no_task_is_said_to_be_none() -> None:
    assert "no task with Unique ID 99" in driving_path_text(_chain(), 99, file="f.mpp")


@pytest.mark.parametrize(
    ("question", "named"),
    [
        ("How many tasks on the driving path that are not 100% complete for the target "
         "Unique ID 42?", (42,)),
        ("UID 42, 43 and 77", (42, 43, 77)),
        ("uids 5 or UID 6", (5, 6)),
        ("UID 42 and UID 43", (42, 43)),
        ("path to UniqueID#42", (42,)),
        ("driving path to UID-42", (42,)),
        ("is unique ID **42** late?", (42,)),
        ("Unique_ID 42", (42,)),
        ("unique identifier (UID) 42, how many incomplete", (42,)),
        ("Unique Task ID 42 status", (42,)),
        ("the Unique ID is 42", (42,)),
        ("UID 42.", (42,)),
        # What stands after it is not another one.
        ("UID 42 and 5 days of slack", (42,)),
        ("UID 42 to 100% complete", (42,)),
        ("UID 42 and 30 day look ahead", (42,)),
        ("UID 42, 2026-10-02", (42,)),
        ("UID 42 and 3 tasks after it", (42,)),
        ("UIDs 10-20", ()),
        # Without the words, only where a path goes to it or something drives it.
        ("What drives task 42 on 10/2/2026 with 30 days?", (42,)),
        ("What is driving 42?", (42,)),
        ("the driving path to 42.", (42,)),
        ("driving path for milestone #42", (42,)),
        ("Is UID 43 on the driving path to 42?", (43, 42)),
        # The row number is another number.
        ("the driving path to task ID 42", ()),
        ("the driving path to row 42", ()),
        ("Of the 76 tasks on the driving path, which finish first?", ()),
        ("Show the top 10 of the path, and which 5 start in 2026", ()),
        ("the path to 100% complete", ()),
        ("Is 42 late?", ()),
        ("What is guide 5?", ()),
    ],
)  # fmt: skip
def test_which_task_a_question_names(question: str, named: tuple[int, ...]) -> None:
    assert tasks_named([question]) == named


@pytest.fixture()
def asked(tmp_path: pathlib.Path) -> Callable[..., str]:
    """The paths sent with the last of these questions, about ``_chain``."""
    scratch = tmp_path / "scratch.mpp"
    scratch.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1"))
    reader = ScheduleReader("made up", lambda _path: _chain())
    document = MppExtractor(reader).extract(scratch).renamed("scratch.mpp", "Real.mpp")

    def _asked(*questions: str) -> str:
        conversation = Conversation(conversation_id="c", session_id="s")
        conversation.attach(Attachment("a", "Real.mpp", "ms-project", 1, "0", document))
        for question in questions:
            conversation.append(Message(role=Role.USER, content=question))
            conversation.append(Message(role=Role.ASSISTANT, content="UID 6 is another."))
        wire = conversation.build_wire_messages()
        return "\n".join(
            m["content"] for m in wire if m["content"].startswith("DRIVING PATH TO UID")
        )

    return _asked


def test_a_question_that_names_a_task_brings_its_path_under_the_files_own_name(
    asked: Callable[..., str],
) -> None:
    assert "DRIVING PATH TO UID 5 in Real.mpp" in asked("What drives UID 5?")
    assert asked("How many tasks are there?") == ""


def test_the_path_stays_for_the_next_question_and_an_answer_brings_none(
    asked: Callable[..., str],
) -> None:
    said = asked("What drives UID 5?", "Which of these start first?")
    assert "PATH TO UID 5" in said
    assert "PATH TO UID 6" not in said


def test_there_is_a_most_and_it_is_said(
    asked: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.documents.driving_text.MOST_PATHS", 2)
    said = asked("UID 1", "UID 2", "UID 3")
    assert "PATH TO UID 1 " not in said
    assert "PATH TO UID 2 " in said and "PATH TO UID 3 " in said
    assert "The questions name 3 tasks" in said


def test_a_number_that_is_no_task_takes_no_place_from_one_that_is(
    asked: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.documents.driving_text.MOST_PATHS", 2)
    said = asked("UID 5", *(f"UID {n}" for n in range(900, 910)))
    assert "PATH TO UID 5 " in said
    assert "no task with Unique ID 909" in said


def test_two_versions_of_one_name_are_told_apart() -> None:
    early = _chain().model_copy(update={"status_date": _at(2, 17)})
    late = _chain().model_copy(update={"status_date": _at(4, 17)})
    said = paths_asked_for([("Plan.mpp", early), ("Plan.mpp", late)], ["UID 5"])
    assert "in Plan.mpp (status date 2026-03-02 17:00)" in said
    assert "in Plan.mpp (status date 2026-03-04 17:00)" in said


def test_a_schedule_in_an_archive_is_kept_as_well(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.parsers.parse_mpp", lambda *_args, **_more: _chain())
    archive = tmp_path / "scratch.zip"
    with zipfile.ZipFile(archive, "w") as made:
        made.writestr("in/One.mpp", bytes.fromhex("D0CF11E0A1B11AE1"))
    document = default_registry().extract(archive, display_name="All.zip")
    assert [(name, len(read.tasks)) for name, read in document.schedules] == [("in/One.mpp", 6)]


def test_the_model_is_told_where_a_path_comes_from_and_not_to_make_one() -> None:
    assert HEADING in SYSTEM_PROMPT
    summary = schedule_sections(_chain(), reader="r")[0].text
    assert f'"{HEADING}"' in summary
    assert "Do not work a path out from the links" in summary
