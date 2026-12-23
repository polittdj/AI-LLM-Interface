"""The calendars that tasks follow, read from Project and put into words.

What the doubles answer is what Microsoft Project answered on the
workstation on 2026-12-23. Every name, date and hour here is made up.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.documents.mpp import MppExtractor, ScheduleReader
from app.documents.schedule_text import MAX_BLOCK_CHARS, schedule_sections
from app.engine import compute_cpm
from app.models import CalendarInUse, Schedule, WorkingTime
from app.parsers.com_parser import MPProjectParser
from tests.fixtures import (
    OFFICE_HOURS,
    FakeCalendar,
    FakeException,
    FakeMSProjectApp,
    FakeProject,
    FakeTask,
    FakeWorkWeek,
    fake_week,
)
from tests.test_parsers_read_check import _no_waiting, _read, _refusal, _without  # noqa: F401

ALL_DAY = (("12:00 AM", "12:00 AM"),)
OFFICE = [WorkingTime(from_minute=480, to_minute=720), WorkingTime(from_minute=780, to_minute=1020)]


def _day(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=UTC)


def _project(*calendars: FakeCalendar, tasks: str = "") -> FakeProject:
    """One task for each name in ``tasks``; the first calendar is the project's."""
    return FakeProject(
        tasks=[
            FakeTask(unique_id=100 + i, task_id=i, calendar=name)
            for i, name in enumerate(tasks.split(), start=1)
        ],
        calendars=list(calendars),
        default_calendar_name=calendars[0].Name,
    )


def _calendar(schedule: Schedule, name: str) -> CalendarInUse:
    return next(each for each in schedule.calendars_in_use if each.name == name)


def _words(schedule: Schedule) -> str:
    return next(
        s.text for s in schedule_sections(schedule, reader="r") if s.label == "Calendars"
    )


# ---------------------------------------------------------------------------
# Which calendars, and who follows them
# ---------------------------------------------------------------------------


def test_the_projects_calendar_and_each_one_a_task_names_are_read_and_no_other() -> None:
    unused = _without(FakeCalendar(name="Unused"), "WeekDays")  # would refuse the file
    schedule = _read(
        _project(FakeCalendar(), unused, FakeCalendar(name="Nights"), tasks="None Nights Standard")
    )
    assert [(c.name, c.is_projects, c.task_unique_ids) for c in schedule.calendars_in_use] == [
        ("Standard", True, [103]),
        ("Nights", False, [102]),
    ]
    assert schedule.reader_notes == schedule.reader_summary == []
    check = schedule.read_check
    assert (check.calendars, check.calendar_exceptions, check.work_weeks) == (2, 0, 0)
    words = _words(schedule)
    assert 'Calendar "Standard", the project\'s own' in words
    assert "1 row(s) of the task list name it and 1 name no calendar" in words
    assert '- Calendar "Nights", tasks that follow it: 1. UID 102' in words


def test_a_project_calendar_missing_from_the_list_is_read_all_the_same() -> None:
    project = _project(FakeCalendar(name="Own"), tasks="None")
    project.BaseCalendars = [FakeCalendar(name="Other")]
    assert [c.name for c in _read(project).calendars_in_use] == ["Own"]


def test_a_task_calendar_that_is_nowhere_is_still_said_not_to_be_read() -> None:
    schedule = _read(_project(FakeCalendar(), tasks="Gone Gone"))
    assert [c.name for c in schedule.calendars_in_use] == ["Standard"]
    (said,) = schedule.reader_summary
    assert said.startswith("Task calendar 'Gone' was not read")
    assert said.endswith("for 2 task(s)")
    # Or the two rows would be counted as following the project's.
    words = _words(schedule)
    assert "0 row(s) of the task list name it and 0 name no calendar" in words
    assert (
        "- Tasks whose own calendar was not read, so their hours and holidays are not known "
        "and they do not follow the project's: 2. UID 101, UID 102"
    ) in words


