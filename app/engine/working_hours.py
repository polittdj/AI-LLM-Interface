"""Working time between two instants, on a calendar as the file has it.

:mod:`app.engine.calendar_math` works from :class:`Calendar`: Monday to
Friday, one window a day, and no holidays unless they are put in as runs of
days. This works from :class:`CalendarInUse`, which has the real hours, the
lunch break, the holidays and the patterns they repeat in. It is what tells a
gap in a chain of work from a night, a weekend or a holiday.

What cannot be told is said and not guessed: every figure comes with whether
each day in it was understood.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta

from app.models import CalendarInUse, DaysThatDiffer, WorkingTime

_DAY = timedelta(days=1)
Hours = Sequence[WorkingTime]


def _weekday(day: date) -> int:
    """0 Sunday to 6 Saturday, as Project counts them."""
    return day.isoweekday() % 7


def _of_kind(day: date, item: int) -> bool:
    """``PjExceptionItem``: 0 any day, 1 weekday, 2 weekend day, 3 Sunday..."""
    if item == 0:
        return True
    if item in (1, 2):
        return (_weekday(day) in (0, 6)) is (item == 2)
    return _weekday(day) == item - 3


def _in_month(year: int, month: int, each: DaysThatDiffer, *, positional: bool) -> date | None:
    if not positional:
        try:
            return date(year, month, each.month_day)
        except ValueError:
            return None
    first = date(year, month, 1)
    after = date(year + month // 12, month % 12 + 1, 1)
    days = [
        first + n * _DAY
        for n in range((after - first).days)
        if _of_kind(first + n * _DAY, each.month_item)
    ]
    # 0 first to 3 fourth, 4 last. Each kind of day comes four times or more.
    return days[-1 if each.month_position == 4 else each.month_position]


def _candidates(each: DaysThatDiffer) -> Iterator[date | None]:
    step = max(1, each.period)
    match each.kind:
        case 1 | 7:
            yield from (
                each.start + n * _DAY for n in range(0, (each.finish - each.start).days + 1, step)
            )
        case 2 | 3:
            for year in range(each.start.year, each.finish.year + 1):
                yield _in_month(year, each.month, each, positional=each.kind == 3)
        case 4 | 5:
            first = each.start.year * 12 + each.start.month - 1
            last = each.finish.year * 12 + each.finish.month - 1
            for number in range(first, last + 1, step):
                yield _in_month(number // 12, number % 12 + 1, each, positional=each.kind == 5)
        case 6:
            sunday = each.start - _weekday(each.start) * _DAY
            for n in range((each.finish - sunday).days + 1):
                day = sunday + n * _DAY
                if n // 7 % step == 0 and each.days_of_week & 1 << _weekday(day):
                    yield day


def days_of(each: DaysThatDiffer) -> frozenset[date] | None:
    """The days one exception stands for, or ``None`` if that is not certain.

    Held against Project's own count of them.
    """
    try:
        days = frozenset(
            day for day in _candidates(each) if day and each.start <= day <= each.finish
        )
    except (IndexError, ValueError):  # a month or a position that is none
        return None
    return days if days and len(days) == each.occurrences else None


class WorkingHours:
    """One calendar, asked day by day."""

    def __init__(self, calendar: CalendarInUse) -> None:
        self._week = calendar.week
        self._exceptions: dict[date, Hours] = {}
        self._not_understood: list[tuple[date, date]] = []
        for each in calendar.exceptions:
            days = days_of(each)
            if days is None:
                self._not_understood.append((each.start, each.finish))
                continue
            for day in days:
                self._exceptions.setdefault(day, each.hours)
        self._work_weeks = calendar.work_weeks

    def on(self, day: date) -> tuple[Hours, bool]:
        """The hours of ``day``, and whether they are certain."""
        if day in self._exceptions:
            return self._exceptions[day], True
        certain = not any(start <= day <= finish for start, finish in self._not_understood)
        usual = self._week[_weekday(day)]
        for special in self._work_weeks:
            if special.start <= day <= special.finish:
                hours = special.week[_weekday(day)]
                # Project answers alike for a day off and one at the usual hours.
                return hours or usual, certain and bool(hours or not usual)
        return usual, certain

    def between(self, start: datetime, finish: datetime) -> tuple[int, bool]:
        """Working minutes from ``start`` to ``finish``, below zero when
        ``finish`` is the earlier, and whether every day in it is certain."""
        if finish < start:
            minutes, certain = self.between(finish, start)
            return -minutes, certain
        seconds, all_certain = 0.0, True
        day = start.date()
        while day <= finish.date():
            hours, certain = self.on(day)
            midnight = datetime(day.year, day.month, day.day, tzinfo=start.tzinfo)
            opens = max(start, midnight)
            closes = min(finish, midnight + _DAY)
            if opens < closes:
                all_certain = all_certain and certain
                for each in hours:
                    here = min(closes, midnight + timedelta(minutes=each.to_minute)) - max(
                        opens, midnight + timedelta(minutes=each.from_minute)
                    )
                    seconds += max(0.0, here.total_seconds())
            day += _DAY
        return round(seconds / 60), all_certain


__all__ = ["WorkingHours", "days_of"]
