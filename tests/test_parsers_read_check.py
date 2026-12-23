"""A read is whole or it is refused, and it carries the figures that show which.

The operator's condition of 2026-12-22 is that every task row and every
resource assignment is read and none is skipped. So each case here is a way
of losing something, and in each the file must be refused, by a reason that
says what is missing. Where the assertion is that nothing was refused, the
same test shows the refusal it is the opposite of.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

import pytest

from app.parsers import _com_helpers, com_parser
from app.parsers.com_parser import MPProjectParser
from app.parsers.exceptions import CorruptScheduleError, IncompleteReadError
from tests.fixtures import (
    FakeAssignment,
    FakeCalendar,
    FakeCollection,
    FakeComError,
    FakeMSProjectApp,
    FakeProject,
    FakeResource,
    FakeTask,
    RowThatRaises,
)

GONE = -2147023174


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(com_parser, "_OWNER_SECONDS", 0.0)
    monkeypatch.setattr(com_parser, "_AGAIN_SECONDS", 0.0)


def _read(project: FakeProject, app: FakeMSProjectApp | None = None, *, strict: bool = False):
    with MPProjectParser(
        dispatch=lambda _prog_id: app or FakeMSProjectApp(project),
        co_initialize=lambda: None,
        co_uninitialize=lambda: None,
        strict_links=strict,
    ) as parser:
        return parser.parse("x.mpp")


def _refusal(project: FakeProject, *, strict: bool = False) -> IncompleteReadError:
    with pytest.raises(IncompleteReadError) as caught:
        _read(project, strict=strict)
    return caught.value


def _tasks(count: int, **each: Any) -> list[FakeTask]:
    return [FakeTask(unique_id=100 + i, task_id=i, **each) for i in range(1, count + 1)]


def _staffed() -> tuple[FakeProject, FakeTask, FakeResource, FakeAssignment]:
    """Two tasks, two resources and three assignments, all in order."""
    first, second = _tasks(2)
    crane, crew = (FakeResource(unique_id=uid, resource_id=uid) for uid in (1, 2))
    held = FakeAssignment(resource_unique_id=1, task_unique_id=101, units=0.5, work=480)
    first.Assignments = [held, FakeAssignment(resource_unique_id=2, task_unique_id=101)]
    second.Assignments = [FakeAssignment(resource_unique_id=2, task_unique_id=102)]
    return FakeProject(tasks=[first, second], resources=[crane, crew]), first, crane, held


def _without(double: Any, name: str) -> Any:
    """``double``, whose ``name`` raises from now on."""

    class Refuses(type(double)):  # type: ignore[misc]
        def __getattribute__(self, asked: str) -> Any:
            if asked == name:
                raise FakeComError(-2147352567, "Exception occurred.")
            return super().__getattribute__(asked)

    double.__class__ = Refuses
    return double


class _Answers:
    """A collection whose ``Count`` or ``Item`` changes from one ask to the next."""

    def __init__(self, counts: list[int], items: dict[int, list[Any]]) -> None:
        self._counts, self._items = counts, items

    @property
    def Count(self) -> int:
        return self._counts.pop(0) if len(self._counts) > 1 else self._counts[0]

    def Item(self, index: int, /) -> Any:
        answers = self._items[index]
        return answers.pop(0) if len(answers) > 1 else answers[0]


# ---------------------------------------------------------------------------
# A whole read
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("strict", [True, False])
def test_a_whole_read_carries_the_figures_it_was_held_to(strict: bool) -> None:
    project, first, *_ = _staffed()
    first.Assignments.Item(1).ResourceUniqueID = 2
    project.Tasks = [first, None, project.Tasks.Item(2)]
    project.Resources = [None, project.Resources.Item(1), project.Resources.Item(2)]
    project.Tasks.Item(3).ID = 3
    project.Tasks.Item(3).Predecessors = "1"
    schedule = _read(project, strict=strict)
    assert schedule.read_check.model_dump() == {
        "rows_before": 3,
        "rows_after": 3,
        "tasks": 2,
        "rows_blank": 1,
        "rows_unanswered": 0,
        "tasks_counted": 2,
        "external_tasks": 0,
        "rows_numbered_as_fetched": 2,
        "resource_rows_before": 3,
        "resource_rows_after": 3,
        "resources": 2,
        "resource_rows_blank": 1,
        "resource_rows_unanswered": 0,
        "resources_counted": 2,
        "assignments_listed": 3,
        "assignments_read": 3,
        "assignments_without_resource": 0,
        "assignments_on_resources": 3,
        "calendars": 1,
        "calendar_exceptions": 0,
        "work_weeks": 0,
        "asked_again": 0,
        "values_refused": 0,
        "values_shown_another_way": 0,
        "predecessor_lists": 2,
        "links_followed": 1,
        "links_not_followed": 0,
        "inserted_projects": 0,
    }
    assert schedule.reader_notes == []


def test_the_figures_are_of_this_file_and_not_of_the_one_before() -> None:
    app = FakeMSProjectApp(FakeProject(tasks=[*_tasks(2), None]))
    with MPProjectParser(
        dispatch=lambda _prog_id: app, co_initialize=lambda: None, co_uninitialize=lambda: None
    ) as parser:
        before = parser.parse("x.mpp").read_check
        app._project = FakeProject(tasks=_tasks(1))
        after = parser.parse("x.mpp").read_check
    assert (before.tasks, before.rows_blank) == (2, 1)
    assert (after.tasks, after.rows_blank, after.rows_before) == (1, 0, 1)


# ---------------------------------------------------------------------------
# Task rows
# ---------------------------------------------------------------------------


def test_a_blank_row_is_told_from_a_lost_one_by_projects_own_count() -> None:
    """Both are an answer of nothing. Before this, the lost one left no trace."""
    first, second = _tasks(2)
    honest = _read(FakeProject(tasks=[first, None, second])).read_check
    assert (honest.tasks, honest.rows_blank, honest.tasks_counted) == (2, 1, 2)

    lost = FakeProject(tasks=[first, None, second])
    lost.NumberOfTasks = 3
    refused = _refusal(lost)
    assert refused.reason == (
        "Microsoft Project counts 3 tasks and 2 were read; 1 row(s) were blank and "
        "0 would not answer"
    )
    assert (refused.read_check.tasks_counted, refused.read_check.tasks) == (3, 2)


def test_a_row_that_will_not_answer_is_blank_only_if_the_count_says_so() -> None:
    first = _tasks(1)[0]
    check = _read(FakeProject(tasks=[first, RowThatRaises(blank=True)])).read_check
    assert (check.tasks, check.rows_blank, check.rows_unanswered) == (1, 0, 1)

    refused = _refusal(FakeProject(tasks=[first, RowThatRaises()]))
    assert refused.reason == (
        "Microsoft Project counts 2 tasks and 1 were read; 0 row(s) were blank and "
        "1 would not answer"
    )


@pytest.mark.parametrize("times", [1, 2])
def test_a_row_that_answers_when_asked_again_is_read(times: int) -> None:
    first, second = _tasks(2)
    schedule = _read(FakeProject(tasks=[first, RowThatRaises(second, times=times)]))
    assert [task.unique_id for task in schedule.tasks] == [101, 102]
    assert schedule.read_check.asked_again == times


def test_a_row_is_not_asked_for_a_fourth_time() -> None:
    first, second = _tasks(2)
    project = FakeProject(tasks=[first, RowThatRaises(second, times=3)])
    assert "1 would not answer" in _refusal(project).reason


def test_more_tasks_than_project_counts_is_refused_too() -> None:
    project = FakeProject(tasks=[*_tasks(3), None])
    project.NumberOfTasks = 2
    assert _refusal(project).reason == (
        "3 tasks were read and Microsoft Project counts 2; this tool cannot account "
        "for the difference"
    )


@pytest.mark.parametrize("counted", [1, 4])
def test_a_table_whose_every_row_gave_one_is_whole_whatever_project_counts(counted: int) -> None:
    """Nothing can be missing from it, and what the count takes in is not documented.

    It may take in the project's own summary task, or leave out inactive ones.
    The file would have been refused with every row of it read.
    """
    project, *_ = _staffed()
    assert _read(project).read_check.counts_agree
    project.NumberOfTasks = project.NumberOfResources = counted
    schedule = _read(project)
    assert (len(schedule.tasks), len(schedule.resources)) == (2, 2)
    assert not schedule.read_check.counts_agree
    project.Tasks = [*(project.Tasks.Item(i) for i in (1, 2)), None]
    assert f"counts {counted}" in _refusal(project).reason


@pytest.mark.parametrize("counted", [True, False])
def test_a_row_for_another_projects_task_may_be_in_the_count_or_not(counted: bool) -> None:
    """Microsoft does not say which, so either is taken, and nothing between."""
    tasks = _tasks(3)
    tasks[1].ExternalTask = tasks[2].ExternalTask = True
    project = FakeProject(tasks=[*tasks, None], counts_external_tasks=counted)
    check = _read(project).read_check
    assert (check.tasks, check.external_tasks) == (3, 2)
    assert check.tasks_counted == (3 if counted else 1)
    project.NumberOfTasks = 2
    assert "cannot account for the difference" in _refusal(project).reason


@pytest.mark.parametrize("blank", [False, True])
def test_a_lost_row_is_not_hidden_by_a_row_for_another_projects_task(blank: bool) -> None:
    """The figures close by chance: the count leaves one row out, and one is lost.

    With ``blank`` nothing is lost, and the figures cannot show it. That whole
    read is refused as well, which is the price.
    """
    own, other = _tasks(2)
    other.ExternalTask = True
    project = FakeProject(
        tasks=[own, other, RowThatRaises(blank=blank)], counts_external_tasks=False
    )
    assert (project.NumberOfTasks, project.Tasks.Count) == (1 if blank else 2, 3)
    refused = _refusal(project)
    assert refused.reason == (
        "1 row(s) would not answer and 1 row(s) stand for tasks in other projects, so this "
        "tool cannot tell whether the rows that did not answer are blank"
    )


@pytest.mark.parametrize("what", ["nothing", "an error"])
def test_a_row_without_a_unique_id_is_named_and_refused(what: str) -> None:
    """It was left out in silence."""
    first, second = _tasks(2)
    project = FakeProject(tasks=[first, second])
    if what == "nothing":
        second.UniqueID = None
    else:
        _without(second, "UniqueID")
    assert _refusal(project).reason.startswith("the task on row 2 would not give its Unique ID")


def test_what_stands_where_a_unique_id_should_be_is_not_repeated() -> None:
    task = FakeTask(unique_id="Classified widget", task_id=1)  # type: ignore[arg-type]
    refused = _refusal(FakeProject(tasks=[task]))
    assert refused.reason == "the task on row 1 has a Unique ID that is not a number"


def test_a_task_with_no_name_and_no_duration_is_still_a_task() -> None:
    """It was taken for a leftover and dropped, with nothing said."""
    ghost, real = _tasks(2)
    ghost.Name = ghost.Duration = None
    schedule = _read(FakeProject(tasks=[ghost, real]))
    assert [(task.unique_id, task.name) for task in schedule.tasks] == [(101, ""), (102, "Task")]
    assert schedule.reader_notes == [
        "Duration is not a number and is shown as 0, for 1 task(s): UID 101"
    ]


@pytest.mark.parametrize(
    ("which", "said"), [("Tasks", "task table"), ("Resources", "resource table")]
)
@pytest.mark.parametrize("how", ["nothing", "an error"])
def test_a_table_project_will_not_give_is_not_an_empty_one(which: str, said: str, how: str) -> None:
    """The chat said that the file "opened, and contains no tasks"."""
    project = FakeProject(tasks=_tasks(1))
    if how == "nothing":
        setattr(project, which, None)
    else:
        _without(project, which)
    assert _refusal(project).reason.startswith(f"Microsoft Project would not give its {said}")


@pytest.mark.parametrize(
    ("prop", "said"),
    [("NumberOfTasks", "tasks it counts"), ("NumberOfResources", "resources it counts")],
)
def test_without_projects_own_count_nothing_can_be_shown(prop: str, said: str) -> None:
    project = _without(FakeProject(tasks=_tasks(1)), prop)
    reason = _refusal(project).reason
    assert reason == (
        f"Microsoft Project would not give the number of {said} (FakeComError 0x80020009)"
    )


@pytest.mark.parametrize("which", ["Tasks", "Resources"])
def test_a_table_that_changes_during_the_read_is_refused(which: str) -> None:
    task, resource = _tasks(1)[0], FakeResource(unique_id=1)
    project = FakeProject(tasks=[task], resources=[resource])
    project.NumberOfTasks = project.NumberOfResources = 1
    item = task if which == "Tasks" else resource
    setattr(project, which, _Answers([1, 2], {1: [item], 2: [None]}))
    table = "task" if which == "Tasks" else "resource"
    assert _refusal(project).reason == (
        f"the {table} table changed while it was being read: 1 rows before and 2 after"
    )


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------


def test_a_resource_row_that_never_answers_is_refused_and_not_left_out() -> None:
    project, *_ = _staffed()
    rows = [project.Resources.Item(1), project.Resources.Item(2)]
    project.Resources = [*rows, RowThatRaises(blank=True)]
    assert _read(project).read_check.resource_rows_unanswered == 1
    project.Resources = [*rows, RowThatRaises()]
    assert _refusal(project).reason == (
        "Microsoft Project counts 3 resources and 2 were read; 0 row(s) were blank and "
        "1 would not answer"
    )
    project.Resources = [*rows, None]
    project.NumberOfResources = 1
    assert _refusal(project).reason == (
        "2 resources were read and Microsoft Project counts 1; this tool cannot account "
        "for the difference"
    )


def test_a_resource_without_a_unique_id_is_refused() -> None:
    ghost = FakeResource(unique_id=1)
    ghost.UniqueID = None
    project = FakeProject(tasks=_tasks(1), resources=[None, ghost])
    assert _refusal(project).reason.startswith("the resource on row 2 would not give its Unique ID")


def test_max_units_is_asked_of_people_and_not_of_materials() -> None:
    """Microsoft: it "does not return any meaningful information" for a material."""
    crew = FakeResource(unique_id=1, max_units=3.0)
    steel = _without(FakeResource(unique_id=2, resource_type=1), "MaxUnits")
    schedule = _read(FakeProject(tasks=_tasks(1), resources=[crew, steel]))
    assert [r.max_units for r in schedule.resources] == [3.0, 1.0]
    _without(crew, "MaxUnits")
    assert "MaxUnits for 1 resource(s)" in _refusal(
        FakeProject(tasks=_tasks(1), resources=[crew, steel])
    ).reason


# ---------------------------------------------------------------------------
# Resource assignments
# ---------------------------------------------------------------------------


def test_an_assignment_that_answers_the_second_time_is_read() -> None:
    project, first, _, held = _staffed()
    first.Assignments = [RowThatRaises(held, times=2), first.Assignments.Item(2)]
    schedule = _read(project)
    assert len(schedule.assignments) == 3
    assert schedule.read_check.asked_again == 2


@pytest.mark.parametrize(
    ("item", "said"), [(RowThatRaises(), "would not answer"), (None, "gave nothing")]
)
def test_an_assignment_that_is_not_there_refuses_the_file(item: Any, said: str) -> None:
    """The first left a note and the second left nothing at all."""
    project, first, _, held = _staffed()
    first.Assignments = [held, item]
    reason = _refusal(project).reason
    assert reason.startswith(f"resource assignment 2 of 2 on UID 101 {said}")


@pytest.mark.parametrize("nobody", [0, -65535, None])
def test_an_assignment_that_names_no_resource_is_read_and_said_so(nobody: int | None) -> None:
    project, first, _, held = _staffed()
    held.ResourceUniqueID = nobody
    schedule = _read(project)
    check = schedule.read_check
    assert (check.assignments_listed, check.assignments_read) == (3, 3)
    assert check.assignments_without_resource == 1
    assert len(schedule.assignments) == 2
    assert schedule.reader_notes == [
        "It names no resource and is not listed, for 1 resource assignment(s): on task UID 101"
    ]


def test_an_assignment_that_will_not_say_whose_it_is_refuses_the_file() -> None:
    """It was taken for one that names no resource."""
    project, _, _, held = _staffed()
    _without(held, "ResourceUniqueID")
    project.Resources.Item(1).Assignments = project.Resources.Item(2).Assignments = []
    assert "ResourceUniqueID for 1 resource assignment(s)" in _refusal(project).reason


@pytest.mark.parametrize("resources", [True, False])
def test_an_assignment_to_a_resource_that_is_not_in_the_list_is_refused(resources: bool) -> None:
    """With an empty resource list it was accepted."""
    project, first, _, held = _staffed()
    held.ResourceUniqueID = 77
    if not resources:
        first.Assignments = [held]
        project.Tasks.Item(2).Assignments = []
        project.Resources = []
    assert _refusal(project).reason == (
        "a resource assignment on UID 101 names a resource that is not in the resource list"
    )


@pytest.mark.parametrize("given", [None, "an error"])
def test_a_task_that_will_not_give_its_assignments_has_not_got_none(given: str | None) -> None:
    project, first, *_ = _staffed()
    if given is None:
        first.Assignments = None
    else:
        _without(first, "Assignments")
        project.Resources.Item(1).Assignments = project.Resources.Item(2).Assignments = []
    assert "Assignments for 1 task(s)" in _refusal(project).reason


def test_the_resources_side_is_reported_and_decides_nothing() -> None:
    project, _, crane, _ = _staffed()
    assert _read(project).read_check.assignments_on_resources == 3
    crane.Assignments = []
    assert _read(project).read_check.assignments_on_resources == 2


@pytest.mark.parametrize("which", [1, 2])
@pytest.mark.parametrize("prop", ["Assignments", "Count"])
def test_a_cross_check_that_is_refused_costs_the_figure_and_not_the_file(
    prop: str, which: int
) -> None:
    """It decides nothing, so it may not decide that."""
    project, *_ = _staffed()
    resource = project.Resources.Item(which)
    if prop == "Assignments":
        _without(resource, "Assignments")
    else:
        resource._assignments = object()
    schedule = _read(project)
    check = schedule.read_check
    assert check.assignments_on_resources is None
    assert (check.assignments_read, check.values_refused, check.asked_again) == (3, 0, 0)
    assert schedule.reader_notes == []


def test_everything_is_fetched_once() -> None:
    """Two walks over one table can disagree, and the second is a sixth of the calls."""
    fetched: Counter[str] = Counter()
    project, *_ = _staffed()

    class Counted(FakeCollection):
        def __init__(self, name: str, items: list[Any]) -> None:
            super().__init__(items)
            self._name = name

        def Item(self, index: int, /) -> Any:
            fetched[f"{self._name} {index}"] += 1
            return super().Item(index)

    class Once(FakeTask):
        def __getattribute__(self, name: str) -> Any:
            if not name.startswith("_"):
                fetched[f"{object.__getattribute__(self, 'UniqueID')}.{name}"] += 1
            return super().__getattribute__(name)

    tasks = [project.Tasks.Item(i) for i in (1, 2)]
    for task in tasks:
        held = task.Assignments
        task.Assignments = Counted(
            f"assignment on {task.UniqueID}", [held.Item(i) for i in range(1, held.Count + 1)]
        )
        task.__class__ = Once
    resources = [project.Resources.Item(i) for i in (1, 2)]
    for resource in resources:
        resource.Assignments = []
    project.Tasks = Counted("row", tasks)
    project.Resources = Counted("resource", resources)
    project.NumberOfTasks = project.NumberOfResources = 2
    fetched.clear()  # what building it asked
    schedule = _read(project)
    assert len(schedule.assignments) == schedule.read_check.assignments_read == 3
    assert {"row 1", "row 2", "resource 2", "assignment on 101 2"} <= fetched.keys()
    assert {"101.Assignments", "102.UniqueID", "101.Name"} <= fetched.keys()
    assert {name for name, times in fetched.items() if times > 1} == set()


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

TASK_VALUES = (
    "Active ActualDuration ActualFinish ActualStart BaselineDuration BaselineFinish "
    "BaselineStart Calendar ConstraintDate ConstraintType Critical Deadline Duration "
    "EarlyFinish EarlyStart ExternalTask Finish FreeSlack ID LateFinish LateStart "
    "LevelingDelay Milestone Name OutlineLevel PercentComplete Predecessors "
    "RemainingDuration Resume Start Stop Summary TotalSlack Type WBS"
).split()


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize("prop", TASK_VALUES)
def test_a_task_value_project_will_not_give_refuses_the_file(prop: str, strict: bool) -> None:
    project = FakeProject(tasks=_tasks(2))
    assert len(_read(project, strict=strict).tasks) == 2
    _without(project.Tasks.Item(2), prop)
    refused = _refusal(project, strict=strict)
    assert refused.reason == (
        f"Microsoft Project would not give 1 kind(s) of value: {prop} for 1 task(s) "
        f"(FakeComError 0x80020009)"
    )
    assert refused.read_check.values_refused == 1


@pytest.mark.parametrize(
    ("holder", "prop", "said"),
    [
        *(("project", p, f"{p} for the project") for p in (
            "HoursPerDay", "HoursPerWeek", "Calendar", "Name", "StatusDate", "ProjectStart",
            "ProjectFinish", "BaseCalendars",
        )),
        *(("resource", p, f"{p} for 1 resource(s)") for p in (
            "ID", "Name", "Type", "Initials", "Group", "MaxUnits",
        )),
        *(("assignment", p, f"{p} for 1 resource assignment(s)") for p in ("Units", "Work")),
        ("calendar", "Name", "Name for 1 base calendar(s)"),
    ],
)
def test_no_other_value_is_replaced_in_silence(holder: str, prop: str, said: str) -> None:
    """Units came back as 1, work as 0 and the status date as not set."""
    project, _, resource, assignment = _staffed()
    calendar = FakeCalendar(name="Nights")
    project.BaseCalendars = [FakeCalendar(), calendar]
    assert _read(project).reader_notes == []
    _without(
        {
            "project": project,
            "resource": resource,
            "assignment": assignment,
            "calendar": calendar,
        }[holder],
        prop,
    )
    assert _refusal(project).reason == (
        f"Microsoft Project would not give 1 kind(s) of value: {said} (FakeComError 0x80020009)"
    )


def test_a_value_that_comes_back_as_a_method_was_refused() -> None:
    """pywin32's answer, without type information, for five of Project's numbers.

    ``win32com/client/dynamic.py`` takes them to mean that the property is a
    method. It was noted as "not a number" and handed over as 0.
    """
    project = FakeProject(tasks=_tasks(2))
    assert len(_read(project).tasks) == 2
    project.Tasks.Item(2).TotalSlack = _tasks.__get__(1)  # a bound method
    assert _refusal(project).reason == (
        "Microsoft Project would not give 1 kind(s) of value: TotalSlack for 1 task(s) "
        "(AttributeError)"
    )


def test_a_refusal_does_not_hide_the_values_refused_before_it() -> None:
    """Each would cost another run on the only machine that has Project."""
    first, second = _tasks(2)
    _without(first, "Stop")
    project = FakeProject(tasks=[first, None, second])
    project.NumberOfTasks = 3
    reason = _refusal(project).reason
    assert reason.startswith("Microsoft Project counts 3 tasks and 2 were read;")
    assert "; Microsoft Project would not give 1 kind(s) of value: Stop for 1 task(s)" in reason
    project = FakeProject(tasks=[first, second])
    second.UniqueID = None
    reason = _refusal(project).reason
    assert reason.startswith("the task on row 2 would not give its Unique ID; ")
    assert "Stop for 1 task(s)" in reason


def test_a_busy_project_that_cannot_say_so_is_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """An object wrapped while Project is busy has lost the number for it.

    It says ``AttributeError``. The application's own object has the number.
    """
    monkeypatch.setattr(_com_helpers, "_BUSY_PAUSE_SECONDS", 0.0)

    class Busy(FakeMSProjectApp):
        left = 0

        def __getattribute__(self, name: str) -> Any:
            if name == "AutomationSecurity" and Busy.left:
                Busy.left -= 1
                raise FakeComError(-2147418111, "busy")
            return super().__getattribute__(name)

    class Wrapped(FakeTask):
        asked = 0

        def __getattribute__(self, name: str) -> Any:
            if name == "TotalSlack":
                Wrapped.asked += 1
                if Wrapped.asked == 1:
                    Busy.left = 30
                if Busy.left:
                    raise AttributeError(name)
            return super().__getattribute__(name)

    project = FakeProject(tasks=[Wrapped(unique_id=1, task_id=1, total_slack=480)])
    schedule = _read(project, Busy(project))
    assert schedule.tasks[0].total_slack_minutes == 480
    assert (Wrapped.asked, Busy.left) == (3, 0)


def test_the_name_of_the_projects_calendar_is_not_called_the_projects_name() -> None:
    project = FakeProject(tasks=_tasks(1))
    _without(project.Calendar, "Name")
    assert "Name for the project's calendar (" in _refusal(project).reason


def test_work_is_asked_of_people_and_not_of_a_cost() -> None:
    """Project can answer an empty text there, and the text prints hours for people only."""
    project, _, resource, assignment = _staffed()
    assignment.Work = ""
    assert "Work is not a number" in _read(project).reader_notes[0]
    resource.Type = 2
    schedule = _read(project)
    assert schedule.reader_notes == []
    assert schedule.assignments[0].work_minutes == 0


def test_a_project_inserted_in_this_one_is_named_as_not_read() -> None:
    """Its tasks show in Project's window and are in no table this tool reads."""
    project = FakeProject(tasks=_tasks(1))
    assert _read(project).read_check.inserted_projects == 0
    project.Subprojects = [object(), object()]
    schedule = _read(project)
    said = "2 project(s) are inserted in this file, and their own tasks are not read"
    assert schedule.reader_notes == schedule.reader_summary == [said]
    assert schedule.read_check.inserted_projects == 2
    _without(project, "Subprojects")
    schedule = _read(project)
    assert (schedule.read_check.inserted_projects, schedule.reader_notes) == (None, [])


