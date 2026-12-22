"""The session rules that keep a read away from the analyst's own Project.

Microsoft Project is not on any test machine, so what is asserted is the
decision: which process is refused, which is ended, and which is left
alone. The Windows commands themselves are asserted as argument lists and
have not been run (``HANDOFF.md §8.1aj``).
"""

from __future__ import annotations

import subprocess
import threading
import time
from typing import Any
from unittest.mock import patch

import pytest

from app.parsers import msproject_session as session
from app.parsers.exceptions import ProjectBusyError, ProjectTimeoutError
from tests.fixtures import FakeMSProjectApp


class _Processes:
    """A process table: Dispatch adds 100, Quit removes it after ``linger`` looks."""

    def __init__(self, running: set[int] | None = None, linger: int = 0) -> None:
        self.running = set(running or ())
        self.linger = linger
        self.closing = False
        self.ended: list[int] = []

    def list(self) -> frozenset[int]:
        if self.closing:
            if self.linger <= 0:
                self.running.discard(100)
            self.linger -= 1
        return frozenset(self.running)

    def end(self, pid: int) -> None:
        self.ended.append(pid)
        self.running.discard(pid)

    def dispatch(self, _prog_id: str) -> FakeMSProjectApp:
        self.running.add(100)
        return FakeMSProjectApp()


def _run(work: Any, processes: _Processes, **kwargs: Any) -> Any:
    options: dict[str, Any] = {"timeout": 5.0, "exit_wait": 5.0, **kwargs}
    return session.run_exclusively(
        work,
        options.pop("dispatch", processes.dispatch),
        list_pids=processes.list,
        end_process=processes.end,
        **{"in_view": lambda _pid: False, "by_automation": lambda _pid: True, **options},
    )


@pytest.fixture(autouse=True)
def _fast_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session, "_POLL_SECONDS", 0.001)
    monkeypatch.setattr(session, "ANSWER_SECONDS", 0.05)
    monkeypatch.setattr(session, "_silent_until", 0.0)
    monkeypatch.setattr(session, "_stranded", None)


def test_an_open_project_is_refused_and_left_alone() -> None:
    processes = _Processes({7})
    started: list[str] = []
    with pytest.raises(ProjectBusyError, match="Save your work"):
        _run(lambda dispatch: started.append("ran"), processes)
    assert started == []
    assert processes.ended == []
    assert processes.running == {7}


def test_a_project_opened_between_the_check_and_the_start_is_refused() -> None:
    processes = _Processes()

    def attaches_to_the_analysts(_prog_id: str) -> FakeMSProjectApp:
        processes.running.add(7)
        return FakeMSProjectApp(user_control=True)

    with pytest.raises(ProjectBusyError):
        _run(
            lambda dispatch: dispatch("MSProject.Application"),
            processes,
            dispatch=attaches_to_the_analysts,
        )
    assert processes.ended == []


@pytest.mark.parametrize("seen", [True, False])
@pytest.mark.parametrize("ours", [True, False])
def test_a_project_that_never_answers_is_ended_only_if_it_is_ours_and_hidden(
    seen: bool, ours: bool
) -> None:
    """Left hidden, ours would have every later read refused as "Project is open".

    The analyst's own, started between the check and the read, looks the
    same until Windows is asked who started it.
    """
    processes = _Processes()
    app = FakeMSProjectApp()
    del app.UserControl

    def dispatch(_prog_id: str) -> FakeMSProjectApp:
        processes.running.add(7)
        return app

    with pytest.raises(ProjectBusyError, match="got no answer from it"):
        _run(
            lambda d: d("MSProject.Application"),
            processes,
            dispatch=dispatch,
            in_view=lambda _pid: seen,
            by_automation=lambda _pid: ours,
        )
    assert processes.ended == ([7] if ours and not seen else [])
    assert app.quit_called is False


def test_a_project_that_never_answers_beside_another_is_left_alone() -> None:
    processes = _Processes()
    app = FakeMSProjectApp()
    del app.UserControl

    def dispatch(_prog_id: str) -> FakeMSProjectApp:
        processes.running |= {7, 8}
        return app

    with pytest.raises(ProjectBusyError):
        _run(lambda d: d("MSProject.Application"), processes, dispatch=dispatch)
    assert processes.ended == []


def test_ctrl_c_during_a_read_ends_the_hidden_project_first() -> None:
    """It used to be seen at the deadline, and to skip the clean-up."""
    processes = _Processes()
    released = threading.Event()

    def work(dispatch: Any) -> None:
        dispatch("MSProject.Application")
        released.wait(10)

    looks = iter(range(20))

    class Interrupted(threading.Thread):
        def join(self, timeout: float | None = None) -> None:
            if next(looks, None) == 5:
                raise KeyboardInterrupt
            super().join(timeout)

    began = time.monotonic()
    with patch.object(session.threading, "Thread", Interrupted), pytest.raises(KeyboardInterrupt):
        _run(work, processes, timeout=60.0, exit_wait=0.05)
    assert time.monotonic() - began < 5
    released.set()
    assert processes.ended == [100]


