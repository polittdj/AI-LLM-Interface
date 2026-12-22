"""Automatic resource leveling may not move a task while a file is read.

On the workstation, 2026-12-22, the analyst had "Level automatically" on.
Opened by hand, Project asked and was told to stop. Opened by this tool,
with its questions hidden, it leveled: 127 of 2125 tasks came back on other
dates, and one with months of slack came back late.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from app.documents.schedule_text import schedule_sections
from app.engine import compute_cpm
from app.metrics.dashboard.real_metrics_builder import build_dashboard_metrics
from app.models import Schedule
from app.parsers.com_parser import MPProjectParser
from app.parsers.exceptions import LevelingError, MPOpenError
from tests.fixtures import FakeMSProjectApp, FakeProject, FakeTask

IN_THE_FILE = datetime(2031, 3, 3, 8)
LEVELED = datetime(2031, 4, 14, 15, 30)


class _Levels(FakeMSProjectApp):
    """Moves its task whenever a file is opened with leveling on."""

    def __init__(self, *, auto_level: bool = True) -> None:
        self.task = FakeTask(unique_id=7, task_id=1, finish=IN_THE_FILE, total_slack=480)
        super().__init__(FakeProject(tasks=[self.task]), auto_level=auto_level)

    def FileOpenEx(self, path: str, /, *args: object) -> bool:
        self._project.FullName = path
        opened = super().FileOpenEx(path, *args)
        if self.AutoLevel:
            self.task.Finish, self.task.TotalSlack = LEVELED, -9600
        return opened


def _read(app: FakeMSProjectApp) -> Schedule:
    with MPProjectParser(
        dispatch=lambda _prog_id: app,
        co_initialize=lambda: None,
        co_uninitialize=lambda: None,
        sweep=lambda: None,
    ) as parser:
        return parser.parse("C:/x/plan.mpp")


def test_the_dates_are_the_files_own_and_the_setting_is_put_back() -> None:
    app = _Levels()
    (task,) = _read(app).tasks
    assert task.finish is not None
    assert task.finish.replace(tzinfo=None) == IN_THE_FILE
    assert task.total_slack_minutes == 480
    assert app.AutoLevel is True
    log = [entry.split(":")[0] for entry in app.call_log if not entry.startswith("set:")]
    # Put back once the file is closed: with it open, that would level it.
    assert log == [
        "FileNew",
        "AutoLevel=False on blank",
        "FileOpenEx",
        "FileClose",
        "AutoLevel=True on blank",
        "Quit",
    ]
    assert "FileNew:SummaryInfo=False" in app.call_log, "a dialog on a hidden window"


def test_nothing_is_touched_when_the_setting_is_already_off() -> None:
    app = _Levels(auto_level=False)
    _read(app)
    assert not [e for e in app.call_log if e.startswith(("FileNew", "AutoLevel"))]
    assert app.quit_called


@pytest.mark.parametrize("how", ["refuses", "ignores", "will not say", "no new project"])
def test_a_file_is_not_opened_while_leveling_may_be_on(how: str) -> None:
    class Stubborn(_Levels):
        @property
        def AutoLevel(self) -> bool:
            if how == "will not say":
                raise OSError("RPC")
            return True

        @AutoLevel.setter
        def AutoLevel(self, value: bool) -> None:
            if how == "refuses":
                raise OSError("1100")

        def FileNew(self, SummaryInfo: bool = True, /) -> bool:
            if how == "no new project":
                raise OSError("1100")
            return super().FileNew(SummaryInfo)

    app = Stubborn()
    with pytest.raises(LevelingError, match="Leveling Options on the Resource tab"):
        _read(app)
    assert app.opened == []
    if how == "will not say":
        # Nothing to put back, so nothing may be changed.
        assert not [e for e in app.call_log if e.startswith("FileNew")]
    assert app.quit_called, "a hidden Project was left running"


def test_a_file_that_brings_leveling_with_it_is_not_read() -> None:
    """Microsoft documents the setting as the active project's."""

    class OwnSetting(_Levels):
        def FileOpenEx(self, path: str, /, *args: object) -> bool:
            opened = super().FileOpenEx(path, *args)
            self._auto_level = True
            return opened

    app = OwnSetting()
    with pytest.raises(LevelingError):
        _read(app)
    assert app.closed and app.quit_called


def test_the_setting_is_put_back_when_the_file_will_not_open() -> None:
    app = _Levels()
    app._file_open_should_raise = OSError("no")
    with pytest.raises(MPOpenError):
        _read(app)
    assert app.AutoLevel is True
    assert app.quit_called


def test_the_empty_project_is_not_taken_for_somebodys_file() -> None:
    """Project says it opened the file, and the empty one is still in front."""

    class DidNothing(_Levels):
        def FileOpenEx(self, path: str, /, *args: object) -> bool:
            return True

    app = DidNothing()
    with pytest.raises(MPOpenError):
        _read(app)
    assert app.quit_called


def test_somebody_elses_file_is_not_leveled_to_put_the_setting_back(caplog) -> None:
    class Interrupted(_Levels):
        def FileClose(self, Save: int = 2, /) -> None:
            super().FileClose(Save)
            theirs = FakeProject()
            theirs.FullName = "C:/theirs/plan2.mpp"
            self.ActiveProject = theirs

    app = Interrupted()
    with caplog.at_level("WARNING", logger="app.parsers.com_parser"):
        _read(app)
    assert not app.quit_called
    assert "AutoLevel=True on file" not in app.call_log
    assert ["may now be off" in r.getMessage() for r in caplog.records] == [True]


def test_a_setting_that_cannot_be_put_back_is_reported_and_project_still_quits(caplog) -> None:
    class Stuck(_Levels):
        def FileClose(self, Save: int = 2, /) -> None:
            super().FileClose(Save)
            self.ActiveProject = None

    app = Stuck()
    with caplog.at_level("WARNING", logger="app.parsers.com_parser"):
        _read(app)
    assert app.quit_called
    assert "may now be off" in caplog.text


def _with_delays() -> Schedule:
    tasks = [
        FakeTask(unique_id=uid, task_id=uid, summary=uid == 3, active=uid != 4)
        for uid in range(1, 6)
    ]
    for task in tasks[1:]:
        task.LevelingDelay = 480
    return _read(FakeMSProjectApp(FakeProject(tasks=tasks)))


def test_leveling_the_file_already_holds_is_said() -> None:
    schedule = _with_delays()
    assert schedule.tasks_delayed_by_leveling == [2, 5], "not the summary, not the inactive one"
    text = schedule_sections(schedule, reader="r")[0].text
    assert text.startswith("SCHEDULE SUMMARY")
    assert "Delayed by resource leveling stored in the file" in text
    assert ": 2. 2, 5" in text
    notices = build_dashboard_metrics(
        file_id="a" * 32,
        original_filename="x.mpp",
        schedule=schedule,
        cpm_result=compute_cpm(schedule),
    ).notices
    assert any("leveling stored in the file delays 2 task(s)" in n for n in notices)


def test_a_file_without_any_does_not_mention_it() -> None:
    schedule = _read(_Levels(auto_level=False))
    assert "leveling" not in schedule_sections(schedule, reader="r")[0].text