def test_one_refusal_names_every_value_and_how_many_of_each() -> None:
    """So that one run on the workstation shows all of them."""
    project = FakeProject(tasks=_tasks(5))
    for i in (1, 2, 3):
        _without(project.Tasks.Item(i), "Stop")
    _without(project.Tasks.Item(5), "WBS")
    _without(project, "StatusDate")
    refused = _refusal(project)
    assert refused.reason.startswith("Microsoft Project would not give 3 kind(s) of value: ")
    for said in ("Stop for 3 task(s)", "WBS for 1 task(s)", "StatusDate for the project"):
        assert said in refused.reason
    assert refused.read_check.values_refused == 5


@pytest.mark.parametrize(
    ("prop", "answer", "field", "shown", "said"),
    [
        ("Start", "TBD", "start", None, "Start is not a date this tool can read"),
        ("Deadline", 45000.5, "deadline", None, "Deadline is not a date this tool can read"),
        ("Finish", datetime(1984, 1, 1), "finish", None, "Finish is a date that stands for none"),
        ("ActualDuration", "n/a", "actual_duration_minutes", 0, "ActualDuration is not a number"),
        ("BaselineDuration", None, "baseline_duration_minutes", 0, "BaselineDuration is not a"),
        ("ActualDuration", float("nan"), "actual_duration_minutes", 0, "ActualDuration is not a"),
        ("Duration", -480, "duration_minutes", 0, "Duration is negative and is shown as 0"),
        ("PercentComplete", 130, "percent_complete", 100, "PercentComplete is outside 0 to 100"),
        ("PercentComplete", None, "percent_complete", 0, "PercentComplete is blank"),
        ("OutlineLevel", None, "outline_level", 0, "OutlineLevel is blank"),
        ("ConstraintType", 99, "constraint_date", None, "ConstraintType is not one this tool"),
        ("ConstraintDate", datetime(2026, 1, 5), "constraint_date", None, "ConstraintDate is on"),
        ("Type", 7, "task_type", 0, "Type is not one this tool knows"),
        ("Summary", "perhaps", "is_summary", False, "Summary is neither yes nor no"),
        ("Active", None, "is_active", True, "Active is neither yes nor no"),
    ],
)
def test_an_answer_that_is_shown_another_way_is_noted_and_counted(
    prop: str, answer: Any, field: str, shown: Any, said: str
) -> None:
    project = FakeProject(tasks=_tasks(1))
    whole = _read(project)
    assert (whole.reader_notes, whole.read_check.values_shown_another_way) == ([], 0)
    setattr(project.Tasks.Item(1), prop, answer)
    schedule = _read(project)
    assert getattr(schedule.tasks[0], field) == shown
    (note,) = schedule.reader_notes
    assert note.startswith(said) and note.endswith("for 1 task(s): UID 101")
    assert schedule.read_check.values_shown_another_way == 1