@pytest.mark.parametrize("ours", [True, False])
def test_ctrl_c_before_project_has_answered_ends_it_too(monkeypatch, ours: bool) -> None:
    """Nothing had been noted as started yet, so nothing was ended."""
    monkeypatch.setattr(session, "ANSWER_SECONDS", 30.0)
    processes = _Processes()
    silent = FakeMSProjectApp()
    del silent.UserControl

    def dispatch(_prog_id: str) -> FakeMSProjectApp:
        processes.running.add(100)
        return silent

    class Interrupted(threading.Thread):
        def join(self, timeout: float | None = None) -> None:
            if processes.running and not interrupted:
                interrupted.append(True)
                raise KeyboardInterrupt
            super().join(timeout)

    interrupted: list[bool] = []
    with patch.object(session.threading, "Thread", Interrupted), pytest.raises(KeyboardInterrupt):
        _run(
            lambda d: d("x"),
            processes,
            dispatch=dispatch,
            timeout=60.0,
            exit_wait=5.0,
            by_automation=lambda _pid: ours,
        )
    assert processes.ended == ([100] if ours else [])
    assert session._stranded is None, "it went on asking a Project that was gone"


def test_a_start_that_blocks_is_ended_at_the_deadline() -> None:
    """The thread that asked is stuck in the call and cannot end it itself."""
    processes = _Processes()
    released = threading.Event()

    def dispatch(_prog_id: str) -> FakeMSProjectApp:
        processes.running.add(100)
        released.wait(10)
        return FakeMSProjectApp()

    with pytest.raises(ProjectTimeoutError):
        _run(lambda d: d("x"), processes, dispatch=dispatch, timeout=0.05, exit_wait=0.01)
    assert processes.ended == [100]
    released.set()
    assert session._stranded is not None
    session._stranded.join(5)


def test_the_other_files_of_a_drop_do_not_wait_a_minute_each(monkeypatch) -> None:
    starts: list[str] = []
    processes = _Processes()

    def dispatch(prog_id: str) -> FakeMSProjectApp:
        starts.append(prog_id)
        silent = FakeMSProjectApp()
        del silent.UserControl
        return silent

    for _ in range(4):
        with pytest.raises(ProjectBusyError, match="got no answer from it"):
            _run(lambda d: d("x"), processes, dispatch=dispatch)
    assert len(starts) == 1

    # Once they have dealt with it, it is asked again.
    monkeypatch.setattr(session, "_silent_until", time.monotonic() - 1)
    assert _run(lambda d: d("x").UserControl, processes, exit_wait=0.01) is False


def test_an_owner_that_answers_on_the_second_try_is_believed() -> None:
    class Starting(FakeMSProjectApp):
        asked = 0

        def __getattribute__(self, name: str) -> Any:
            if name == "UserControl":
                Starting.asked += 1
                if Starting.asked == 1:
                    raise OSError("RPC_E_CALL_REJECTED")
            return super().__getattribute__(name)

    app = Starting()
    assert _run(lambda d: d("x") is app, _Processes(), dispatch=lambda _p: app) is True


def test_a_hung_instance_that_shows_a_window_is_left_to_the_analyst() -> None:
    """They can answer the question it is asking, or are working in it."""
    processes = _Processes()
    released = threading.Event()

    def work(dispatch: Any) -> None:
        dispatch("MSProject.Application")
        released.wait(10)

    try:
        with pytest.raises(ProjectTimeoutError):
            _run(work, processes, timeout=0.5, exit_wait=0.01, in_view=lambda pid: pid == 100)
        assert processes.ended == []
        # The first read still holds Project, so a second must not start.
        with pytest.raises(ProjectBusyError, match="still stuck"):
            _run(lambda _dispatch: "read", _Processes())
    finally:
        released.set()
    stuck = session._stranded
    assert stuck is not None
    stuck.join(5)
    assert _run(lambda _dispatch: "read", _Processes()) == "read"


def test_a_start_slower_than_the_deadline_does_not_go_on_to_read() -> None:
    """Its caller has gone. The next file would come back as this one."""
    processes = _Processes()
    slow = threading.Event()
    app = FakeMSProjectApp()
    went_on: list[str] = []

    def dispatch(_prog_id: str) -> FakeMSProjectApp:
        slow.wait(10)
        return app

    def work(owned: Any) -> None:
        owned("MSProject.Application")
        went_on.append("read")

    with pytest.raises(ProjectTimeoutError):
        _run(work, processes, dispatch=dispatch, timeout=0.05, exit_wait=0.01)
    slow.set()
    stuck = session._stranded
    assert stuck is not None
    stuck.join(5)
    assert went_on == []
    assert app.quit_called is True