def test_another_calendar_does_not_stand_in_for_the_projects_when_that_was_not_read() -> None:
    broken = FakeCalendar(week=fake_week(monday=(("noon", "5:00 PM"),)))
    schedule = _read(_project(broken, FakeCalendar(name="Nights"), tasks="Nights None None"))
    assert [c.name for c in schedule.calendars_in_use] == ["Nights"]
    assert (
        "The project's own calendar was not read, so its hours and holidays are not known. "
        "Do not assume them, and do not take another calendar's for them. 2 row(s) of the task "
        "list name no calendar"
    ) in _words(schedule)


def test_a_row_for_another_projects_task_is_not_said_to_follow_this_calendar() -> None:
    project = _project(FakeCalendar(), tasks="None None")
    project.Tasks.Item(2).ExternalTask = True
    said = next(p for p in _words(_read(project)).split("\n\n") if "Usual week" in p)
    assert "2 name no calendar" in said
    assert "Rows for tasks of other projects are counted here too" in said
    assert "a resource's calendar, which was not read, can apply as well" in said
    without = _words(_read(_project(FakeCalendar(), tasks="None")))
    assert "Rows for tasks of other projects" not in without


def test_the_next_file_does_not_inherit_the_calendars_of_the_last() -> None:
    first = _project(FakeCalendar(), FakeCalendar(name="Nights"), tasks="Nights Gone")
    second = _project(FakeCalendar(), FakeCalendar(name="Nights"), tasks="None")
    app = FakeMSProjectApp(first)
    with MPProjectParser(
        dispatch=lambda _prog_id: app, co_initialize=lambda: None, co_uninitialize=lambda: None
    ) as parser:
        schedule = parser.parse("x.mpp")
        assert len(schedule.calendars_in_use) == 2
        assert schedule.tasks_with_unread_calendars == [102]
        schedule = parser._extract_schedule(second)
    assert [c.name for c in schedule.calendars_in_use] == ["Standard"]
    assert schedule.tasks_with_unread_calendars == schedule.reader_notes == []


# ---------------------------------------------------------------------------
# Hours
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "minutes"),
    [
        (("8:00 AM", "12:00 PM"), (480, 720)),
        (("12:00 AM", "3:00 AM"), (0, 180)),
        (("11:00 PM", "12:00 AM"), (1380, 1440)),
        (("12:00 AM", "12:00 AM"), (0, 1440)),
        (("08:00", "16:30"), (480, 990)),
        (("7:15:00 a.m.", "12:45 p. m."), (435, 765)),
        ((datetime(1899, 12, 30, 8, 0), datetime(1899, 12, 30, 0, 0)), (480, 1440)),
    ],
)
def test_a_time_is_read_as_project_writes_it(given: Any, minutes: tuple[int, int]) -> None:
    schedule = _read(_project(FakeCalendar(week=fake_week(monday=(given,))), tasks="None"))
    (hours,) = schedule.calendars_in_use[0].week[1]
    assert (hours.from_minute, hours.to_minute) == minutes


def test_the_week_starts_on_sunday_and_every_shift_is_read() -> None:
    five = tuple((f"{h}:00 AM", f"{h}:30 AM") for h in range(1, 6))
    week = _read(_project(FakeCalendar(week=fake_week(saturday=five)), tasks="None"))
    days = week.calendars_in_use[0].week
    assert [len(day) for day in days] == [0, 2, 2, 2, 2, 2, 5]
    assert days[1] == OFFICE
    assert (
        "Usual week: Monday to Friday 08:00-12:00 and 13:00-17:00; Saturday 01:00-01:30, "
        "02:00-02:30, 03:00-03:30, 04:00-04:30 and 05:00-05:30; Sunday not worked."
    ) in _words(week)


def test_round_the_clock_reads_as_every_day() -> None:
    names = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
    always = FakeCalendar(week=fake_week(**dict.fromkeys(names, ALL_DAY)))
    assert "Usual week: every day 00:00-24:00." in _words(_read(_project(always, tasks="None")))


def _contradicts(calendar: FakeCalendar, *, working: bool) -> FakeCalendar:
    calendar.WeekDays.Item(1 if working else 2).Working = working
    return calendar


