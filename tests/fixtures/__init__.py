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


class FakeTask(_ComObject):
    """Stand-in for an MS Project ``Task`` COM object.

    All COM properties referenced by the parser are exposed as
    attributes. Defaults mirror MS Project's defaults for a freshly-
    inserted task (FixedUnits, ASAP, no constraint date, not a
    summary, not a milestone, active).
    """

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
        assignments: list[FakeAssignment] | None = None,
        calendar: Any = "None",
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
            Assignments=assignments or [],
            Calendar=calendar,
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
    """Stand-in for an MS Project ``Resource`` COM object."""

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


class FakeCalendar(_ComObject):
    """Stand-in for an MS Project ``Calendar`` COM object."""

    def __init__(
        self,
        *,
        name: str = "Standard",
        hours_per_day: float = 8.0,
    ) -> None:
        super().__init__(Name=name, HoursPerDay=hours_per_day)


class FakeProject(_ComObject):
    """Stand-in for an MS Project ``Project`` COM object.

    Only members Microsoft documents on ``Project``
    (https://learn.microsoft.com/office/vba/api/project.project). This
    double used to supply ``MinutesPerWeek``, ``DefaultCalendarName`` and
    ``Calendars``, none of which exists, so the parser read invented
    values in every test and a default in every real file.
    """

    def __init__(
        self,
        *,
        name: str = "Synthetic",
        status_date: Any = None,
        project_start: datetime | None = None,
        project_finish: datetime | None = None,
        tasks: list[FakeTask] | None = None,
        resources: list[FakeResource] | None = None,
        calendars: list[FakeCalendar] | None = None,
        hours_per_day: float = 8.0,
        hours_per_week: float = 40.0,
        default_calendar_name: str = "Standard",
    ) -> None:
        super().__init__(
            Name=name,
            StatusDate=status_date,
            ProjectStart=project_start,
            ProjectFinish=project_finish,
            Tasks=tasks or [],
            Resources=resources or [],
            BaseCalendars=calendars
            or [FakeCalendar(name=default_calendar_name)],
            Calendar=FakeCalendar(name=default_calendar_name),
            HoursPerDay=hours_per_day,
            HoursPerWeek=hours_per_week,
        )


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
    "FakeAssignment",
    "FakeCalendar",
    "FakeComError",
    "FakeMSProjectApp",
    "FakeProject",
    "FakeResource",
    "FakeTask",
    "make_minimal_project",
]
