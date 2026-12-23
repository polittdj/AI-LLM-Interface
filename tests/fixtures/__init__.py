"""Synthetic COM-shaped fixture factories for the parser tests.

The Milestone 3 parser is tested without real ``.mpp`` files
(``cui-compliance-constraints §2e``) by constructing in-memory
objects that quack like the MS Project COM surface. This package
holds the factories that build those doubles.

No real schedule data lives here. Every fixture is hand-built from
synthetic numbers per
``cui-compliance-constraints §2e`` "Fixture-data quarantine."
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from app.parsers.com_parser import OPEN_ORDER


class _ComObject:
    """A bag of COM-style attributes.

    ``win32com.client.Dispatch`` returns objects that expose COM
    properties as Python attributes; this minimal stand-in
    accomplishes the same. Uses ``__slots__`` per attribute name is
    not feasible (we want arbitrary properties), so we use a plain
    ``__dict__``.
    """

    def __init__(self, **kwargs: Any) -> None:
        for k, v in kwargs.items():
            setattr(self, k, v)


class RowThatRaises:
    """An entry of a :class:`FakeCollection` whose ``Item`` raises.

    ``times`` tries raise and the next one answers ``then``; without
    ``times`` every try raises. ``blank`` says whether Project's own count
    (``NumberOfTasks``, ``NumberOfResources``) leaves the entry out, as it
    does for a blank row. What ``Tasks.Item`` answers for a blank row over
    automation is not documented and had not been seen when this was
    written; Microsoft's VBA samples test such a row for ``Nothing``.
    ``None`` in a collection stands for that answer, this for an error.
    """

    def __init__(self, then: Any = None, *, times: int | None = None, blank: bool = False) -> None:
        assert (then is None) == (times is None), "what does it answer once it stops raising?"
        self.then = then
        self.blank = blank
        self._left = times

    def answer(self) -> Any:
        if self._left == 0:
            return self.then
        if self._left is not None:
            self._left -= 1
        raise FakeComError(-2147352567, "Exception occurred.")


class FakeCollection:
    """``Count`` and a one-based ``Item``, and no other way in.

    The doubles held plain Python lists until 2026-12-23, so the parser
    kept a second path for them, and nearly every test took the path that
    Microsoft Project never does. This cannot be iterated, measured with
    ``len`` or indexed from zero.
    """

    def __init__(self, items: Sequence[Any] = ()) -> None:
        self._items = list(items)

    @property
    def Count(self) -> int:
        return len(self._items)

    def Item(self, index: int, /) -> Any:
        if not 1 <= index <= len(self._items):
            raise FakeComError(-2147352567, "Exception occurred.")
        item = self._items[index - 1]
        return item.answer() if isinstance(item, RowThatRaises) else item

    def _not_blank(self) -> list[Any]:
        """What Project counts: every entry that is not a blank row.

        ``None`` here is an entry that is there and never answers.
        """
        return [
            item.then if isinstance(item, RowThatRaises) else item
            for item in self._items
            if item is not None and not (isinstance(item, RowThatRaises) and item.blank)
        ]


class _CollectionProperty:
    """A property that holds a list as a :class:`FakeCollection`.

    ``None`` and any other object are kept as they are, so a test can still
    take a collection away or put one of its own in.
    """

    def __set_name__(self, owner: type, name: str) -> None:
        self._name = name

    def __get__(self, holder: Any, owner: type | None = None) -> Any:
        if holder is None:
            return self
        try:
            return vars(holder)[self._name]
        except KeyError:
            raise AttributeError(self._name) from None

    def __set__(self, holder: Any, value: Any) -> None:
        if isinstance(value, (list, tuple)):
            value = FakeCollection(value)
        if isinstance(value, FakeCollection):
            for item in value._not_blank():
                if isinstance(item, FakeResource):
                    item._project = holder
        vars(holder)[self._name] = value


class FakeTask(_ComObject):
    """Stand-in for an MS Project ``Task`` COM object.

    All COM properties referenced by the parser are exposed as
    attributes. Defaults mirror MS Project's defaults for a freshly-
    inserted task (FixedUnits, ASAP, no constraint date, not a
    summary, not a milestone, active).

    ``Stop`` and ``Resume`` are the text ``"NA"`` until progress is
    entered: Microsoft's property page says so of ``Resume``, and its field
    page of both. The default is that and nothing cleverer, so a test with
    progress on a task gives both itself. On the workstation a completed
    task had its finish in both.
    """

    Assignments = _CollectionProperty()

    def __init__(
        self,
        *,
        unique_id: int | None,
        task_id: int = 1,
        name: str | None = "Task",
        wbs: str = "1",
        outline_level: int = 1,
        start: datetime | None = None,
        finish: datetime | None = None,
        early_start: datetime | None = None,
        early_finish: datetime | None = None,
        late_start: datetime | None = None,
        late_finish: datetime | None = None,
        baseline_start: datetime | None = None,
        baseline_finish: datetime | None = None,
        actual_start: datetime | None = None,
        actual_finish: datetime | None = None,
        deadline: datetime | None = None,
        duration: int = 0,
        remaining_duration: int = 0,
        actual_duration: int = 0,
        baseline_duration: int = 0,
        total_slack: int = 0,
        free_slack: int = 0,
        constraint_type: int = 0,
        constraint_date: datetime | None = None,
        percent_complete: float = 0.0,
        task_type: int = 0,
        milestone: bool = False,
        summary: bool = False,
        critical: bool = False,
        active: bool = True,
        predecessors: str = "",
        assignments: Sequence[Any] | FakeCollection | None = None,
        calendar: Any = "None",
        external: bool = False,
        stop: Any = "NA",
        resume: Any = "NA",
    ) -> None:
        super().__init__(
            UniqueID=unique_id,
            ID=task_id,
            Name=name,
            WBS=wbs,
            OutlineLevel=outline_level,
            Start=start,
            Finish=finish,
            EarlyStart=early_start,
            EarlyFinish=early_finish,
            LateStart=late_start,
            LateFinish=late_finish,
            BaselineStart=baseline_start,
            BaselineFinish=baseline_finish,
            ActualStart=actual_start,
            ActualFinish=actual_finish,
            Deadline=deadline,
            Duration=duration,
            RemainingDuration=remaining_duration,
            ActualDuration=actual_duration,
            BaselineDuration=baseline_duration,
            TotalSlack=total_slack,
            FreeSlack=free_slack,
            LevelingDelay=0,
            ConstraintType=constraint_type,
            ConstraintDate=constraint_date,
            PercentComplete=percent_complete,
            Type=task_type,
            Milestone=milestone,
            Summary=summary,
            Critical=critical,
            Active=active,
            Predecessors=predecessors,
            Assignments=[] if assignments is None else assignments,
            Calendar=calendar,
            ExternalTask=external,
            Stop=stop,
            Resume=resume,
        )


class FakeAssignment(_ComObject):
    """Stand-in for an MS Project ``Assignment`` COM object."""

    def __init__(
        self,
        *,
        resource_unique_id: int,
        task_unique_id: int,
        units: float = 1.0,
        work: int = 0,
    ) -> None:
        super().__init__(
            ResourceUniqueID=resource_unique_id,
            TaskUniqueID=task_unique_id,
            Units=units,
            Work=work,
        )


class FakeResource(_ComObject):
    """Stand-in for an MS Project ``Resource`` COM object.

    ``Assignments`` is every assignment to it that the tasks of its project
    hold, the same objects, unless a test sets it. One that raises on the
    task's side is in it when it has an answer to give, and a task whose
    assignments a test took away or replaced adds none.
    """

    def __init__(
        self,
        *,
        unique_id: int,
        resource_id: int = 1,
        name: str = "Resource",
        resource_type: int = 0,
        initials: str = "",
        group: str = "",
        max_units: float = 1.0,
    ) -> None:
        super().__init__(
            UniqueID=unique_id,
            ID=resource_id,
            Name=name,
            Type=resource_type,
            Initials=initials,
            Group=group,
            MaxUnits=max_units,
        )
        self._project: FakeProject | None = None
        self._assignments: FakeCollection | None = None

    @property
    def Assignments(self) -> FakeCollection:
        if self._assignments is not None:
            return self._assignments
        rows = self._project.Tasks if self._project is not None else None
        tasks = rows._not_blank() if isinstance(rows, FakeCollection) else []
        held = [getattr(task, "Assignments", None) for task in tasks]
        return FakeCollection(
            [
                assignment
                for collection in held
                if isinstance(collection, FakeCollection)
                for assignment in collection._not_blank()
                if assignment is not None and assignment.ResourceUniqueID == self.UniqueID
            ]
        )

    @Assignments.setter
    def Assignments(self, value: Sequence[FakeAssignment]) -> None:
        self._assignments = FakeCollection(value)


class FakeShift(_ComObject):
    """Stand-in for a ``Shift``, answering as Project did on 2026-12-23.

    On the workstation, build 16.0.20625: a time is text ("8:00 AM"), both
    ends of a shift that is not used are the number 0, and a day worked
    around the clock is "12:00 AM" to "12:00 AM". Microsoft documents only
    that both are a Variant.
    """

    def __init__(self, start: Any = 0, finish: Any = 0) -> None:
        super().__init__(Start=start, Finish=finish)


OFFICE_HOURS = (("8:00 AM", "12:00 PM"), ("1:00 PM", "5:00 PM"))


class _WithShifts(_ComObject):
    def __init__(self, hours: Sequence[tuple[Any, Any]] = (), **kwargs: Any) -> None:
        super().__init__(**kwargs)
        for number in range(1, 6):
            ends = hours[number - 1] if number <= len(hours) else ()
            setattr(self, f"Shift{number}", FakeShift(*ends))


class FakeWeekDay(_WithShifts):
    """Stand-in for a ``WeekDay`` and for a ``WorkWeekDay``."""

    def __init__(self, hours: Sequence[tuple[Any, Any]] = ()) -> None:
        super().__init__(hours, Working=bool(hours))


class FakeException(_WithShifts):
    """Stand-in for a calendar ``Exception``. It has no ``Working``: Project's
    has none, and only its hours say whether the day is worked."""

    def __init__(
        self,
        name: str,
        start: datetime,
        finish: datetime | None = None,
        hours: Sequence[tuple[Any, Any]] = (),
        **pattern: int,
    ) -> None:
        given = dict.fromkeys(
            ("Period", "DaysOfWeek", "MonthPosition", "MonthItem", "Month", "MonthDay"), 0
        )
        super().__init__(
            hours,
            **{
                "Name": name,
                "Start": start,
                "Finish": finish or start,
                "Type": 1,
                "Occurrences": 1,
                **given,
                **pattern,
            },
        )


def fake_week(**days: Sequence[tuple[Any, Any]]) -> list[FakeWeekDay]:
    """Sunday first, as Project numbers them. Office hours unless given."""
    names = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
    assert days.keys() <= set(names)
    return [
        FakeWeekDay(days.get(name, () if name in ("sunday", "saturday") else OFFICE_HOURS))
        for name in names
    ]


class FakeWorkWeek(_ComObject):
    """Stand-in for a ``WorkWeek``. A day left at the calendar's usual hours and
    a day that is off both answer that they are not worked, as seen."""

    WeekDays = _CollectionProperty()

    def __init__(
        self, name: str, start: datetime, finish: datetime, days: Sequence[FakeWeekDay]
    ) -> None:
        super().__init__(Name=name, Start=start, Finish=finish, WeekDays=days)


class FakeCalendar(_ComObject):
    """Stand-in for an MS Project ``Calendar`` COM object.

    It has no ``HoursPerDay``, because Project's has none. This double had
    one until 2026-12-23, and two tests passed on it.
    """

    WeekDays = _CollectionProperty()
    Exceptions = _CollectionProperty()
    WorkWeeks = _CollectionProperty()

    def __init__(
        self,
        *,
        name: str = "Standard",
        week: Sequence[FakeWeekDay] | None = None,
        exceptions: Sequence[FakeException] = (),
        work_weeks: Sequence[FakeWorkWeek] = (),
    ) -> None:
        super().__init__(
            Name=name,
            WeekDays=fake_week() if week is None else week,
            Exceptions=exceptions,
            WorkWeeks=work_weeks,
        )


class FakeProject(_ComObject):
    """Stand-in for an MS Project ``Project`` COM object.

    Only members Microsoft documents on ``Project``
    (https://learn.microsoft.com/office/vba/api/project.project). This
    double used to supply ``MinutesPerWeek``, ``DefaultCalendarName`` and
    ``Calendars``, none of which exists, so the parser read invented
    values in every test and a default in every real file.

    ``NumberOfTasks`` and ``NumberOfResources`` are counted from the rows
    held here, "not including blank entries" as Microsoft words both.
    Whether Project's count includes a row that stands for another
    project's task is not documented: ``counts_external_tasks`` is either
    answer. A test sets either count only to make it wrong.
    """

    Tasks = _CollectionProperty()
    Resources = _CollectionProperty()
    BaseCalendars = _CollectionProperty()
    Subprojects = _CollectionProperty()

    def __init__(
        self,
        *,
        name: str = "Synthetic",
        status_date: Any = None,
        project_start: datetime | None = None,
        project_finish: datetime | None = None,
        tasks: Sequence[FakeTask | RowThatRaises | None] | FakeCollection = (),
        resources: Sequence[FakeResource | RowThatRaises | None] | FakeCollection = (),
        calendars: Sequence[FakeCalendar] | FakeCollection | None = None,
        hours_per_day: float = 8.0,
        hours_per_week: float = 40.0,
        default_calendar_name: str = "Standard",
        counts_external_tasks: bool = True,
    ) -> None:
        self._counts_external_tasks = counts_external_tasks
        self._number_of_tasks: int | None = None
        self._number_of_resources: int | None = None
        super().__init__(
            Name=name,
            StatusDate=status_date,
            ProjectStart=project_start,
            ProjectFinish=project_finish,
            Tasks=tasks,
            Resources=resources,
            BaseCalendars=calendars
            or [FakeCalendar(name=default_calendar_name)],
            Calendar=next(
                (
                    each
                    for each in (calendars if isinstance(calendars, (list, tuple)) else ())
                    if each.Name == default_calendar_name
                ),
                FakeCalendar(name=default_calendar_name),
            ),
            HoursPerDay=hours_per_day,
            HoursPerWeek=hours_per_week,
            Subprojects=[],
        )

    @property
    def NumberOfTasks(self) -> int:
        if self._number_of_tasks is not None:
            return self._number_of_tasks
        if not isinstance(self.Tasks, FakeCollection):
            return self.Tasks.Count  # a test's own, taken to hold no blank row
        return sum(
            task is None or self._counts_external_tasks or not task.ExternalTask
            for task in self.Tasks._not_blank()
        )

    @NumberOfTasks.setter
    def NumberOfTasks(self, value: int) -> None:
        self._number_of_tasks = value

    @property
    def NumberOfResources(self) -> int:
        if self._number_of_resources is not None:
            return self._number_of_resources
        if not isinstance(self.Resources, FakeCollection):
            return self.Resources.Count
        return len(self.Resources._not_blank())

    @NumberOfResources.setter
    def NumberOfResources(self, value: int) -> None:
        self._number_of_resources = value


class FakeComError(Exception):
    """The shape of ``pywintypes.com_error``: four items, readable by name.

    ``excepinfo`` is (number, source, description, help file, help
    context, scode). Only the two numbers are safe to show.
    """

    def __init__(
        self, hresult: int, strerror: str, excepinfo: tuple[object, ...] | None = None
    ) -> None:
        super().__init__(hresult, strerror, excepinfo, None)
        self.hresult = hresult
        self.strerror = strerror
        self.excepinfo = excepinfo
        self.argerror = None


class FakeMSProjectApp:
    """Stand-in for the ``MSProject.Application`` COM object.

    Records call order so tests can assert that ``Visible = False``
    and ``DisplayAlerts = False`` were set **before** ``FileOpenEx``
    (parser gotcha P-equiv-2 / skill §3.2 Gotcha 2).
    """

    def __init__(
        self,
        project: FakeProject | None = None,
        *,
        file_open_should_raise: BaseException | None = None,
        user_control: bool = False,
        auto_level: bool = False,
    ) -> None:
        self._auto_level = auto_level
        self._blank: FakeProject | None = None
        self._project = project or FakeProject()
        self._file_open_should_raise = file_open_should_raise
        self.call_log: list[str] = []
        self.opened: list[tuple[str, dict[str, object]]] = []
        self.Visible: bool = True
        self.DisplayAlerts: bool = True
        self.AutomationSecurity: int = 2
        self.UserControl: bool = user_control
        self.ActiveProject: FakeProject | None = None
        self._closed: bool = False
        self._quit: bool = False

    def __setattr__(self, name: str, value: object) -> None:
        if name in ("Visible", "DisplayAlerts", "AutomationSecurity"):
            # Track the order of these writes via the call log.
            super().__setattr__(name, value)
            log = self.__dict__.setdefault("call_log", [])
            log.append(f"set:{name}={value}")
            return
        super().__setattr__(name, value)

    # No method here takes a named argument, because an object wrapped while
    # Project was starting takes none (``com_parser.open_arguments``). A fake
    # that did accept them hid that until the first workstation run.

    def FileOpenEx(self, path: str, /, *args: object) -> bool:
        given = zip(OPEN_ORDER, args, strict=False)
        self.opened.append((path, {name: value for name, value in given if value is not None}))
        self.call_log.append(f"FileOpenEx:{path}")
        if self._file_open_should_raise is not None:
            raise self._file_open_should_raise
        self.ActiveProject = self._project
        return True

    @property
    def AutoLevel(self) -> bool:
        return self._auto_level

    @AutoLevel.setter
    def AutoLevel(self, value: bool) -> None:
        # What the workstation answered, 2026-12-22.
        if self.ActiveProject is None:
            said = "The method is not available in this situation."
            raise FakeComError(-2147352567, "Exception occurred.", (1100, "", said, "", 0, 1100))
        self._auto_level = value
        on = "blank" if self.ActiveProject is self._blank else "file"
        self.call_log.append(f"AutoLevel={value} on {on}")

    def FileNew(self, SummaryInfo: bool = True, /) -> bool:
        self.call_log.append(f"FileNew:SummaryInfo={SummaryInfo}")
        self._blank = FakeProject(name="Project1")
        self._blank.FullName = "Project1"
        self.ActiveProject = self._blank
        return True

    def FileClose(self, Save: int = 2, /) -> None:
        self.call_log.append(f"FileClose:Save={Save}")
        self._closed = True
        self.ActiveProject = self._blank

    def Quit(self, SaveChanges: int = 2, /) -> None:
        self.call_log.append(f"Quit:SaveChanges={SaveChanges}")
        self._quit = True

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def quit_called(self) -> bool:
        return self._quit


def make_minimal_project(
    *,
    status_date: datetime | None = None,
) -> FakeProject:
    """Build a 2-task synthetic project covering the happy path."""
    t1 = FakeTask(
        unique_id=10,
        task_id=1,
        name="Start",
        start=datetime(2025, 1, 1, 8, 0, 0),
        finish=datetime(2025, 1, 8, 17, 0, 0),
        duration=2400,
        remaining_duration=0,
        actual_duration=2400,
        percent_complete=100.0,
        stop=datetime(2025, 1, 8, 17, 0, 0),
        resume=datetime(2025, 1, 8, 17, 0, 0),
    )
    t2 = FakeTask(
        unique_id=20,
        task_id=2,
        name="Next",
        start=datetime(2025, 1, 9, 8, 0, 0),
        finish=datetime(2025, 1, 16, 17, 0, 0),
        duration=2400,
        remaining_duration=2400,
        predecessors="1",
    )
    return FakeProject(
        name="Synthetic",
        status_date=status_date,
        project_start=datetime(2025, 1, 1, 8, 0, 0),
        project_finish=datetime(2025, 1, 16, 17, 0, 0),
        tasks=[t1, t2],
    )


__all__ = [
    "OFFICE_HOURS",
    "FakeAssignment",
    "FakeCalendar",
    "FakeCollection",
    "FakeComError",
    "FakeException",
    "FakeMSProjectApp",
    "FakeProject",
    "FakeResource",
    "FakeShift",
    "FakeTask",
    "FakeWeekDay",
    "FakeWorkWeek",
    "RowThatRaises",
    "fake_week",
    "make_minimal_project",
]
