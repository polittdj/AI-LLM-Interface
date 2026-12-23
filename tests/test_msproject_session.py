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
from app.parsers.exceptions import (
    COMUnavailableError,
    ProjectBusyError,
    ProjectStartError,
    ProjectTimeoutError,
)
from tests.fixtures import FakeComError, FakeMSProjectApp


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


# ---------------------------------------------------------------------------
# A launch that fails, 0x80080005: seen twice on the workstation, 2026-12-22
# ---------------------------------------------------------------------------

ENDED = "This tool ended the hidden Microsoft Project"
LEFT_ALONE = "that this tool did not end, because it is showing a window or Windows could not say"
STAYED = "that this tool could not end. End WINPROJ.EXE"
UNKNOWN = "This tool could not check whether the attempt left"
SEVERAL = "cannot tell which one the attempt left, so it ended none"
_OUTCOMES = {ENDED, LEFT_ALONE, SEVERAL, STAYED, UNKNOWN}


def _failing_launch(processes: _Processes, leaves: set[int], number: int = -2146959355) -> Any:
    launches: list[str] = []

    def dispatch(prog_id: str) -> Any:
        launches.append(prog_id)
        processes.running |= leaves
        raise FakeComError(number, r"C:\Users\jdoe\Secret.mpp")

    dispatch.launches = launches  # type: ignore[attr-defined]
    return dispatch


@pytest.mark.parametrize(
    ("leaves", "seen", "ours", "ended", "says"),
    [
        ({100}, False, True, [100], ENDED),
        ({100}, True, True, [], LEFT_ALONE),
        ({100}, False, False, [], LEFT_ALONE),
        ({100, 7}, False, True, [], SEVERAL),
        (set(), False, True, [], None),
    ],
    ids=["hidden and ours", "it shows a window", "nobody can say whose", "two of them", "none"],
)
def test_what_a_failed_launch_left_is_ended_only_when_it_is_certainly_ours(
    leaves: set[int], seen: bool, ours: bool, ended: list[int], says: str | None
) -> None:
    processes = _Processes()
    asked: list[int] = []

    def in_view(pid: int) -> bool:
        asked.append(pid)
        return seen

    def by_automation(pid: int) -> bool:
        asked.append(pid)
        return ours

    with pytest.raises(ProjectStartError) as exc:
        _run(
            lambda d: d("MSProject.Application"),
            processes,
            dispatch=_failing_launch(processes, leaves),
            in_view=in_view,
            by_automation=by_automation,
        )
    said = str(exc.value)
    assert processes.ended == ended
    assert {outcome for outcome in _OUTCOMES if outcome in said} == ({says} if says else set())
    assert "(FakeComError 0x80080005, after 0 s)" in said
    assert "Open Microsoft Project yourself, deal with anything it shows, close it" in said
    assert "jdoe" not in said and "Secret" not in said
    assert "0x80080005" in exc.value.reason, "or the log would not have the number"
    if len(leaves) != 1:
        assert asked == [], "nothing to ask about"


def test_ended_is_said_only_of_a_process_that_went() -> None:
    processes = _Processes()
    tried: list[int] = []
    with pytest.raises(ProjectStartError, match=STAYED):
        session.run_exclusively(
            lambda d: d("MSProject.Application"),
            _failing_launch(processes, {100}),
            timeout=5.0,
            exit_wait=0.02,
            list_pids=processes.list,
            end_process=tried.append,
            in_view=lambda _pid: False,
            by_automation=lambda _pid: True,
        )
    assert tried == [100]


def test_a_clean_up_that_cannot_look_ends_nothing_and_hides_nothing() -> None:
    processes = _Processes()
    looks: list[int] = []

    def list_once() -> frozenset[int]:
        looks.append(1)
        if len(looks) > 1:
            raise ProjectBusyError("could not tell")
        return frozenset()

    with pytest.raises(ProjectStartError, match=UNKNOWN) as exc:
        session.run_exclusively(
            lambda d: d("MSProject.Application"),
            _failing_launch(processes, {100}),
            timeout=5.0,
            exit_wait=0.02,
            list_pids=list_once,
            end_process=processes.end,
            in_view=lambda _pid: False,
            by_automation=lambda _pid: True,
        )
    assert processes.ended == []
    assert "0x80080005" in str(exc.value)


def test_a_process_table_lost_after_the_ending_is_not_called_a_process_that_stayed() -> None:
    processes = _Processes()

    def listing() -> frozenset[int]:
        if processes.ended:
            raise ProjectBusyError("could not tell")
        return processes.list()

    with pytest.raises(ProjectStartError, match=UNKNOWN):
        session.run_exclusively(
            lambda d: d("MSProject.Application"),
            _failing_launch(processes, {100}),
            timeout=5.0,
            exit_wait=0.02,
            list_pids=listing,
            end_process=processes.end,
            in_view=lambda _pid: False,
            by_automation=lambda _pid: True,
        )
    assert processes.ended == [100]


