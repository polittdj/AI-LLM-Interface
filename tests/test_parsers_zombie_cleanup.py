"""Unit tests for ``app.parsers.zombie_cleanup``.

Covers skill §6 ordering invariant #1, the check made before a parse.
It used to be ``taskkill /F /IM MSPROJECT.EXE``, which named a process
that does not exist; under the right name it would have ended the
analyst's own session. What matters now is that it looks for the real
name, waits for a copy that is on its way out, refuses otherwise, and
never ends a process.
"""

from __future__ import annotations

import subprocess

import pytest

from app.parsers import zombie_cleanup
from app.parsers.exceptions import ProjectInUseError

RUNNING = b'"WINPROJ.EXE","4711","Console","1","90,000 K"\r\n'
CLOSED = b"INFO: No tasks are running which match the specified criteria.\r\n"


@pytest.fixture
def tasklist(monkeypatch):
    """Answer each process check with the next outcome; repeat the last."""
    calls: list[list[str]] = []

    def install(*outcomes, grace: float = 0.0):
        remaining = list(outcomes)

        def run(command, **_kwargs):
            calls.append(command)
            outcome = remaining.pop(0) if len(remaining) > 1 else remaining[0]
            if isinstance(outcome, Exception):
                raise outcome
            return subprocess.CompletedProcess(command, 0, outcome, b"")

        monkeypatch.setattr(zombie_cleanup.sys, "platform", "win32")
        monkeypatch.setattr(zombie_cleanup.subprocess, "run", run)
        monkeypatch.setattr(zombie_cleanup, "EXIT_GRACE_SECONDS", grace)
        monkeypatch.setattr(zombie_cleanup, "_POLL_SECONDS", 0.0)
        return calls

    return install


class TestRequireProjectClosed:
    def test_closed_goes_ahead_and_asked_for_the_real_name(self, tasklist) -> None:
        calls = tasklist(CLOSED)
        zombie_cleanup.require_project_closed()
        assert len(calls) == 1
        assert calls[0][0] == "tasklist"
        assert "IMAGENAME eq WINPROJ.EXE" in calls[0]

    def test_running_is_refused_and_nothing_is_killed(self, tasklist) -> None:
        calls = tasklist(RUNNING)
        with pytest.raises(ProjectInUseError, match="Save your work"):
            zombie_cleanup.require_project_closed()
        assert {c[0] for c in calls} == {"tasklist"}

    def test_a_copy_that_is_closing_is_waited_for(self, tasklist) -> None:
        """``Quit`` returns before the process ends, so the second of two
        files read in a row meets the first one's process."""
        calls = tasklist(RUNNING, RUNNING, CLOSED, grace=60.0)
        zombie_cleanup.require_project_closed()
        assert len(calls) == 3

    @pytest.mark.parametrize(
        "failure",
        [
            OSError("blocked"),
            subprocess.CalledProcessError(1, "tasklist"),
            subprocess.TimeoutExpired("tasklist", 30),
        ],
    )
    def test_a_check_that_fails_counts_as_running(self, tasklist, failure) -> None:
        tasklist(failure)
        with pytest.raises(ProjectInUseError, match="Could not check"):
            zombie_cleanup.require_project_closed()

    def test_non_windows_is_noop(self, tasklist, monkeypatch) -> None:
        calls = tasklist(RUNNING)
        monkeypatch.setattr(zombie_cleanup.sys, "platform", "linux")
        zombie_cleanup.require_project_closed()
        assert calls == []

    def test_it_is_what_the_parser_uses_by_default(self) -> None:
        from app.parsers.com_parser import MPProjectParser

        assert MPProjectParser()._sweep is zombie_cleanup.require_project_closed


class TestParserInvokesSweep:
    """The parser makes the check before COM dispatch (skill §6 inv #1)."""

    def test_sweep_called_before_dispatch(self, tmp_path) -> None:
        from app.parsers.com_parser import MPProjectParser
        from tests.fixtures import FakeMSProjectApp, make_minimal_project

        call_log: list[str] = []

        def dispatch(prog_id: str) -> FakeMSProjectApp:
            call_log.append("dispatch")
            assert prog_id == "MSProject.Application"
            return FakeMSProjectApp(make_minimal_project())

        def sweep() -> None:
            call_log.append("sweep")

        parser = MPProjectParser(
            dispatch=dispatch,
            co_initialize=lambda: None,
            co_uninitialize=lambda: None,
            sweep=sweep,
        )
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        with parser:
            parser.parse(mpp)

        # Sweep must precede every dispatch call.
        assert call_log.index("sweep") < call_log.index("dispatch")