@pytest.mark.parametrize(
    "broken",
    [
        FakeCalendar(name="Nights", week=fake_week(monday=(("noon", "5:00 PM"),))),
        FakeCalendar(name="Nights", week=fake_week(monday=(("25:00", "26:00"),))),
        FakeCalendar(name="Nights", week=fake_week(monday=(("13:00 PM", "2:00 PM"),))),
        FakeCalendar(name="Nights", week=fake_week(monday=((0, "5:00 PM"),))),
        FakeCalendar(name="Nights", week=fake_week(monday=(("5:00 PM", "8:00 AM"),))),
        # A 12-hour clock without its AM and PM, and the same hours twice.
        FakeCalendar(name="Nights", week=fake_week(monday=(("8:00", "12:00"), ("1:00", "5:00")))),
        FakeCalendar(name="Nights", week=fake_week(monday=(("8:00 AM", "5:00 PM"),) * 2)),
        FakeCalendar(
            name="Nights", week=fake_week(monday=(("8:00 AM", "1:00 PM"), ("12:00 PM", "5:00 PM")))
        ),
        FakeCalendar(name="Nights", exceptions=[FakeException("x", "someday")]),  # type: ignore[arg-type]
        FakeCalendar(name="Nights", exceptions=[FakeException("x", _day(2030, 1, 2), Type="?")]),  # type: ignore[arg-type]
        FakeCalendar(name="Nights", exceptions=[FakeException("x", _day(2030, 1, 2), Type=None)]),  # type: ignore[arg-type]
        # No Working to contradict it: it would have read as a day off.
        FakeCalendar(
            name="Nights",
            exceptions=[FakeException("x", _day(2030, 1, 2), hours=((0, "5:00 PM"),))],
        ),
        _contradicts(FakeCalendar(name="Nights"), working=True),
        _contradicts(FakeCalendar(name="Nights"), working=False),
    ],
)
def test_hours_that_cannot_be_read_are_never_shown_as_a_day_off(broken: FakeCalendar) -> None:
    """All of that calendar is then "not read", and nothing else suffers."""
    schedule = _read(_project(FakeCalendar(), broken, tasks="Nights None"))
    assert [c.name for c in schedule.calendars_in_use] == ["Standard"]
    (said,) = schedule.reader_summary
    assert said.startswith("Task calendar 'Nights' was not read")
    assert schedule.read_check.calendars == 1
    assert schedule.read_check.calendar_exceptions == 0

    broken.Name = "Standard"
    schedule = _read(_project(broken, tasks="None"))
    assert schedule.calendars_in_use == []
    assert schedule.reader_summary == [
        "Its working hours and holidays were not read, for the project's calendar"
    ]
    text = "\n".join(s.text for s in schedule_sections(schedule, reader="r"))
    assert "CALENDARS" not in text
    assert "No calendar was read" in text


@pytest.mark.parametrize(
    ("which", "prop", "said"),
    [
        ("calendar", "WeekDays", "WeekDays for 1 calendar(s) that tasks follow"),
        ("day", "Working", "Working for 1 calendar day(s)"),
        ("day", "Shift5", "Shift5 for 1 calendar day(s)"),
        ("exception", "Shift5", "Shift5 for 1 calendar exception(s)"),
        ("exception", "Name", "Name for 1 calendar exception(s)"),
        ("shift", "Finish", "Finish for 1 work shift(s)"),
        ("week", "Start", "Start for 1 special work week(s)"),
    ],
)
def test_a_calendar_value_project_will_not_give_refuses_the_file(
    which: str, prop: str, said: str
) -> None:
    calendar = FakeCalendar(
        exceptions=[FakeException("Holiday", _day(2030, 1, 2))],
        work_weeks=[FakeWorkWeek("w", _day(2030, 2, 3), _day(2030, 2, 9), fake_week())],
    )
    project = _project(calendar, tasks="None")
    assert _read(project).reader_notes == []
    day = calendar.WeekDays.Item(2)
    _without(
        {
            "calendar": calendar,
            "day": day,
            "shift": day.Shift5,
            "exception": calendar.Exceptions.Item(1),
            "week": calendar.WorkWeeks.Item(1),
        }[which],
        prop,
    )
    assert _refusal(project).reason == (
        f"Microsoft Project would not give 1 kind(s) of value: {said} (FakeComError 0x80020009)"
    )