def test_time_running_out_during_the_clean_up_neither_ends_more_nor_loses_the_error() -> None:
    """The question to Windows may take thirty seconds of the time allowed."""
    processes = _Processes()
    asked: list[str] = []

    def by_automation(_pid: int) -> bool:
        asked.append(threading.current_thread().name)
        if threading.current_thread().name == "msproject-read":
            time.sleep(0.1)
            return True
        return False  # the session's own look, once time is up

    with pytest.raises(ProjectStartError, match="0x80080005"):
        _run(
            lambda d: d("MSProject.Application"),
            processes,
            dispatch=_failing_launch(processes, {100}),
            by_automation=by_automation,
            timeout=0.02,
        )
    assert len(asked) == 2, "the read's thread and the one that waits for it"
    assert processes.ended == [], "the read was given up before the answer came"
    assert session._silent_until == 0.0, "the next read is not refused for this one"


@pytest.mark.parametrize("ours", [True, False])
def test_the_next_read_after_a_failed_launch(monkeypatch, ours: bool) -> None:
    """It starts Project again if the leftover went, and says so if it did not."""
    processes = _Processes()
    with pytest.raises(ProjectStartError):
        _run(
            lambda d: d("MSProject.Application"),
            processes,
            dispatch=_failing_launch(processes, {100}),
            by_automation=lambda _pid: ours,
        )
    monkeypatch.setattr(session, "_silent_until", time.monotonic() - 1)

    def read(dispatch: Any) -> str:
        dispatch("MSProject.Application")
        processes.closing = True
        return "read"

    if ours:
        assert _run(read, processes) == "read"
    else:
        with pytest.raises(ProjectBusyError, match="is open on this computer"):
            _run(read, processes)


def test_the_other_files_of_a_drop_do_not_each_wait_out_a_failing_launch(monkeypatch) -> None:
    processes = _Processes()
    failing = _failing_launch(processes, set())
    said = []
    for _ in range(3):
        with pytest.raises(ProjectStartError) as exc:
            _run(lambda d: d("MSProject.Application"), processes, dispatch=failing)
        said.append((str(exc.value), exc.value.reason))
    assert len(failing.launches) == 1
    assert len(set(said)) == 1 and "0x80080005" in said[0][1]

    monkeypatch.setattr(session, "_silent_until", time.monotonic() - 1)
    with pytest.raises(ProjectStartError):
        _run(lambda d: d("MSProject.Application"), processes, dispatch=failing)
    assert len(failing.launches) == 2


@pytest.mark.parametrize("then", ["fails", "never answers"])
def test_a_launch_that_comes_back_after_everybody_left_ends_nothing(then: str) -> None:
    """By then the Project running may be the next read's, or the analyst's."""
    processes = _Processes()
    release, returned = threading.Event(), threading.Event()
    app = FakeMSProjectApp()
    del app.UserControl

    def dispatch(_prog_id: str) -> Any:
        release.wait(5)
        if then == "fails":
            raise FakeComError(-2146959355, "Server execution failed")
        return app

    def work(d: Any) -> None:
        try:
            d("MSProject.Application")
        finally:
            returned.set()

    with pytest.raises(ProjectTimeoutError):
        _run(work, processes, dispatch=dispatch, timeout=0.02, exit_wait=0.02)
    assert processes.ended == []
    processes.running.add(7)
    release.set()
    assert returned.wait(5)
    assert processes.ended == []
    assert session._silent_until == 0.0, "the next file is not refused for it either"


@pytest.mark.parametrize(
    "error",
    [
        FakeComError(-2147221005, "Invalid class string"),
        FakeComError(-2147221164, "Class not registered"),
        COMUnavailableError("win32com is not available"),
    ],
    ids=["0x800401F3", "0x80040154", "no automation package"],
)
def test_a_machine_without_project_is_not_told_to_open_it(error: Exception) -> None:
    """The error goes on as it is, and the reader says Project is not installed."""
    processes = _Processes()
    looks: list[int] = []

    def dispatch(_prog_id: str) -> Any:
        looks.clear()
        raise error

    def listing() -> frozenset[int]:
        looks.append(1)
        return frozenset()

    with pytest.raises(type(error)) as exc:
        session.run_exclusively(
            lambda d: d("MSProject.Application"),
            dispatch,
            timeout=5.0,
            exit_wait=0.02,
            list_pids=listing,
            end_process=processes.end,
            in_view=lambda _pid: False,
            by_automation=lambda _pid: True,
        )
    assert exc.value is error
    assert looks == [], "nothing was started, so there is nothing to clean up"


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


@pytest.mark.parametrize(("complete", "seen"), [(1, False), (0, True)])
def test_a_window_list_that_was_not_read_to_its_end_counts_as_seeing_one(
    monkeypatch, complete: int, seen: bool
) -> None:
    class User32:
        @staticmethod
        def EnumWindows(_visit: object, _param: object) -> int:
            return complete

    class Windll:
        user32 = User32

    monkeypatch.setattr(session.sys, "platform", "win32")
    monkeypatch.setattr(session.ctypes, "windll", Windll, raising=False)
    monkeypatch.setattr(
        session.ctypes, "WINFUNCTYPE", lambda *_types: lambda function: function, raising=False
    )
    assert session.shows_a_window(100) is seen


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