@pytest.mark.parametrize("prop", ["Duration", "TotalSlack"])
def test_a_number_given_as_text_is_the_number(prop: str) -> None:
    """The note said "shown as 0" and the number was shown."""
    project = FakeProject(tasks=_tasks(1, duration=60, total_slack=60))
    setattr(project.Tasks.Item(1), prop, "480")
    schedule = _read(project)
    task = schedule.tasks[0]
    assert 480 in (task.duration_minutes, task.total_slack_minutes)
    assert schedule.reader_notes == []


def test_the_projects_and_the_resources_values_are_noted_too() -> None:
    project, _, resource, assignment = _staffed()
    project.HoursPerDay, project.HoursPerWeek = 0, "forty"
    resource.Type = 9
    assignment.Units, assignment.Work = "half", -5
    project.BaseCalendars = []
    schedule = _read(project)
    assert schedule.project_calendar_hours_per_day == 8.0
    assert schedule.calendars[0].minutes_per_week == 2400
    assert (schedule.assignments[0].units, schedule.assignments[0].work_minutes) == (None, 0)
    assert schedule.read_check.values_shown_another_way == 6
    notes = " / ".join(schedule.reader_notes)
    for said in (
        "HoursPerDay is not above zero and is shown as 8, for the project",
        "HoursPerWeek is not a number and is shown as 40, for the project",
        "BaseCalendars is empty and is shown as the project's own calendar, for the project",
        "Type is not one this tool knows and is shown as work, for 1 resource(s): Unique ID 1",
        "Units is not a number and is left out, for 1 resource assignment(s): on task UID 101",
        "Work is negative and is shown as 0, for 1 resource assignment(s): on task UID 101",
    ):
        assert said in notes