def test_a_read_that_hangs_ends_the_instance_it_started() -> None:
    processes = _Processes()
    released = threading.Event()
    real_end = processes.end

    def end_and_unblock(pid: int) -> None:
        real_end(pid)
        released.set()

    processes.end = end_and_unblock  # type: ignore[method-assign]

    def work(dispatch: Any) -> None:
        dispatch("MSProject.Application")
        released.wait(10)

    with pytest.raises(ProjectTimeoutError, match="password"):
        _run(work, processes, timeout=0.5)
    assert processes.ended == [100]


def test_with_two_instances_running_a_hang_ends_neither() -> None:
    """One of the two is the analyst's, and nothing says which."""
    processes = _Processes()
    released = threading.Event()

    def work(dispatch: Any) -> None:
        processes.running.add(7)
        dispatch("MSProject.Application")
        released.wait(10)

    try:
        with pytest.raises(ProjectTimeoutError):
            _run(work, processes, timeout=0.5, exit_wait=0.01)
        assert processes.ended == []
    finally:
        released.set()


def test_the_next_file_waits_for_the_last_instance_to_go() -> None:
    """``Quit`` returns first. Without the wait, file two of a drop is refused."""
    processes = _Processes(linger=5)

    def work(dispatch: Any) -> str:
        dispatch("MSProject.Application")
        processes.closing = True
        return "read"

    assert _run(work, processes) == "read"
    processes.closing, processes.linger = False, 5
    assert processes.running == set()
    assert _run(work, processes) == "read"


def test_an_instance_that_stays_after_a_good_read_is_not_ended() -> None:
    processes = _Processes()
    result = _run(
        lambda dispatch: bool(dispatch("MSProject.Application")),
        processes,
        exit_wait=0.02,
    )
    assert result is True
    assert processes.ended == []


def test_reads_do_not_overlap() -> None:
    active, most = 0, 0
    guard = threading.Lock()

    def work(_dispatch: Any) -> None:
        nonlocal active, most
        with guard:
            active += 1
            most = max(most, active)
        time.sleep(0.02)
        with guard:
            active -= 1

    threads = [
        threading.Thread(target=_run, args=(work, _Processes())) for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == 1


def test_a_read_gives_up_waiting_for_its_turn() -> None:
    holding, release = threading.Event(), threading.Event()

    def hold(_dispatch: Any) -> None:
        holding.set()
        release.wait(10)

    holder = threading.Thread(target=_run, args=(hold, _Processes()))
    holder.start()
    try:
        assert holding.wait(5)
        with pytest.raises(ProjectBusyError, match="still being read"):
            _run(lambda _dispatch: None, _Processes(), timeout=0.05)
    finally:
        release.set()
        holder.join(5)


def test_losing_sight_of_the_processes_mid_read_costs_the_read_nothing() -> None:
    """Only the ability to end a hung instance, which is then not ended."""
    looks: list[int] = []

    def list_pids() -> frozenset[int]:
        looks.append(1)
        if len(looks) > 1:
            raise ProjectBusyError("cannot tell")
        return frozenset()

    assert session.run_exclusively(
        lambda dispatch: bool(dispatch("x")), lambda _p: FakeMSProjectApp(), list_pids=list_pids
    )


@pytest.mark.parametrize("default", ["timeout", "exit_wait"])
def test_the_shipped_limits_are_finite(default: str) -> None:
    assert 0 < session.run_exclusively.__kwdefaults__[default] <= 600


def test_a_failed_read_raises_its_own_error_and_frees_the_lock() -> None:
    def broken(_dispatch: Any) -> None:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        _run(broken, _Processes())
    assert _run(lambda _dispatch: 1, _Processes()) == 1


# ---------------------------------------------------------------------------
# The Windows commands
# ---------------------------------------------------------------------------


def _listing(stdout: bytes) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr=b"")


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        (b'"WINPROJ.EXE","4312","Console","1","210,112 K"\r\n', {4312}),
        (b'"winproj.exe","1","C","1","9 K"\r\n"WINPROJ.EXE","2","C","1","9 K"\r\n', {1, 2}),
        (b"INFO: No tasks are running which match the specified criteria.\r\n", set()),
        (b"INFORMATION: Es werden keine Aufgaben ausgef\x81hrt.\r\n", set()),
        (b"", set()),
    ],
)
def test_the_process_listing_is_read(stdout: bytes, expected: set[int]) -> None:
    with patch.object(session.sys, "platform", "win32"), patch.object(
        session.subprocess, "run", return_value=_listing(stdout)
    ) as run:
        assert session.running_project_pids() == expected
    assert run.call_args.args[0][:3] == ["tasklist", "/FI", "IMAGENAME eq WINPROJ.EXE"]


