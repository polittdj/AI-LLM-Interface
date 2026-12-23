"""``python -m app.parsers.check``, with Microsoft Project substituted.

Its output is pasted from a machine nobody here can reach, so two things
matter: it says which way of opening failed, and it names nothing.
"""

from __future__ import annotations

import pathlib
import time
from datetime import datetime

import pytest

from app.config import Config
from app.documents import scratch
from app.parsers import check, com_parser, msproject_session
from app.parsers.com_parser import OPEN_OPTIONS
from app.parsers.msproject_session import run_exclusively
from tests.fixtures import (
    FakeAssignment,
    FakeComError,
    FakeMSProjectApp,
    FakeProject,
    FakeResource,
    FakeTask,
    RowThatRaises,
)

FEWEST = {"ReadOnly": True, "openPool": 4}


class _App(FakeMSProjectApp):
    """Refuses any call in which one of ``refuses`` arrives."""

    Version = "16.0"
    Build = "16.0.1"

    def __init__(self, *refuses: str, task: str = "Mobilise") -> None:
        tasks = [FakeTask(unique_id=uid, task_id=uid, name=task) for uid in (1, 2)]
        tasks[1].Predecessors = r"1,C:\Other Folder\Pool.mpp\12"
        super().__init__(FakeProject(tasks=tasks))
        self._refuses = set(refuses)
        self.contents: list[bytes] = []

    def FileOpenEx(self, path: str, /, *args: object) -> bool:
        self.contents.append(pathlib.Path(path).read_bytes())
        self._project.FullName = path
        super().FileOpenEx(path, *args)
        if self._refuses & self.opened[-1][1].keys():
            self.ActiveProject = None
            said = rf"Cannot open '{path}' with C:\Other Folder\Pool.mpp"
            raise FakeComError(
                -2147352567, "Exception occurred.", (0, "Project", said, None, 0, -2146827284)
            )
        return True


