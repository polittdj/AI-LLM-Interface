"""The stand-in for Microsoft Project, held to what Microsoft documents.

No machine that runs these tests has Project, so the reader is tested
against ``tests/fixtures``. A double that can do more than Project can
makes a test pass on something that will never happen. Twice it had
members Project does not have, and until 2026-12-23 its collections were
Python lists.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import pytest

from app.parsers.com_parser import MPProjectParser
from tests.fixtures import (
    FakeAssignment,
    FakeCalendar,
    FakeCollection,
    FakeComError,
    FakeException,
    FakeMSProjectApp,
    FakeProject,
    FakeResource,
    FakeShift,
    FakeTask,
    FakeWeekDay,
    FakeWorkWeek,
    RowThatRaises,
    fake_week,
)

DAY = datetime(2030, 1, 2, tzinfo=UTC)

DOCUMENTED = {
    "Project": {
        "BaseCalendars", "Calendar", "FullName", "HoursPerDay", "HoursPerWeek", "Name",
        "NumberOfResources", "NumberOfTasks", "ProjectFinish", "ProjectStart", "Resources",
        "StatusDate", "Subprojects", "Tasks",
    },
    "Task": {
        "Active", "ActualDuration", "ActualFinish", "ActualStart", "Assignments",
        "BaselineDuration", "BaselineFinish", "BaselineStart", "Calendar", "ConstraintDate",
        "ConstraintType", "Critical", "Deadline", "Duration", "EarlyFinish", "EarlyStart",
        "ExternalTask", "Finish", "FreeSlack", "ID", "LateFinish", "LateStart",
        "LevelingDelay", "Milestone", "Name", "OutlineLevel", "PercentComplete",
        "Predecessors", "RemainingDuration", "Resume", "Start", "Stop", "Summary",
        "TotalSlack", "Type", "UniqueID", "WBS",
    },
    "Resource": {
        "Assignments", "Group", "ID", "Initials", "MaxUnits", "Name", "Type", "UniqueID",
    },
    "Assignment": {"ResourceUniqueID", "TaskUniqueID", "Units", "Work"},
    "Calendar": {"Exceptions", "Name", "WeekDays", "WorkWeeks"},
    "WeekDay": {"Shift1", "Shift2", "Shift3", "Shift4", "Shift5", "Working"},
    "WorkWeekDay": {"Shift1", "Shift2", "Shift3", "Shift4", "Shift5", "Working"},
    "Shift": {"Finish", "Start"},
    "Exception": {
        "DaysOfWeek", "Finish", "Month", "MonthDay", "MonthItem", "MonthPosition", "Name",
        "Occurrences", "Period", "Shift1", "Shift2", "Shift3", "Shift4", "Shift5", "Start",
        "Type",
    },
    "WorkWeek": {"Finish", "Name", "Start", "WeekDays"},
    "a collection": {"Count", "Item"},
}
"""Names on the Properties lists of Microsoft's pages, read 2026-12-23.