def test_a_cost_has_no_units_and_that_is_no_news() -> None:
    """Project answers a blank for them, as it does for the work. Eleven of a real
    file, all of one cost resource, were reported as "shown as 1", and nothing
    showed them (workstation, 2026-12-23)."""
    project, _, resource, assignment = _staffed()
    resource.Type = 2
    assignment.Units = assignment.Work = ""
    schedule = _read(project)
    read = schedule.assignments[0]
    assert (read.units, read.work_minutes) == (None, 0)
    assert schedule.read_check.values_shown_another_way == 0
    assert schedule.reader_notes == []


def test_a_cost_that_does_answer_units_is_not_passed_over() -> None:
    """The blank was seen in one file. Whatever else comes is kept, or told."""
    project, _, resource, assignment = _staffed()
    resource.Type, assignment.Units = 2, 0.5
    schedule = _read(project)
    assert (schedule.assignments[0].units, schedule.reader_notes) == (0.5, [])
    assignment.Units = "half"
    schedule = _read(project)
    assert schedule.assignments[0].units is None
    assert "Units is not a number and is left out" in schedule.reader_notes[0]


def test_a_material_without_units_is_still_told() -> None:
    project, _, resource, assignment = _staffed()
    resource.Type, assignment.Units = 1, ""
    schedule = _read(project)
    assert schedule.assignments[0].units is None
    assert "Units is not a number and is left out" in schedule.reader_notes[0]


