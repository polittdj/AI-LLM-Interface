"""Working time on a calendar as the file has it. Every date is made up."""

# ruff: noqa: E501

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.engine.working_hours import WorkingHours, days_of
from app.models import CalendarInUse, DaysThatDiffer, SpecialWeek, WorkingTime

OFFICE = [WorkingTime(from_minute=480, to_minute=720), WorkingTime(from_minute=780, to_minute=1020)]
MORNING = OFFICE[:1]


def _week(hours: list[WorkingTime] = OFFICE) -> list[list[WorkingTime]]:
    return [[], hours, hours, hours, hours, hours, []]


def _hours(*exceptions: DaysThatDiffer, weeks: tuple[SpecialWeek, ...] = ()) -> WorkingHours:
    return WorkingHours(
        CalendarInUse(name="c", week=_week(), exceptions=list(exceptions), work_weeks=list(weeks))
    )


def _off(start: date, finish: date | None = None, kind: int = 1, **more: Any) -> DaysThatDiffer:
    more.setdefault("occurrences", 1)
    return DaysThatDiffer(kind=kind, start=start, finish=finish or start, **more)


def _at(month: int, day: int, hour: int = 8, minute: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


@pytest.mark.parametrize(
    ("start", "finish", "minutes"),
    [
        (_at(3, 2, 17), _at(3, 3, 8), 0),  # a night
        (_at(3, 6, 17), _at(3, 9, 8), 0),  # a weekend
        (_at(3, 2, 12), _at(3, 2, 13), 0),  # lunch
        (_at(3, 2, 12), _at(3, 2, 13, 1), 1),
        (_at(3, 2, 8), _at(3, 2, 17), 480),
        (_at(3, 6, 16), _at(3, 9, 9), 120),
        (_at(3, 2, 8), _at(3, 2, 8), 0),
        (_at(3, 3, 8), _at(3, 2, 16), -60),
    ],
)
def test_only_working_time_counts(start: datetime, finish: datetime, minutes: int) -> None:
    assert _hours().between(start, finish) == (minutes, True)


def test_a_holiday_is_no_gap_and_half_a_holiday_is_half_of_one() -> None:
    monday = date(2026, 3, 9)
    assert _hours(_off(monday)).between(_at(3, 6, 17), _at(3, 10, 8)) == (0, True)
    assert _hours(_off(monday, hours=MORNING)).between(_at(3, 6, 17), _at(3, 10, 8)) == (240, True)
    assert _hours().between(_at(3, 6, 17), _at(3, 10, 8)) == (480, True)


@pytest.mark.parametrize(
    ("each", "days"),
    [
        (_off(date(2026, 3, 2), date(2026, 3, 4), occurrences=3), ["2026-03-02", "2026-03-03", "2026-03-04"]),
        (_off(date(2026, 3, 2), date(2026, 3, 6), 7, period=2, occurrences=3), ["2026-03-02", "2026-03-04", "2026-03-06"]),
        (_off(date(2025, 7, 4), date(2027, 7, 4), 2, month=7, month_day=4, occurrences=3), ["2025-07-04", "2026-07-04", "2027-07-04"]),
        # The last Monday of May, the fourth Thursday of November.
        (_off(date(2026, 5, 25), date(2027, 5, 31), 3, month=5, month_position=4, month_item=4, occurrences=2), ["2026-05-25", "2027-05-31"]),
        (_off(date(2026, 11, 26), date(2027, 11, 25), 3, month=11, month_position=3, month_item=7, occurrences=2), ["2026-11-26", "2027-11-25"]),
        (_off(date(2026, 11, 15), date(2027, 3, 15), 4, period=2, month_day=15, occurrences=3), ["2026-11-15", "2027-01-15", "2027-03-15"]),
        (_off(date(2026, 1, 31), date(2026, 3, 31), 4, month_day=31, occurrences=2), ["2026-01-31", "2026-03-31"]),
        (_off(date(2026, 12, 1), date(2027, 1, 1), 5, month_position=0, month_item=1, occurrences=2), ["2026-12-01", "2027-01-01"]),
        # Every second week on Monday and Friday (2 + 32), from a Wednesday on.
        (_off(date(2026, 3, 4), date(2026, 3, 20), 6, period=2, days_of_week=34, occurrences=3), ["2026-03-06", "2026-03-16", "2026-03-20"]),
    ],
)  # fmt: skip
def test_the_days_of_a_pattern(each: DaysThatDiffer, days: list[str]) -> None:
    assert sorted(str(day) for day in days_of(each)) == days


@pytest.mark.parametrize(
    "each",
    [
        _off(date(2026, 3, 9), date(2026, 3, 13), occurrences=2),  # Project counts another number
        _off(date(2026, 3, 9), kind=8),
        _off(date(2026, 3, 9), kind=3, month=13),
        _off(date(2026, 3, 9), kind=5, month_position=9),
    ],
)
def test_a_pattern_that_is_not_understood_makes_its_days_uncertain(each: DaysThatDiffer) -> None:
    assert days_of(each) is None
    hours = _hours(each)
    assert hours.between(_at(3, 6, 17), _at(3, 10, 8)) == (480, False)
    assert hours.between(_at(3, 6, 8), _at(3, 6, 17)) == (480, True)


def test_a_special_work_week() -> None:
    week = SpecialWeek(
        start=date(2026, 3, 9), finish=date(2026, 3, 15), week=[MORNING, MORNING, *[[] for _ in range(5)]]
    )
    hours = _hours(weeks=(week,))
    assert hours.on(date(2026, 3, 9)) == (MORNING, True)
    assert hours.on(date(2026, 3, 15)) == (MORNING, True)
    # Off or at the usual hours: Project gives one answer for both.
    assert hours.on(date(2026, 3, 10)) == (OFFICE, False)
    assert hours.on(date(2026, 3, 14)) == ([], True)
    assert hours.on(date(2026, 3, 16)) == (OFFICE, True)
    holiday = _hours(_off(date(2026, 3, 9)), weeks=(week,))
    assert holiday.on(date(2026, 3, 9)) == ([], True)