def test_an_exception_that_gives_nothing_refuses_the_file() -> None:
    project = _project(FakeCalendar(), tasks="None")
    project.Calendar.Exceptions = [FakeException("a", _day(2030, 1, 2)), None]
    assert _refusal(project).reason == "calendar exception 2 of 2 gave nothing"


# ---------------------------------------------------------------------------
# Holidays, and other days that differ
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("exception", "said"),
    [
        (FakeException("Founders", _day(2030, 3, 4)), "2030-03-04 (Founders)"),
        (FakeException("", _day(2030, 3, 4)), "2030-03-04"),
        (
            FakeException("Shutdown", _day(2030, 12, 24), _day(2030, 12, 31), Occurrences=8),
            "2030-12-24 to 2030-12-31 (Shutdown)",
        ),
        (
            FakeException("x", _day(2030, 1, 1), _day(2030, 1, 9), Occurrences=3, Period=4),
            "every 4 days, 3 times from 2030-01-01 to 2030-01-09 (x)",
        ),
        (
            FakeException(
                "x", _day(2030, 1, 1), _day(2030, 1, 9), Type=7, Occurrences=3, Period=4
            ),
            "every 4 days, 3 times from 2030-01-01 to 2030-01-09 (x)",
        ),
        (
            FakeException(
                "x", _day(2030, 1, 1), _day(2039, 1, 1), Type=2, Occurrences=9, Month=7, MonthDay=9
            ),
            "every year on 9 July, 9 times from 2030-01-01 to 2039-01-01 (x)",
        ),
        (
            FakeException(
                "x", _day(2030, 1, 1), _day(2039, 1, 1),
                Type=3, Occurrences=9, Month=5, MonthPosition=4, MonthItem=4,
            ),
            "every year on the last Monday of May, 9 times from 2030-01-01 to 2039-01-01 (x)",
        ),
        (
            FakeException(
                "x", _day(2030, 1, 1), _day(2030, 6, 30),
                Type=4, Occurrences=3, Period=2, MonthDay=15,
            ),
            "every 2 months on day 15, 3 times from 2030-01-01 to 2030-06-30 (x)",
        ),
        (
            FakeException(
                "x", _day(2030, 1, 1), _day(2030, 6, 30),
                Type=5, Occurrences=6, Period=1, MonthPosition=1, MonthItem=8,
            ),
            "every month on the second Friday, 6 times from 2030-01-01 to 2030-06-30 (x)",
        ),
        (
            FakeException(
                "x", _day(2030, 1, 1), _day(2030, 2, 1),
                Type=6, Occurrences=10, Period=1, DaysOfWeek=2 + 32,
            ),
            "every week on Monday and Friday, 10 times from 2030-01-01 to 2030-02-01 (x)",
        ),
    ],
)
def test_a_day_off_is_put_into_words(exception: FakeException, said: str) -> None:
    schedule = _read(_project(FakeCalendar(exceptions=[exception]), tasks="None"))
    line = f'- Calendar "Standard", entries for days off: 1. {said}'
    assert line in _words(schedule).splitlines()
    assert schedule.read_check.calendar_exceptions == 1


@pytest.mark.parametrize(
    "pattern",
    [
        {"Type": 8, "Occurrences": 366},  # as many as there are days
        {"Type": 1},  # five times in 366 days, and no word of which
        {"Type": 7, "Period": 2},
        {"Type": 2, "Month": 0, "MonthDay": 1},
        {"Type": 3, "Month": 1, "MonthPosition": 5, "MonthItem": 4},
        {"Type": 5, "MonthPosition": 0, "MonthItem": 10},
        {"Type": 6, "DaysOfWeek": 0},
    ],
)
def test_a_pattern_without_words_is_not_guessed_at(pattern: dict[str, int]) -> None:
    odd = FakeException("x", _day(2030, 1, 1), _day(2031, 1, 1), **{"Occurrences": 5, **pattern})
    words = _words(_read(_project(FakeCalendar(exceptions=[odd]), tasks="None")))
    assert (
        f"in a repeating pattern this tool has no words for, {odd.Occurrences} times from "
        f"2030-01-01 to 2031-01-01 (x)"
    ) in words