def test_a_zero_project_gave_stays_a_zero() -> None:
    """Both were turned into one."""
    project, _, resource, assignment = _staffed()
    assignment.Units = resource.MaxUnits = 0
    schedule = _read(project)
    assert schedule.assignments[0].units == schedule.resources[0].max_units == 0
    assert schedule.reader_notes == []


@pytest.mark.parametrize("prop", ["StatusDate", "ProjectStart", "ProjectFinish"])
def test_a_project_date_that_cannot_be_read_is_not_said_to_be_unset(prop: str) -> None:
    """The model would be told that the file has no status date."""
    project = FakeProject(tasks=_tasks(1))
    for unset in (None, "NA", ""):
        setattr(project, prop, unset)
        assert _read(project).reader_notes == []
    setattr(project, prop, "Thu 3/5/26")
    with pytest.raises(CorruptScheduleError) as caught:
        _read(project)
    assert caught.value.reason == f"the project's {prop} is not a date this tool can read"


def test_dates_that_cannot_be_read_do_not_leave_the_slack_as_projects_own() -> None:
    project = FakeProject(tasks=_tasks(1))
    assert _read(project).slack_is_from_project
    project.Tasks.Item(1).LateFinish = "TBD"
    assert not _read(project).slack_is_from_project


def test_a_base_calendar_that_is_not_there_refuses_the_file() -> None:
    project = FakeProject(tasks=_tasks(1), calendars=[FakeCalendar(), FakeCalendar()])
    assert len(_read(project).calendars) == 2
    for lost in (None, RowThatRaises()):
        project.BaseCalendars = [FakeCalendar(), lost]  # type: ignore[list-item]
        assert _refusal(project).reason.startswith("base calendar 2 of 2 ")


# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------


def test_a_link_that_cannot_be_followed_is_counted_and_quoted_and_the_file_read() -> None:
    """The operator, 2026-12-23: "Read it, name the link"."""
    first, second = _tasks(2)
    second.Predecessors = r"1,C:\other\master.mpp\12,1FS+50%"
    schedule = _read(FakeProject(tasks=[first, second]))
    check = schedule.read_check
    assert (check.predecessor_lists, check.links_followed, check.links_not_followed) == (2, 1, 2)
    assert r"C:\other\master.mpp\12" in schedule.reader_notes[0]
    assert "1FS+50%" in schedule.reader_notes[1]


@pytest.mark.parametrize("strict", [False, True])
def test_a_link_to_an_id_two_tasks_gave_is_not_followed_to_either(strict: bool) -> None:
    """It went to the later of the two, and nothing said so."""
    first, second, third = _tasks(3)
    third.Predecessors = "1"
    project = FakeProject(tasks=[first, second, third])
    assert [r.predecessor_unique_id for r in _read(project).relations] == [101]
    second.ID = 1
    if strict:
        with pytest.raises(CorruptScheduleError, match="no matching task"):
            _read(project, strict=True)
        return
    schedule = _read(project)
    assert schedule.relations == []
    assert schedule.read_check.links_not_followed == 1


