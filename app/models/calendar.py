"""Calendar model.

Maps to MS Project's ``Calendar`` COM object and its
``WeekDays`` / ``Exceptions`` collections. The CPM engine
(Milestone 4) reads ``hours_per_day`` to convert duration minutes to
working days per ``mpp-parsing-com-automation §3.5`` (Gotcha 5).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models._validators import require_tz_aware


class WorkingTime(BaseModel):
    """A single working window inside a weekday or exception day.

    Maps to one ``Calendar.WeekDays(...).WorkingTimes(i)`` record. The
    pair represents a contiguous interval of working time expressed in
    minutes-since-midnight. The CPM engine (Milestone 4) treats the
    union of all ``WorkingTime`` intervals on a given calendar day as
    that day's working capacity.
    """

    model_config = ConfigDict(extra="forbid")

    from_minute: Annotated[int, Field(ge=0, le=24 * 60)]
    """Start of the working window in minutes from midnight (0..1440).

    COM property: ``WorkingTime.From`` (a ``Date`` whose date part is
    arbitrary; only the time part is meaningful).
    """

    to_minute: Annotated[int, Field(ge=0, le=24 * 60)]
    """End of the working window in minutes from midnight (0..1440).

    COM property: ``WorkingTime.To``. Must be strictly greater than
    ``from_minute``.
    """

    @field_validator("to_minute")
    @classmethod
    def _to_after_from(cls, v: int, info) -> int:
        from_minute = info.data.get("from_minute")
        if from_minute is not None and v <= from_minute:
            raise ValueError("to_minute must be strictly greater than from_minute")
        return v


class CalendarException(BaseModel):
    """A non-default working/non-working override on a specific date.

    Maps to ``Calendar.Exceptions(i)``. Used to represent holidays,
    weekend overrides, blackout periods, and contractor stand-down
    days. The interval is a closed date range (``start`` and ``finish``
    inclusive) per the COM ``Exception.Start`` / ``Exception.Finish``
    properties.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    """COM property: ``Exception.Name``. Free-text label
    (e.g. ``"US Federal Holidays"``)."""

    start: datetime
    """Inclusive start of the exception window.

    COM property: ``Exception.Start``. tz-aware (G1).
    """

    finish: datetime
    """Inclusive end of the exception window.

    COM property: ``Exception.Finish``. tz-aware (G1).
    """

    is_working: bool = False
    """``True`` if the exception declares working time on what would
    otherwise be a non-working day; ``False`` for the more common
    non-working override (holiday).

    COM derivation: presence of ``WorkingTimes`` on the exception in
    MS Project's COM model.
    """

    working_times: list[WorkingTime] = Field(default_factory=list)
    """Working windows when ``is_working=True``. Empty otherwise.

    COM derivation: ``Exception.Shift1Start/Shift1Finish`` etc.,
    flattened to a uniform ``WorkingTime`` list.
    """

    @field_validator("start", "finish")
    @classmethod
    def _tz_aware(cls, v: datetime) -> datetime:
        return require_tz_aware(v)  # type: ignore[return-value]

    @field_validator("finish")
    @classmethod
    def _finish_after_start(cls, v: datetime, info) -> datetime:
        start = info.data.get("start")
        if start is not None and v < start:
            raise ValueError("finish must be on or after start")
        return v


class Calendar(BaseModel):
    """A named project calendar.

    Maps to MS Project's ``Calendar`` COM object. The ``hours_per_day``
    figure is the conversion factor used by the CPM engine and the
    DCMA metric layer to translate duration minutes (Gotcha 5,
    ``mpp-parsing-com-automation §3.5``) into the working-day units the
    presentation layer renders.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    """COM property: ``Calendar.Name``. The project default calendar
    is conventionally named ``"Standard"``."""

    hours_per_day: Annotated[float, Field(gt=0, le=24)] = 8.0
    """Working hours per day used to convert minutes → working days.

    COM derivation: project-level ``Options.HoursPerDay`` (the
    project-default conversion factor); per-calendar overrides are
    supported via per-day ``WorkingTime`` totals if needed downstream.
    """

    working_days_per_week: Annotated[int, Field(ge=1, le=7)] = 5
    """Working days per week. Project default is 5 (Mon–Fri).

    COM derivation: count of ``WeekDays`` whose ``Working == True``.
    """

    minutes_per_week: Annotated[int, Field(ge=0)] = 5 * 8 * 60
    """Working minutes per week. Used by some downstream slip
    conversions; defaults to ``working_days_per_week * hours_per_day *
    60``.

    COM derivation: project-level ``Options.MinutesPerWeek``.
    """

    exceptions: list[CalendarException] = Field(default_factory=list)
    """Calendar exceptions (holidays, blackouts, working overrides)."""


class DaysThatDiffer(BaseModel):
    """One of a calendar's exceptions, as Microsoft Project holds it.

    One entry can stand for a holiday every year for ten years, so ``start``
    and ``finish`` are the bounds of the pattern and **not** a run of days.
    ``CalendarException`` is a run of days, which is why the two are apart.
    COM object: ``Exception``.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    kind: int
    """COM property: ``Exception.Type`` (``PjExceptionType``, 1 to 8)."""
    start: date
    finish: date
    occurrences: int = 0
    """How many times, by Project's own count."""
    period: int = 0
    """Every how many days, weeks or months. 0 where Project has none."""
    days_of_week: int = 0
    """A sum: 1 Sunday, 2 Monday, 4 Tuesday, to 64 Saturday."""
    month_position: int = 0
    """``PjExceptionPosition``: 0 first to 3 fourth, 4 last."""
    month_item: int = 0
    """``PjExceptionItem``: 3 Sunday to 9 Saturday."""
    month: int = 0
    """``PjMonth``: 1 January to 12 December."""
    month_day: int = 0
    hours: list[WorkingTime] = Field(default_factory=list)
    """Empty for a day off."""


class SpecialWeek(BaseModel):
    """A work week a calendar uses between two dates. COM object: ``WorkWeek``.

    A day with no hours here is off, or is worked at the calendar's usual
    hours: Project gives the same answer for both (seen 2026-12-23).
    """

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    start: date
    finish: date
    week: Annotated[list[list[WorkingTime]], Field(min_length=7, max_length=7)]
    """Sunday first."""


class CalendarInUse(BaseModel):
    """The project's calendar, or one a task names, as the file has it.

    For showing, and for the driving path (:mod:`app.engine.driving_trace`).
    The CPM engine does not use it: that works from :class:`Calendar`, which
    holds the project's settings only.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    is_projects: bool = False
    task_unique_ids: list[int] = Field(default_factory=list)
    """Tasks that name it. One that names none follows the project's."""
    week: Annotated[list[list[WorkingTime]], Field(min_length=7, max_length=7)]
    """The usual hours of each day, Sunday first. Empty for a day off."""
    exceptions: list[DaysThatDiffer] = Field(default_factory=list)
    work_weeks: list[SpecialWeek] = Field(default_factory=list)