def test_days_worked_at_other_hours_are_apart_and_both_are_in_order() -> None:
    schedule = _read(
        _project(
            FakeCalendar(
                exceptions=[
                    FakeException("Late", _day(2031, 1, 2)),
                    FakeException("Inventory", _day(2030, 3, 2), hours=OFFICE_HOURS[:1]),
                    FakeException("Early", _day(2030, 1, 2)),
                    FakeException("Outage", _day(2030, 3, 3), hours=ALL_DAY),
                ]
            ),
            tasks="None",
        )
    )
    lines = _words(schedule).splitlines()
    assert (
        '- Calendar "Standard", entries for days off: 2. 2030-01-02 (Early); '
        "2031-01-02 (Late)"
    ) in lines
    assert (
        '- Calendar "Standard", entries for days worked at hours of their own: 2. '
        "2030-03-02 (Inventory) 08:00-12:00; 2030-03-03 (Outage) 00:00-24:00"
    ) in lines


def test_a_special_week_does_not_call_a_day_off_that_may_be_ordinary() -> None:
    week = FakeWorkWeek(
        "Outage", _day(2030, 2, 3), _day(2030, 2, 16),
        fake_week(**dict.fromkeys(("monday", "tuesday", "wednesday", "thursday", "friday"), ()),
                  saturday=(("9:00 PM", "12:00 AM"),)),
    )
    schedule = _read(_project(FakeCalendar(work_weeks=[week]), tasks="None"))
    assert schedule.calendars_in_use[0].work_weeks[0].start == date(2030, 2, 3)
    assert schedule.read_check.work_weeks == 1
    words = _words(schedule)
    assert (
        '- Calendar "Standard", special work weeks: 1. 2030-02-03 to 2030-02-16 (Outage): '
        "Saturday 21:00-24:00; Monday to Friday and Sunday either off or at the usual hours"
    ) in words
    assert "Microsoft Project does not say which" in words


def test_a_long_list_of_days_is_cut_into_passages_that_name_the_calendar() -> None:
    many = [FakeException(f"Holiday {i}", _day(2030 + i, 1, 2)) for i in range(400)]
    words = _words(_read(_project(FakeCalendar(name="A | B", exceptions=many), tasks="None")))
    passages = [p for p in words.split("\n\n") if "days off" in p and p.startswith("- Cal")]
    assert len(passages) > 2
    for passage in passages:
        assert passage.startswith('- Calendar "A / B", entries for days off: 400, part ')
        assert len(passage) < MAX_BLOCK_CHARS + 200
    assert all(f"(Holiday {i})" in words for i in range(400))


# ---------------------------------------------------------------------------
# What it must not disturb, and what the analyst sees
# ---------------------------------------------------------------------------


def test_a_repeating_holiday_never_reaches_the_tools_own_calculation() -> None:
    """The engine takes an exception for an unbroken run of days off."""
    yearly = FakeException(
        "x", _day(2030, 1, 1), _day(2039, 1, 1), Type=2, Occurrences=9, Month=7, MonthDay=9
    )
    task = FakeTask(
        unique_id=1, task_id=1, duration=960, start=_day(2032, 3, 1), finish=_day(2032, 3, 2)
    )
    results = []
    for exceptions in ([], [yearly]):
        project = FakeProject(
            tasks=[task],
            calendars=[FakeCalendar(exceptions=exceptions)],
            project_start=_day(2032, 3, 1),
        )
        schedule = _read(project)
        assert all(c.exceptions == [] for c in schedule.calendars)
        results.append(compute_cpm(schedule))
    assert results[0] == results[1]


def test_the_line_under_the_file_says_the_calendars_were_read(tmp_path) -> None:
    holidays = [FakeException("x", _day(2030, 1, i)) for i in (2, 3)]
    schedule = _read(
        _project(FakeCalendar(exceptions=holidays), FakeCalendar(name="Nights"), tasks="Nights")
    )
    path = tmp_path / "a.mpp"
    path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1"))
    document = MppExtractor(ScheduleReader(name="r", read=lambda _path: schedule)).extract(path)
    first = document.warnings[0]
    assert first.endswith(
        "2 calendar(s) were read, with 2 entries for holidays and other exceptions to the "
        "usual week."
    )
    assert not any("was not read" in line for line in document.warnings)