# ---------------------------------------------------------------------------
# How often it asks
# ---------------------------------------------------------------------------


class _Tally:
    """Counts what is asked for, and refuses what it is told to."""

    def __init__(self, refuse: str, number: int = -2147352567) -> None:
        self.asked: Counter[str] = Counter()
        self.refuse, self.number = refuse, number

    def task(self, uid: int) -> FakeTask:
        tally = self

        class Counted(FakeTask):
            def __getattribute__(self, name: str) -> Any:
                if not name.startswith("_"):
                    tally.asked[name] += 1
                    if name == tally.refuse:
                        raise FakeComError(tally.number, "refused")
                return super().__getattribute__(name)

        return Counted(unique_id=uid, task_id=uid)


def test_a_value_refused_on_every_task_is_asked_again_on_three_only() -> None:
    """Half a second a task would be twenty minutes on a file of 2,400."""
    tally = _Tally("Stop")
    refused = _refusal(FakeProject(tasks=[tally.task(uid) for uid in range(1, 51)]))
    assert "Stop for 50 task(s)" in refused.reason
    assert tally.asked["Stop"] == 3 * 3 + 47
    assert tally.asked["Resume"] == 50


def test_rows_that_do_not_answer_are_asked_again_ten_times_only() -> None:
    asked: Counter[int] = Counter()

    class Rows(FakeCollection):
        def Item(self, index: int, /) -> Any:
            asked[index] += 1
            return super().Item(index)

    rows = Rows([*_tasks(1), *(RowThatRaises(blank=True) for _ in range(12))])
    assert _read(FakeProject(tasks=rows)).read_check.rows_unanswered == 12
    assert [asked[i] for i in range(2, 14)] == [3] * 10 + [1] * 2