``learn.microsoft.com/office/vba/api/project.project``, ``.task``,
``.resource``, ``.assignment``, ``.calendar``, ``.calendars``, ``.weekday``,
``.workweekday``, ``.shift``, ``.exception`` and ``.workweek``; ``Count``
and ``Item`` of the other collections as ``READER-UNIT-DESIGN.md`` has them.
Not the whole of any list:
the names the reader or the doubles use. **Add one only after finding it on
its page**: a name Project does not have is answered with a default for
every file, and nothing else shows it. ``IsLevelOfEffort``,
``IsRollingWave`` and ``IsScheduleMargin`` are not on the ``Task`` page, and
``HoursPerDay`` is not on the ``Calendar`` page, nor ``Working`` on the
``Exception`` page.
"""


def _public(double: object) -> set[str]:
    return {name for name in dir(double) if not name.startswith("_")}


def test_the_doubles_have_no_member_that_project_lacks() -> None:
    doubles = {
        "Project": FakeProject(),
        "Task": FakeTask(unique_id=1),
        "Resource": FakeResource(unique_id=1),
        "Assignment": FakeAssignment(resource_unique_id=1, task_unique_id=1),
        "Calendar": FakeCalendar(),
        "WeekDay": FakeWeekDay(),
        "WorkWeekDay": FakeWeekDay(),
        "Shift": FakeShift(),
        "Exception": FakeException("x", DAY),
        "WorkWeek": FakeWorkWeek("w", DAY, DAY, fake_week()),
        "a collection": FakeCollection(),
    }
    assert doubles.keys() == DOCUMENTED.keys()
    invented = {kind: _public(double) - DOCUMENTED[kind] for kind, double in doubles.items()}
    assert not any(invented.values()), invented


def test_the_reader_asks_only_for_names_project_has() -> None:
    """Every name it asks of the open project and of anything under it.

    Whether or not the double could answer. What it asks of the
    ``Application`` is not covered here.
    """
    asked: dict[str, set[str]] = defaultdict(set)

    def noting(kind: str, double: type) -> type:
        class Noting(double):  # type: ignore[misc]
            def __getattribute__(self, name: str) -> Any:
                if not name.startswith("_"):
                    asked[kind].add(name)
                return super().__getattribute__(name)

        return Noting

    collection = noting("a collection", FakeCollection)
    assignment = noting("Assignment", FakeAssignment)(resource_unique_id=1, task_unique_id=1)
    task = noting("Task", FakeTask)(unique_id=1, assignments=collection([assignment]))

    def with_shifts(kind: str, made: Any) -> Any:
        made.__class__ = noting(kind, type(made))
        for number in range(1, 6):
            shift = vars(made)[f"Shift{number}"]
            shift.__class__ = noting("Shift", FakeShift)
        return made

    calendar = noting("Calendar", FakeCalendar)(
        week=collection([with_shifts("WeekDay", day) for day in fake_week()]),
        exceptions=collection(
            [with_shifts("Exception", FakeException("x", DAY, Type=n)) for n in range(1, 9)]
        ),
        work_weeks=collection(
            [
                noting("WorkWeek", FakeWorkWeek)(
                    "w",
                    DAY,
                    DAY,
                    collection([with_shifts("WorkWeekDay", day) for day in fake_week()]),
                )
            ]
        ),
    )
    project = noting("Project", FakeProject)(
        tasks=collection([task]),
        resources=collection([noting("Resource", FakeResource)(unique_id=1)]),
        calendars=collection([calendar]),
    )
    project.Calendar = calendar
    asked.clear()  # what building them asked
    with MPProjectParser(
        dispatch=lambda _prog_id: FakeMSProjectApp(project),
        co_initialize=lambda: None,
        co_uninitialize=lambda: None,
    ) as parser:
        schedule = parser.parse("Synthetic.mpp")
    assert (len(schedule.tasks), len(schedule.resources), len(schedule.assignments)) == (1, 1, 1)

    assert asked.keys() == DOCUMENTED.keys()
    invented = {kind: names - DOCUMENTED[kind] for kind, names in asked.items()}
    assert not any(invented.values()), invented
    # So that a name the note-taking missed does not pass for one not asked.
    assert len(asked["Task"]) == 37
    assert len(asked["Resource"]) == 8
    assert {"NumberOfTasks", "NumberOfResources"} <= asked["Project"]
    assert asked["Assignment"] == {"ResourceUniqueID", "Units", "Work"}
    for kind in ("Calendar", "WeekDay", "WorkWeekDay", "Shift", "Exception", "WorkWeek"):
        assert asked[kind] == DOCUMENTED[kind]


def test_a_collection_can_only_be_counted_and_asked_by_number() -> None:
    first, second = FakeTask(unique_id=1), FakeTask(unique_id=2)
    rows = FakeCollection([first, None, second])
    assert rows.Count == 3
    assert [rows.Item(i) for i in (1, 2, 3)] == [first, None, second]
    for index in (0, 4, -1):
        with pytest.raises(FakeComError):
            rows.Item(index)
    with pytest.raises(TypeError):
        iter(rows)  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        len(rows)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        rows[0]  # type: ignore[index]


@pytest.mark.parametrize("how", ["given", "assigned"])
def test_no_list_is_left_a_list(how: str) -> None:
    task, resource, calendar = FakeTask(unique_id=1), FakeResource(unique_id=1), FakeCalendar()
    assignment = FakeAssignment(resource_unique_id=1, task_unique_id=1)
    if how == "given":
        task = FakeTask(unique_id=1, assignments=[assignment])
        project = FakeProject(tasks=[task], resources=[resource], calendars=[calendar])
    else:
        project = FakeProject()
        project.Tasks, project.Resources = [task], [resource]
        project.BaseCalendars, task.Assignments = [calendar], [assignment]
        resource.Assignments = [assignment]
    for collection, item in (
        (project.Tasks, task),
        (project.Resources, resource),
        (project.BaseCalendars, calendar),
        (task.Assignments, assignment),
        (resource.Assignments, assignment),
    ):
        assert isinstance(collection, FakeCollection)
        assert (collection.Count, collection.Item(1)) == (1, item)


def test_projects_own_counts_leave_out_blank_rows_and_nothing_else() -> None:
    real, late, other = (FakeTask(unique_id=i) for i in (1, 2, 3))
    other.ExternalTask = True
    never = RowThatRaises()
    rows = [real, None, RowThatRaises(blank=True), RowThatRaises(late, times=1), never, other]
    project = FakeProject(tasks=rows, resources=[FakeResource(unique_id=1), None])
    assert (project.Tasks.Count, project.NumberOfTasks) == (6, 4)
    assert (project.Resources.Count, project.NumberOfResources) == (2, 1)
    assert FakeProject(tasks=rows, counts_external_tasks=False).NumberOfTasks == 3
    project.NumberOfTasks, project.NumberOfResources = 5, 2
    assert (project.NumberOfTasks, project.NumberOfResources) == (5, 2)
    assert project.Tasks.Count == 6


def test_a_row_raises_as_often_as_it_is_told_to() -> None:
    task = FakeTask(unique_id=1)
    rows = FakeCollection([RowThatRaises(task, times=2), RowThatRaises()])
    for _ in range(2):
        with pytest.raises(FakeComError):
            rows.Item(1)
    assert rows.Item(1) is rows.Item(1) is task
    for _ in range(5):
        with pytest.raises(FakeComError):
            rows.Item(2)


def test_a_resource_lists_the_assignments_its_projects_tasks_hold() -> None:
    held = [FakeAssignment(resource_unique_id=uid, task_unique_id=1) for uid in (1, 2, 1)]
    first, second, idle = (FakeResource(unique_id=uid) for uid in (1, 2, 3))
    late = FakeAssignment(resource_unique_id=2, task_unique_id=2)
    raising = [RowThatRaises(late, times=1), RowThatRaises(), None]
    without = FakeTask(unique_id=3)
    without.Assignments = None
    project = FakeProject(
        tasks=[
            FakeTask(unique_id=1, assignments=held),
            FakeTask(unique_id=2, assignments=raising),
            without,
            None,
            RowThatRaises(),
        ]
    )
    project.Resources = FakeCollection([first, second, idle, None])
    assert [first.Assignments.Item(i) for i in (1, 2)] == [held[0], held[2]]
    assert [second.Assignments.Item(i) for i in (1, 2)] == [held[1], late]
    assert (second.Assignments.Count, idle.Assignments.Count) == (2, 0)


def test_a_task_without_progress_has_no_stop_and_no_resume() -> None:
    task = FakeTask(unique_id=1)
    assert (task.Stop, task.Resume, task.ExternalTask) == ("NA", "NA", False)