@pytest.mark.parametrize(
    "failure",
    [
        OSError("blocked"),
        subprocess.CalledProcessError(1, "tasklist"),
        subprocess.TimeoutExpired("tasklist", 30),
    ],
)
def test_not_being_able_to_tell_is_not_the_same_as_not_running(failure: Exception) -> None:
    with patch.object(session.sys, "platform", "win32"), patch.object(
        session.subprocess, "run", side_effect=failure
    ):
        with pytest.raises(ProjectBusyError, match="could not check"):
            session.running_project_pids()


def test_a_process_is_ended_by_id_and_never_by_name_alone() -> None:
    with patch.object(session.sys, "platform", "win32"), patch.object(
        session.subprocess, "run"
    ) as run:
        session.end_project_process(4312)
    command = run.call_args.args[0]
    assert command[command.index("/PID") + 1] == "4312"
    assert "/IM" not in command
    assert "IMAGENAME eq WINPROJ.EXE" in command


@pytest.mark.parametrize(
    ("line", "ours"),
    [
        (b'"C:\\Program Files\\Office16\\WINPROJ.EXE" /automation -Embedding\r\n', True),
        (b'"C:\\Program Files\\Office16\\WINPROJ.EXE"\r\n', False),
        (b'"C:\\Office16\\WINPROJ.EXE" "C:\\Work\\Plan -Embedding.mpp"\r\n', False),
        (b"", False),
    ],
)
def test_who_started_a_project_is_read_from_its_command_line(line: bytes, ours: bool) -> None:
    with patch.object(session.sys, "platform", "win32"), patch.object(
        session.subprocess, "run"
    ) as run:
        run.return_value.stdout = line
        assert session.started_by_automation(4312) is ours
        assert "ProcessId=4312" in run.call_args.args[0][-1]
        run.side_effect = subprocess.TimeoutExpired("powershell", 30)
        assert session.started_by_automation(4312) is False, "unsure must not end anything"


def test_off_windows_nothing_is_run() -> None:
    with patch.object(session.sys, "platform", "linux"), patch.object(
        session.subprocess, "run"
    ) as run:
        assert session.running_project_pids() == frozenset()
        session.end_project_process(1)
        assert session.shows_a_window(1) is False
    assert run.called is False


def test_not_being_able_to_look_for_a_window_counts_as_seeing_one() -> None:
    """There is no ``windll`` here, which is a failure to look."""
    with patch.object(session.sys, "platform", "win32"):
        assert session.shows_a_window(1) is True


def test_the_shipped_entry_point_uses_the_session_and_no_image_name_sweep(tmp_path) -> None:
    """``taskkill /IM`` cannot tell an orphan from the analyst's window."""
    from app.parsers import com_parser, zombie_cleanup
    from tests.fixtures import make_minimal_project

    mpp = tmp_path / "x.mpp"
    mpp.write_bytes(b"")
    app = FakeMSProjectApp(make_minimal_project())
    with (
        patch.object(com_parser, "_default_dispatch", lambda _prog_id: app),
        patch.object(com_parser, "run_exclusively", wraps=session.run_exclusively) as used,
        patch.object(zombie_cleanup.subprocess, "run") as run,
        patch.object(zombie_cleanup.sys, "platform", "win32"),
        patch.object(session, "running_project_pids", frozenset),
        patch.object(
            session.run_exclusively,
            "__kwdefaults__",
            {**session.run_exclusively.__kwdefaults__, "list_pids": frozenset},
        ),
    ):
        schedule = com_parser.parse_mpp(mpp)
    assert len(schedule.tasks) == 2
    assert used.called
    assert run.called is False


def test_the_shipped_entry_point_refuses_the_analysts_instance(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The parser must use the dispatch the session hands it, and must not
    relabel the refusal as "Project is not installed"."""
    from app.parsers import com_parser
    from tests.fixtures import make_minimal_project

    app = FakeMSProjectApp(make_minimal_project(), user_control=True)
    untouched = list(app.call_log)
    monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: app)
    monkeypatch.setitem(session.run_exclusively.__kwdefaults__, "list_pids", frozenset)
    mpp = tmp_path / "x.mpp"
    mpp.write_bytes(b"")
    with pytest.raises(ProjectBusyError, match="Save your work"):
        com_parser.parse_mpp(mpp)
    assert app.call_log == untouched