def test_an_error_that_says_project_is_gone_is_not_asked_again() -> None:
    tally = _Tally("Stop", GONE)
    _refusal(FakeProject(tasks=[tally.task(1)]))
    assert tally.asked["Stop"] == 1


def test_a_project_that_dies_ends_the_read_there_and_not_a_hundred_thousand_rows_on() -> None:
    class Mortal(FakeMSProjectApp):
        dead = False

        def __getattribute__(self, name: str) -> Any:
            if name in ("AutomationSecurity", "UserControl", "ActiveProject", "AutoLevel"):
                if object.__getattribute__(self, "dead"):
                    raise FakeComError(GONE, "The RPC server is unavailable.")
            return super().__getattribute__(name)

    app = Mortal()
    asked: list[int] = []

    class Rows:
        Count = 100_000

        def Item(self, index: int, /) -> FakeTask:
            asked.append(index)
            app.dead = app.dead or index >= 40
            if app.dead:
                raise FakeComError(-2147352567, "Exception occurred.")
            return FakeTask(unique_id=index, task_id=index)

    app._project.Tasks = Rows()
    with pytest.raises(IncompleteReadError) as caught:
        _read(app._project, app)
    assert caught.value.reason == "Project stopped answering part way through the read"
    # The question that tells comes before the last try.
    assert asked == [*range(1, 40), 40, 40]
    assert caught.value.read_check.tasks == 39