@pytest.fixture()
def file(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setitem(run_exclusively.__kwdefaults__, "list_pids", frozenset)
    path = tmp_path / "Secret Folder" / "Classified widget.mpp"
    path.parent.mkdir()
    path.write_bytes(b"schedule")
    return path


def _run(app: FakeMSProjectApp, path: object, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: app)
    return check.main([str(path)])


def _attempts(app: FakeMSProjectApp) -> list[tuple[bool, dict[str, object]]]:
    """(was it the copy, with which options) for every open Project was asked for."""
    return [("uploads" in pathlib.Path(path).parts, options) for path, options in app.opened]


def _nothing_left(tmp_path: pathlib.Path) -> bool:
    """The lock of the process that reads is no file of the analyst's."""
    held = (tmp_path / "uploads").rglob("*")
    return {path.name for path in held if path.is_file()} <= {"owner.lock"}


def _names_nothing(shown: str) -> bool:
    return not [
        name
        for name in ("Classified", "widget", "Secret", "Other Folder", "Pool", "uploads", "Mob")
        if name in shown
    ]


def test_a_file_that_opens_is_read_and_counted(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    assert _run(app, f'"{file}"', monkeypatch) == 0
    shown = capsys.readouterr()
    assert "file of 8 bytes" in shown.out
    assert "OPENED, 2 rows, by Microsoft Project 16.0 build 16.0.1" in shown.out
    assert "2 tasks, 1 links, 0 resources, 0 inactive" in shown.out
    assert "1 tasks with a link left out" in shown.out
    # Once to open it, once to read it, both on a copy with the reader's options.
    assert _attempts(app) == [(True, OPEN_OPTIONS)] * 2
    assert app.contents == [b"schedule"] * 2
    assert not [path for path, _ in app.opened if "widget" in path]
    assert app.call_log.count("FileClose:Save=0") == app.call_log.count("Quit:SaveChanges=0") == 2
    assert _names_nothing(shown.out + shown.err)
    assert _nothing_left(tmp_path)


def _dated(*tasks: FakeTask) -> None:
    for task in tasks:
        task.EarlyStart = task.EarlyFinish = datetime(2026, 1, 9, 17)
        task.LateStart = task.LateFinish = datetime(2026, 1, 9, 17)


def test_it_says_where_the_time_went_and_how_far_the_two_calculations_agree(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    first, second = (app._project.Tasks.Item(i) for i in (1, 2))
    _dated(first, second)
    second.TotalSlack, second.Predecessors = 960, "1"
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "  resources: 0.0 s" in out
    assert "tasks and their assignments, quarter 4 of 4: 0.0 s" in out
    assert "about 0 kinds of thing" in out
    # Both have no length, so this tool finds no slack where Project has two days.
    assert "disagree on 1 of 2 unfinished tasks" in out
    assert "STOP COPYING" not in out
    assert "2026" not in out, "a date from the file is in the part meant for pasting"


def test_nothing_is_compared_when_part_of_the_network_is_missing(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    """A link this tool left out would show as Project being wrong."""
    app = _App()
    first, second = (app._project.Tasks.Item(i) for i in (1, 2))
    _dated(first, second)
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "not compared, because links were left out" in out
    assert "disagree on" not in out

    second.Predecessors, second.LateFinish = "1", None
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "1 unfinished tasks lack a date" in out
    assert "disagree on" not in out


def test_it_says_when_leveling_had_to_be_switched_off(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    app._project.Tasks.Item(2).LevelingDelay = 480
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "tasks delayed by leveling: 1" in out
    assert "leveling switched off" not in out
    app._auto_level = True
    assert _run(app, file, monkeypatch) == 0
    assert "build 16.0.1, automatic leveling switched off for the read (" in capsys.readouterr().out
    assert app.AutoLevel is True


def test_a_summary_row_is_not_a_disagreement(file: pathlib.Path, monkeypatch, capsys) -> None:
    """Longer than the work under it, it would move this tool's finish."""
    app = _App()
    work, summary = (app._project.Tasks.Item(i) for i in (1, 2))
    _dated(work)
    summary.Summary, summary.Duration, summary.Predecessors = True, 9600, ""
    assert _run(app, file, monkeypatch) == 0
    assert "disagree on 0 of 1 unfinished tasks" in capsys.readouterr().out


def test_the_ten_tasks_come_after_the_warning_and_only_when_asked_for(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    first = app._project.Tasks.Item(1)
    first.Start, first.Stop = datetime(2026, 3, 2, 8), datetime(2026, 3, 3, 17)
    # Every row counts, a summary row and an inactive one too.
    second = app._project.Tasks.Item(2)
    second.Summary, second.Active, second.Stop = True, False, datetime(2026, 3, 3, 17)
    monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: app)
    assert check.main(["--compare", str(file)]) == 0
    out = capsys.readouterr().out
    for_pasting, for_the_screen = out.split("STOP COPYING HERE")
    assert "READ in" in for_pasting and "2026" not in for_pasting
    assert "tasks with a Stop date: 2; with a Resume date: 0" in for_pasting
    assert "2026-03-03 17:00" in for_the_screen
    assert "Start:                  Mon 2026-03-02 08:00" in for_the_screen
    assert for_the_screen.count("UNIQUE ID ") == 2
    assert _names_nothing(out)


def test_the_read_is_shown_against_projects_own_counts(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    project = app._project
    first, second = (project.Tasks.Item(i) for i in (1, 2))
    second.Predecessors = "1"
    first.Assignments = [
        FakeAssignment(resource_unique_id=uid, task_unique_id=1) for uid in (5, 0)
    ]
    second.ID, first.Deadline = 3, "TBD"
    project.Tasks = [first, None, RowThatRaises(blank=True), second]
    project.Resources = [FakeResource(unique_id=5), None, None]
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert out[out.index("Read check") : out.index("Critical path")].splitlines() == [
        "Read check, against Microsoft Project's own counts:",
        "  task rows: 4 in the table before the read and 4 after; 2 gave a task, 1 were "
        "blank, 1 would not answer and are blank by Microsoft Project's count",
        "  tasks: 2 read; Microsoft Project counts 2",
        "  resource rows: 3 in the table before the read and 3 after; 1 gave a resource, "
        "2 were blank, 0 would not answer",
        "  resources: 1 read; Microsoft Project counts 1",
        "  resource assignments: the tasks that were read list 2; 2 were read, 1 of them "
        "name no resource; the resources list 1",
        "  calendars: 1 read with their hours, of the project's own and those that tasks "
        "name; 0 exceptions and 0 special work weeks, each as many as Microsoft Project lists",
        "  values: 0 that Microsoft Project would not give; 2 asked again after a refusal; "
        "1 answered and shown another way",
        "  links: 2 predecessor lists read; 1 links followed; 0 written in a form this "
        "tool does not follow",
        "  row numbers: 1 of 2 tasks carry the row number they were fetched at",
        "READ IN FULL for tasks, resources and resource assignments. 1 row(s) would not "
        "answer and are blank by Microsoft Project's own count.",
    ]
    assert _names_nothing(out)


def test_a_link_left_out_is_never_called_read_in_full(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    """The operator's words, 2026-12-23: never called plainly "read in full"."""
    app = _App()
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "1 written in a form this tool does not follow" in out
    assert (
        "READ IN FULL for tasks, resources and resource assignments. 1 link(s) are written "
        "in a form this tool does not follow; they are quoted in the text and not followed."
    ) in out
    assert "READ IN FULL:" not in out
    app._project.Tasks.Item(2).Predecessors = "1"
    assert _run(app, file, monkeypatch) == 0
    assert "READ IN FULL:" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("what", "said"),
    [
        ("one more in Project's count", "Every row of both tables was read, and Microsoft "
         "Project's own count is 3 tasks and 1 resources, which this tool cannot account for."),
        ("one more on the resources", "The resources list 1 assignment(s) more than the tasks do."),
        ("a project inserted", "2 project(s) are inserted in this file, and their own tasks are "
         "not read."),
    ],
)
def test_what_a_whole_read_does_not_settle_is_said_with_it(
    file: pathlib.Path, monkeypatch, capsys, what: str, said: str
) -> None:
    app = _App()
    project = app._project
    project.Tasks.Item(2).Predecessors = "1"
    resource = FakeResource(unique_id=5)
    project.Resources = [resource]
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "READ IN FULL: every task row" in out and said not in out
    if what == "one more in Project's count":
        project.NumberOfTasks = 3
    elif what == "one more on the resources":
        resource.Assignments = [FakeAssignment(resource_unique_id=5, task_unique_id=9)]
    else:
        project.Subprojects = [object(), object()]
    assert _run(app, file, monkeypatch) == 0
    out = capsys.readouterr().out
    assert f"READ IN FULL for tasks, resources and resource assignments. {said}\n" in out
    assert "READ IN FULL: every" not in out


def test_rows_for_other_projects_tasks_are_named_when_the_count_leaves_them_out(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    app._project.Tasks.Item(2).ExternalTask = True
    said = ", which leaves out the 1 row(s) that stand for tasks in other projects"
    assert _run(app, file, monkeypatch) == 0
    assert "Microsoft Project counts 2\n" in capsys.readouterr().out
    app._project.NumberOfTasks = 1
    assert _run(app, file, monkeypatch) == 0
    assert f"tasks: 2 read; Microsoft Project counts 1{said}\n" in capsys.readouterr().out


def test_a_read_that_is_not_whole_shows_the_figures_and_stops(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    app._project.Tasks = [None, *(app._project.Tasks.Item(i) for i in (1, 2))]
    app._project.NumberOfTasks = 3
    assert _run(app, file, monkeypatch) == 1
    shown = capsys.readouterr()
    why = (
        "Microsoft Project counts 3 tasks and 2 were read; 1 row(s) were blank and 0 would "
        "not answer"
    )
    assert "  tasks: 2 read; Microsoft Project counts 3\n" in shown.out
    assert "  links: 0 predecessor lists read; not reached links followed" in shown.out
    assert [line for line in shown.out.splitlines() if line][-2:] == [
        f"NOT READ IN FULL: {why}",
        f"STOPPED (IncompleteReadError): {why}",
    ]
    assert "READ in" not in shown.out and "\nREAD IN FULL" not in shown.out


def _withheld(app: FakeMSProjectApp, path: object, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: app)
    return check.main(["--withhold-a-row", str(path)])


def test_a_row_withheld_on_purpose_is_refused_with_both_figures(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    """The one way to see the rule at work on a real file and a real Project."""
    app = _App()
    app._project.Tasks = [None, app._project.Tasks.Item(1), app._project.Tasks.Item(2)]
    assert _withheld(app, file, monkeypatch) == 0
    shown = capsys.readouterr()
    lines = [line for line in shown.out.splitlines() if line]
    assert lines[-2:] == [
        "Proving the check: reading again with one task row withheld from the reader. This "
        "read must be refused.",
        "REFUSED, AS IT SHOULD BE: Microsoft Project counts 2 tasks and 1 were read; 2 row(s) "
        "were blank and 0 would not answer",
    ]
    # After the ordinary read, which is whole, and each in a Project of its own.
    assert shown.out.index("READ IN FULL") < shown.out.index("Proving the check")
    assert len(app.opened) == app.call_log.count("Quit:SaveChanges=0") == 3
    assert app.call_log.count("FileClose:Save=0") == 3
    assert _names_nothing(shown.out + shown.err)
    assert _nothing_left(tmp_path)

    assert _run(app, file, monkeypatch) == 0
    assert "Proving the check" not in capsys.readouterr().out
    assert len(app.opened) == 3 + 2


def test_the_ten_tasks_stay_below_the_line_that_ends_the_copying(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: _App())
    assert check.main(["--compare", "--withhold-a-row", str(file)]) == 0
    for_pasting, for_the_screen = capsys.readouterr().out.split("STOP COPYING HERE")
    assert "REFUSED, AS IT SHOULD BE" in for_pasting
    for theirs in ("UNIQUE ID ", "Usual week: Monday to Friday"):
        assert theirs in for_the_screen and theirs not in for_pasting


def test_a_check_that_misses_the_row_says_so_and_fails(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(com_parser, "shortfall", lambda _check: "")
    assert _withheld(_App(), file, monkeypatch) == 1
    out = capsys.readouterr().out
    assert "THE CHECK DID NOT CATCH A MISSING ROW. Paste all of this." in out
    assert "AS IT SHOULD BE" not in out


def test_a_refusal_for_another_reason_proves_nothing(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    first, second = (app._project.Tasks.Item(i) for i in (1, 2))

    class ThenRefuses(FakeTask):
        def __getattribute__(self, name: str) -> object:
            if name == "WBS" and len(app.opened) == 3:
                raise FakeComError(-2147352567, "Exception occurred.")
            return super().__getattribute__(name)

    second.__class__ = ThenRefuses
    monkeypatch.setattr(com_parser, "_AGAIN_SECONDS", 0.0)
    monkeypatch.setattr(com_parser, "shortfall", lambda _check: "")
    assert first.UniqueID == 1
    assert _withheld(app, file, monkeypatch) == 1
    out = capsys.readouterr().out
    assert "REFUSED, BUT NOT FOR THE MISSING ROW: Microsoft Project would not give" in out
    assert "AS IT SHOULD BE" not in out


def test_nothing_is_proven_on_a_file_that_is_refused_anyway(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    app._project.Tasks = [None, *(app._project.Tasks.Item(i) for i in (1, 2))]
    app._project.NumberOfTasks = 3
    assert _withheld(app, file, monkeypatch) == 1
    out = capsys.readouterr().out
    assert "NOT READ IN FULL" in out
    assert "Proving the check" not in out


def test_a_resources_side_that_was_not_given_is_said_so(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    resource = FakeResource(unique_id=5)
    app._project.Resources = [resource]
    assert _run(app, file, monkeypatch) == 0
    assert "name no resource; the resources list 0\n" in capsys.readouterr().out
    resource._assignments = object()
    assert _run(app, file, monkeypatch) == 0
    assert "; the resources did not all give theirs\n" in capsys.readouterr().out


def test_a_read_that_is_not_whole_leaves_nothing_behind(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App()
    app._project.Tasks = [None, *(app._project.Tasks.Item(i) for i in (1, 2))]
    app._project.NumberOfTasks = 3
    assert _run(app, file, monkeypatch) == 1
    shown = capsys.readouterr()
    assert _names_nothing(shown.out + shown.err)
    assert _nothing_left(tmp_path)


def test_the_whole_read_is_given_longer_than_the_tool_allows(
    file: pathlib.Path, monkeypatch
) -> None:
    """How long a large file takes is one of the things it is run to learn."""
    limits: list[float] = []
    real = com_parser.run_exclusively

    def noted(work: object, dispatch: object, *, timeout: float) -> object:
        limits.append(timeout)
        return real(work, dispatch, timeout=timeout)  # type: ignore[arg-type]

    monkeypatch.setattr(com_parser, "run_exclusively", noted)
    assert _run(_App(), file, monkeypatch) == 0
    com_parser.parse_mpp(file, strict_links=False)
    assert limits == [check._WHOLE_READ_SECONDS, check.PARSE_TIMEOUT_SECONDS]


def test_a_refusal_is_tried_two_more_ways_and_not_read(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App("DoNotLoadFromEnterprise")
    assert _run(app, file, monkeypatch) == 1
    shown = capsys.readouterr()
    lines = [line.split(" (")[0][:60] for line in shown.out.splitlines() if line[:2] == "- "]
    assert [line.split(": ")[1].split(",")[0] for line in lines] == [
        "NOT OPENED",
        "NOT OPENED",
        "OPENED",
    ]
    assert "(FakeComError 0x80020009 0x800A03EC)" in shown.out
    assert _attempts(app) == [(True, OPEN_OPTIONS), (False, OPEN_OPTIONS), (True, FEWEST)]
    assert "set:Visible=True" not in app.call_log[3:], "one way worked, so nothing is left to ask"
    assert _names_nothing(shown.out + shown.err)
    assert _nothing_left(tmp_path)


def test_every_attempt_says_not_to_ask_about_the_resource_pool(
    file: pathlib.Path, monkeypatch
) -> None:
    """Otherwise the question is asked where nobody can answer it."""
    app = _App("ReadOnly")
    _run(app, file, monkeypatch)
    assert len(app.opened) == 4
    assert {options.get("openPool") for _, options in app.opened} == {4}


def test_when_nothing_works_project_is_shown_so_that_it_can_say_why(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    app = _App("ReadOnly")
    assert _run(app, file, monkeypatch) == 1
    # The first three are the state a new Project is in.
    settings = [entry for entry in app.call_log if entry.startswith("set:")][3:]
    assert settings[-3:] == [
        "set:Visible=True",
        "set:DisplayAlerts=True",
        "set:AutomationSecurity=3",
    ], "macros stay off while the window is on"
    assert settings.count("set:Visible=True") == 1
    out = capsys.readouterr().out
    assert "cover any file, folder or person's name" in out
    assert out.index("cover any") < out.index("- a copy, with Project showing: NOT OPENED")


def test_a_wait_that_runs_out_does_not_stop_the_other_attempts(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    limits: list[float] = []

    def runs_out(_work: object, _dispatch: object, *, timeout: float) -> str:
        limits.append(timeout)
        raise check.ProjectTimeoutError("It did not finish.")

    monkeypatch.setattr(check, "run_exclusively", runs_out)
    assert _run(_App(), file, monkeypatch) == 1
    assert capsys.readouterr().out.count("NOT OPENED, It did not finish.") == 4
    assert limits[-1] > max(limits[:-1]), "a person needs longer than Project does"


def test_project_being_open_stops_it_at_once_in_plain_words(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    monkeypatch.setitem(run_exclusively.__kwdefaults__, "list_pids", lambda: frozenset({7}))
    app = _App()
    assert _run(app, file, monkeypatch) == 1
    out = capsys.readouterr().out
    assert out.count("Microsoft Project is open on this computer") == 1
    assert app.opened == []
    assert _nothing_left(tmp_path)


@pytest.mark.parametrize(
    "failure",
    [
        com_parser.CorruptScheduleError("Classified widget", reason="UID 1 holds a value"),
        PermissionError(13, "denied", "Secret Folder"),
        KeyboardInterrupt(),
    ],
)
def test_a_read_that_fails_after_the_file_opened_names_nothing(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys, failure: BaseException
) -> None:
    def fails(*_args: object, **_kwargs: object) -> None:
        raise failure

    monkeypatch.setattr(check, "parse_mpp", fails)
    assert _run(_App(), file, monkeypatch) == 1
    shown = capsys.readouterr()
    last = shown.out.splitlines()[-1]
    assert last in (
        "STOPPED (CorruptScheduleError): UID 1 holds a value",
        "FAILED (PermissionError 13).",
        "Stopped.",
    )
    assert _names_nothing(shown.out + shown.err)
    assert _nothing_left(tmp_path)


def test_the_path_is_asked_for_without_being_shown(
    file: pathlib.Path, monkeypatch, capsys
) -> None:
    """It would be the first line of what the operator pastes."""
    monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: _App())
    asked: list[str] = []

    def unseen(prompt: str) -> str:
        asked.append(prompt)
        return f'"{file}"'

    monkeypatch.setattr(check.getpass, "getpass", unseen)
    assert check.main([]) == 0
    assert "Nothing appears when you drop it" in asked[0]
    assert _names_nothing(capsys.readouterr().out)


def test_a_copy_project_still_holds_is_deleted_once_project_is_closed(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    """The process that remembers to retry ends seconds later."""
    held = {"by Project": True}
    real_unlink = pathlib.Path.unlink

    def unlink(self: pathlib.Path, missing_ok: bool = False) -> None:
        if held["by Project"]:
            raise PermissionError(32, "in use")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(scratch, "_PAUSE_SECONDS", 0)
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)
    monkeypatch.setattr("builtins.input", lambda _prompt: held.update({"by Project": False}))
    assert _run(_App(), file, monkeypatch) == 0
    assert _nothing_left(tmp_path)

    def gives_up(_prompt: str) -> str:
        raise KeyboardInterrupt

    for answer in (lambda _prompt: None, gives_up):
        held["by Project"] = True
        monkeypatch.setattr("builtins.input", answer)
        _run(_App(), file, monkeypatch)
        assert "A copy of the schedule could not be deleted" in capsys.readouterr().out

    def interrupted(_path: object) -> bool:
        raise KeyboardInterrupt

    with monkeypatch.context() as while_deleting:
        while_deleting.setattr(check, "discard", interrupted)
        _run(_App(), file, monkeypatch)
    assert "in the asas_uploads folder of your %TEMP% folder." in capsys.readouterr().out
    monkeypatch.setenv("UPLOAD_ROOT", str(tmp_path / "Secret Folder"))
    held["by Project"] = True
    _run(_App(), file, monkeypatch)
    out = capsys.readouterr().out
    assert "it is in the folder that UPLOAD_ROOT names." in out
    assert _names_nothing(out)
    held["by Project"] = False
    scratch.retry_left_behind()


@pytest.mark.parametrize("name", ["absent.mpp", "Secret Folder", "plan.xml", ""])
def test_something_that_is_not_a_schedule_starts_nothing(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, name: str
) -> None:
    (tmp_path / "plan.xml").write_bytes(b"<Project/>")
    app = _App()
    assert _run(app, tmp_path / name, monkeypatch) == 1
    assert app.opened == []
    assert _nothing_left(tmp_path)


def test_a_launch_that_fails_stops_the_check_and_is_not_tried_three_more_times(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    launches: list[str] = []

    def fails(prog_id: str) -> object:
        launches.append(prog_id)
        raise FakeComError(-2146959355, rf"Server execution failed for {file}")

    monkeypatch.setattr(com_parser, "_default_dispatch", fails)
    monkeypatch.setattr(msproject_session, "_silent_until", 0.0)
    assert check.main([str(file)]) == 1
    monkeypatch.setattr(msproject_session, "_silent_until", 0.0)
    out = capsys.readouterr().out
    assert len(launches) == 1
    assert "STOPPED (ProjectStartError): Windows could not start Microsoft Project" in out
    assert "(FakeComError 0x80080005, after 0 s)" in out
    assert "NOT OPENED" not in out
    assert _names_nothing(out)
    assert _nothing_left(tmp_path)


class _Windows:
    """The process table and the two questions, under the drill."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, ours: bool = True, seen: bool = False):
        self.running: set[int] = set()
        self.ended: list[int] = []
        self.events: list[str] = []
        self.user_control: bool = False
        self.stays = False
        windows = self

        class Project:
            """Referred to by nobody but the drill, so its release is seen."""

            @property
            def UserControl(self) -> bool:
                return windows.user_control

            def Quit(self, save: int, /) -> None:
                windows.events.append(f"quit {save}")
                windows.running.discard(100)

            def __del__(self) -> None:
                windows.events.append("released")

        def dispatch(_prog_id: str) -> Project:
            windows.running.add(100)
            return Project()

        def end(pid: int) -> None:
            windows.ended.append(pid)
            if not windows.stays:
                windows.running.discard(pid)

        monkeypatch.setattr(com_parser, "_default_dispatch", dispatch)
        monkeypatch.setattr(
            com_parser, "_default_co_uninitialize", lambda: windows.events.append("COM down")
        )
        monkeypatch.setattr(check, "running_project_pids", lambda: frozenset(windows.running))
        monkeypatch.setattr(check, "end_project_process", end)
        monkeypatch.setattr(check, "started_by_automation", lambda _pid: ours)
        monkeypatch.setattr(check, "shows_a_window", lambda _pid: seen)
        monkeypatch.setattr(check, "EXIT_WAIT_SECONDS", 0.02)
        monkeypatch.setitem(run_exclusively.__kwdefaults__, "exit_wait", 0.02)
        # Put back afterwards, or the next test's read is refused for ten seconds.
        monkeypatch.setattr(msproject_session, "_silent_until", 0.0)


@pytest.mark.parametrize(
    ("ours", "seen", "good"), [(True, False, True), (False, False, False), (True, True, False)]
)
def test_the_drill_ends_the_project_it_started_and_says_what_windows_answered(
    monkeypatch, capsys, ours: bool, seen: bool, good: bool
) -> None:
    """The real session, with Windows and Project substituted under it."""
    windows = _Windows(monkeypatch, ours=ours, seen=seen)
    assert check.main(["--drill"]) == (0 if good else 1)
    out = capsys.readouterr().out
    assert windows.ended == ([100] if good else [])
    # What the clean-up rightly left alone is not left behind by the drill.
    assert windows.events == [*([] if good else ["quit 0"]), "released", "COM down"]
    assert "Project processes before: 0" in out
    assert "Project processes after the start: 1" in out
    assert f"started for a program: {'yes' if ours else 'no'}" in out
    assert "Project processes now: 0" in out
    assert ("DRILL DONE: as expected." in out) is good
    assert ("DRILL NOT AS EXPECTED" in out) is not good


def test_the_drill_does_not_quit_a_project_a_person_is_using(monkeypatch, capsys) -> None:
    windows = _Windows(monkeypatch, ours=False)
    windows.user_control = True
    assert check.main(["--drill"]) == 1
    assert windows.ended == []
    assert windows.events == ["released", "COM down"]
    assert "Project processes now: 1" in capsys.readouterr().out


@pytest.mark.parametrize("wrong", ["it stayed", "another one is running afterwards"])
def test_the_drill_is_not_as_expected_while_a_project_is_running(
    monkeypatch, capsys, wrong: str
) -> None:
    windows = _Windows(monkeypatch)
    windows.stays = wrong == "it stayed"
    if not windows.stays:
        monkeypatch.setattr(
            com_parser, "_default_co_uninitialize", lambda: windows.running.add(7)
        )
    assert check.main(["--drill"]) == 1
    out = capsys.readouterr().out
    assert "Project processes now: 1" in out
    assert "DRILL NOT AS EXPECTED" in out


def test_the_drill_judges_each_process_by_itself(monkeypatch, capsys) -> None:
    """It gave a second process the first one's answers, and could end the analyst's.

    Theirs opens after ours has gone and before the worker has come back, and
    then the drill is interrupted, or time runs out.
    """
    windows = _Windows(monkeypatch)
    monkeypatch.setattr(check, "started_by_automation", lambda pid: pid == 100)
    monkeypatch.setattr(check, "shows_a_window", lambda pid: pid != 100)
    monkeypatch.setitem(run_exclusively.__kwdefaults__, "timeout", 0.1)

    def listing() -> frozenset[int]:
        if windows.ended and 7 not in windows.running:
            windows.running.add(7)
            time.sleep(0.4)
        return frozenset(windows.running)

    monkeypatch.setattr(check, "running_project_pids", listing)
    monkeypatch.setitem(run_exclusively.__kwdefaults__, "exit_wait", 2.0)
    check.main(["--drill"])
    assert windows.ended == [100]


def test_a_start_that_really_fails_is_not_called_a_drill_that_went_well(
    monkeypatch, capsys
) -> None:
    windows = _Windows(monkeypatch)

    def fails(_prog_id: str) -> object:
        windows.running.add(100)
        raise FakeComError(-2146959355, "Server execution failed")

    monkeypatch.setattr(com_parser, "_default_dispatch", fails)
    assert check.main(["--drill"]) == 1
    out = capsys.readouterr().out
    assert "THE START REALLY FAILED" in out and "0x80080005" in out
    assert "DRILL DONE" not in out


def test_the_drill_leaves_an_open_project_alone(monkeypatch, capsys) -> None:
    started: list[str] = []
    monkeypatch.setattr(com_parser, "_default_dispatch", started.append)
    monkeypatch.setattr(check, "running_project_pids", lambda: frozenset({7}))
    monkeypatch.setattr(
        check, "end_project_process", lambda _pid: pytest.fail("ended somebody's Project")
    )
    assert check.main(["--drill"]) == 1
    assert "STOPPED (ProjectBusyError): Microsoft Project is open" in capsys.readouterr().out
    assert started == []


def test_a_disk_error_names_no_folder(
    file: pathlib.Path, tmp_path: pathlib.Path, monkeypatch, capsys
) -> None:
    """What is printed gets pasted, and a path has the user's name in it."""
    (tmp_path / "Secret").write_text("")
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "Secret" / "uploads")
    assert _run(_App(), file, monkeypatch) == 1
    out = capsys.readouterr().out
    assert "FAILED (NotADirectoryError" in out
    assert _names_nothing(out)
