"""One Microsoft Project session at a time, and never the analyst's own.

Microsoft Project is a desktop program that this tool drives. Three
things follow, and none of them is handled by opening the file correctly:

**The analyst may already have it open.** Whether ``Dispatch`` attaches
to a running instance is not documented for Project, and ``Quit`` exits
the whole application, not one file. So a read is refused while Project
is running. Nothing here closes a window the analyst opened.

**A hidden Project can wait forever for an answer nobody can give.** A
password prompt or a resource-pool prompt appears on a window that is not
visible. Every read therefore has a deadline. When it passes, the
instance this read started is ended by process id, unless it is showing a
window: then somebody can see it, and may be working in it.

**A launch can fail and leave a hidden Project behind**, which then has
every later read refused as "Project is open". It is ended only when no
Project was running before, exactly one is now, Windows says a program
started it, and it shows no window.

**Only one read may run.** The dashboard and the document path both come
through :func:`run_exclusively`, so an attachment cannot start while a
dashboard parse holds Project.

The process is ``WINPROJ.EXE``
(https://learn.microsoft.com/office/vba/api/project.application.path).
``zombie_cleanup`` looks for ``MSPROJECT.EXE``, which matches nothing;
its docstring says why that name must not simply be corrected.

Messages raised here are fixed sentences with no path or file content, so
a caller may show them to the analyst as they are.
"""

from __future__ import annotations

import copy
import csv
import ctypes
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable
from typing import Any, TypeVar

from app.parsers._com_helpers import failure_code, safe_get
from app.parsers.exceptions import (
    ParserError,
    ProjectBusyError,
    ProjectStartError,
    ProjectTimeoutError,
    ReadRefusedError,
)

PROJECT_IMAGE_NAME = "WINPROJ.EXE"

PARSE_TIMEOUT_SECONDS = 300.0
"""Longest one read may take, and longest a second read waits its turn.

Five minutes is the ceiling Milestone 3 set for a ten-thousand-task file
(``tests/test_parsers_com_parser.py``, P15). It was never measured on the
workstation.
"""

EXIT_WAIT_SECONDS = 20.0
"""How long to wait for Project to finish closing after a read.

``Quit`` returns before the process has gone. Without the wait, the next
file of a multi-file drop finds Project running and is refused with a
message blaming a window the analyst never opened.
"""

ANSWER_SECONDS = 60.0
"""How long Project may take to answer its first question.

Windows hands its object over while it is still starting, and until it has
started it refuses every call.
"""

_POLL_SECONDS = 0.25

# The files of one drop are read back to back, some of them twice. After one
# minute without an answer, or a launch that failed, the rest are refused at
# once in the same words, for a time too short to meet somebody who has gone
# and dealt with Project as the message asks.
_SILENT_SECONDS = 10.0
_silent_until = 0.0
_silent_because: ReadRefusedError | None = None

# CO_E_CLASSSTRING and REGDB_E_CLASSNOTREG, as Python has them: the name, or
# the class, is not registered. Project is not installed, nothing was
# started, and the advice to open it would be wrong.
_NOT_REGISTERED = frozenset({0x800401F3 - 2**32, 0x80040154 - 2**32})
_LOCK = threading.Lock()

# A read that outlived its deadline and has not come back. COM calls
# cannot be cancelled, so the thread may still be holding Project.
_stranded: threading.Thread | None = None

T = TypeVar("T")

_ALREADY_OPEN = (
    "Microsoft Project is open on this computer. Save your work, close "
    "Microsoft Project and add the file again. This tool will not close it "
    "for you, and it does not read a schedule while Project is open, "
    "because finishing the read could close your window. If no Project "
    "window is visible, end WINPROJ.EXE in Task Manager."
)
_CANNOT_TELL = (
    "This tool could not check whether Microsoft Project is already open, "
    "so it did not start it. Close Microsoft Project and add the file again."
)
_QUEUED_TOO_LONG = (
    "Another schedule is still being read. Wait for it to finish and add "
    "the file again."
)
_TIMED_OUT = (
    "Microsoft Project did not finish reading the file in the time allowed. "
    "It may be waiting for an answer, such as a password or a resource "
    "pool. If Project is showing a question, cancel it. Then open the file "
    "in Microsoft Project yourself, save a copy that opens without any "
    "question, close Project, and add that copy."
)
_NO_ANSWER = (
    "This tool started Microsoft Project and got no answer from it, so the "
    "file was not read. Open Microsoft Project yourself, deal with anything "
    "it asks, close it, and add the file again."
)
_NOT_STARTED = (
    "Windows could not start Microsoft Project for this tool ({code}, after "
    "{seconds:.0f} s), so the file was not read. {left}Open Microsoft Project "
    "yourself, deal with anything it shows, close it, and add the file again."
)
_LEFT_NOTHING = ""
_LEFT_AND_ENDED = (
    "This tool ended the hidden Microsoft Project the attempt had left "
    "running. "
)
_LEFT_ALONE = (
    "The attempt left a Microsoft Project running that this tool did not "
    "end, because it is showing a window or Windows could not say that a "
    "program started it. Save any work you have open in Project and close "
    "it; if no Project window is visible, end WINPROJ.EXE in Task Manager. "
)
_LEFT_SEVERAL = (
    "More than one Microsoft Project is running now, and this tool cannot "
    "tell which one the attempt left, so it ended none. Save any work you "
    "have open in Project and close it; if no Project window is visible, end "
    "WINPROJ.EXE in Task Manager. "
)
_LEFT_AND_STAYED = (
    "The attempt left a hidden Microsoft Project running that this tool "
    "could not end. End WINPROJ.EXE in Task Manager. "
)
_LEFT_UNKNOWN = (
    "This tool could not check whether the attempt left a Microsoft Project "
    "running. If the next file is refused because Project is open, end "
    "WINPROJ.EXE in Task Manager. "
)
_STRANDED = (
    "An earlier schedule is still stuck in Microsoft Project. If Project is "
    "showing a question, cancel it. Otherwise save any work you have open "
    "in Project, end WINPROJ.EXE in Task Manager, and add the file again."
)


def running_project_pids() -> frozenset[int]:
    """Process ids of every running Microsoft Project. Empty off Windows.

    Raises :class:`ProjectBusyError` when Windows cannot be asked. "Could
    not tell" must not read as "not running": the caller would go on to
    drive, and then quit, an instance that may be the analyst's.
    """
    if sys.platform != "win32":
        return frozenset()
    try:
        listing = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {PROJECT_IMAGE_NAME}", "/FO", "CSV", "/NH"],
            capture_output=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ProjectBusyError(_CANNOT_TELL) from exc
    # No match is reported as a localised sentence on stdout, so rows are
    # recognised by the image name rather than by the sentence's absence.
    rows = csv.reader(listing.stdout.decode("utf-8", errors="replace").splitlines())
    return frozenset(
        int(row[1])
        for row in rows
        if len(row) > 1 and row[0].upper() == PROJECT_IMAGE_NAME and row[1].isdigit()
    )


def end_project_process(pid: int) -> None:
    """End one Project process by id, if that id is still Project's."""
    if sys.platform != "win32":
        return
    try:
        subprocess.run(
            [
                "taskkill",
                "/F",
                "/PID",
                str(pid),
                "/FI",
                f"IMAGENAME eq {PROJECT_IMAGE_NAME}",
            ],
            capture_output=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        # The caller is already reporting a timeout. The next read finds
        # the process still there and says so.
        return


def started_by_automation(pid: int) -> bool:
    """Was this process started for a program and not by a person?

    Windows appends ``-Embedding`` to the command line when it does so
    (https://learn.microsoft.com/windows/win32/com/localserver32). False
    when unsure: the caller would end the process.
    """
    if sys.platform != "win32":
        return False
    asked = f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"
    try:
        answer = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", asked],
            capture_output=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    line = answer.stdout.decode("utf-8", errors="replace")
    return line.strip().casefold().endswith(" -embedding")


def shows_a_window(pid: int) -> bool:
    """Has this process a window a person can see? True when unsure.

    This tool keeps its own instance invisible, so a visible window means
    the analyst has something open in it, or is being asked something and
    can answer.
    """
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        found: list[int] = []

        @ctypes.WINFUNCTYPE(  # type: ignore[attr-defined, untyped-decorator]
            ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p
        )
        def visit(window: int, _param: int) -> int:
            owner = ctypes.c_ulong()
            handle = ctypes.c_void_p(window)
            user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
            if owner.value == pid and user32.IsWindowVisible(handle):
                found.append(window)
            return 1

        # Zero is a list that was not read to its end, and an error inside
        # ``visit`` ends it early too.
        if not user32.EnumWindows(visit, None):
            return True
        return bool(found)
    except Exception:  # noqa: BLE001 — unsure is a yes here
        return True


def _run_by_us(app: Any, given_up: threading.Event) -> bool | None:
    """Does Project say that no person started this instance?

    None when it never answered, or when nobody is waiting any more. That
    is not a no.
    """
    deadline = time.monotonic() + ANSWER_SECONDS
    while True:
        try:
            answer = safe_get(app, "UserControl")
        except ProjectBusyError:
            return None
        if isinstance(answer, (bool, int)):
            return not answer
        if given_up.is_set() or time.monotonic() >= deadline:
            return None
        time.sleep(_POLL_SECONDS)


def run_exclusively(  # noqa: UP047 — the launcher accepts Python 3.11
    work: Callable[[Callable[[str], Any]], T],
    dispatch: Callable[[str], Any],
    *,
    timeout: float = PARSE_TIMEOUT_SECONDS,
    exit_wait: float = EXIT_WAIT_SECONDS,
    list_pids: Callable[[], frozenset[int]] = running_project_pids,
    end_process: Callable[[int], None] = end_project_process,
    in_view: Callable[[int], bool] = shows_a_window,
    by_automation: Callable[[int], bool] = started_by_automation,
) -> T:
    """Run ``work`` with sole use of a Project instance it starts itself.

    ``work`` receives a ``dispatch`` to use in place of the one given
    here. It runs on its own thread, so COM is initialised and torn down
    there and this thread can stop waiting for it.
    """
    global _stranded
    if not _LOCK.acquire(timeout=timeout):
        raise ProjectBusyError(_QUEUED_TOO_LONG)
    started: set[int] = set()
    asked = threading.Event()
    given_up = threading.Event()
    try:
        if _stranded is not None and _stranded.is_alive():
            raise ProjectBusyError(_STRANDED)
        _stranded = None
        if _silent_because is not None and time.monotonic() < _silent_until:
            raise copy.copy(_silent_because)  # its text and its reason, not its traceback
        if list_pids():
            raise ProjectBusyError(_ALREADY_OPEN)

        def only_process() -> frozenset[int]:
            try:
                now = list_pids()
            except ProjectBusyError:
                return frozenset()
            # Two processes means one of them is not ours, and there is no
            # telling which. Then none may be ended.
            return now if len(now) == 1 else frozenset()

        def end_unseen(pids: Iterable[int]) -> None:
            for pid in pids:
                if not in_view(pid):
                    end_process(pid)

        def end_unanswering() -> None:
            # Project never said whose it is, so Windows is asked. The
            # analyst may have started it a moment before this read did.
            end_unseen(pid for pid in only_process() if by_automation(pid))

        def refuse_the_next_ones(because: ReadRefusedError) -> None:
            """For a few seconds, unless this read is itself over already."""
            global _silent_until, _silent_because
            if not given_up.is_set():
                _silent_until = time.monotonic() + _SILENT_SECONDS
                _silent_because = because

        def after_a_failed_launch() -> str:
            """End what it left, if that is certainly ours. Say what was done.

            None was running when this read looked, before it asked for
            one. So whatever runs now came since, and the rest of the rule
            is that there is one, that Windows says a program started it,
            and that nobody can see it. Raises nothing: the launch error is
            what the caller has to hear.
            """
            try:
                left = list_pids()
            except ProjectBusyError:
                return _LEFT_UNKNOWN
            if not left:
                return _LEFT_NOTHING
            if len(left) > 1:
                return _LEFT_SEVERAL
            (pid,) = left
            if not by_automation(pid) or in_view(pid):
                return _LEFT_ALONE
            if given_up.is_set():
                return _LEFT_UNKNOWN
            end_process(pid)
            went = wait_until_gone({pid}, exit_wait, list_pids)
            if went is None:
                return _LEFT_UNKNOWN
            return _LEFT_AND_ENDED if went else _LEFT_AND_STAYED

        def owned_dispatch(prog_id: str) -> Any:
            asked.set()
            began = time.monotonic()
            try:
                app = dispatch(prog_id)
            except ParserError:
                raise
            except Exception as exc:
                took = time.monotonic() - began
                # Once nobody is waiting, another read may have begun, and
                # what runs now may be its own or the analyst's.
                if given_up.is_set() or getattr(exc, "hresult", None) in _NOT_REGISTERED:
                    raise
                said = _NOT_STARTED.format(
                    code=failure_code(exc), seconds=took, left=after_a_failed_launch()
                )
                not_started = ProjectStartError(said, reason=failure_code(exc))
                refuse_the_next_ones(not_started)
                raise not_started from exc
            ours = _run_by_us(app, given_up)
            if ours is None:
                refusal = ProjectBusyError(_NO_ANSWER)
                if not given_up.is_set():
                    end_unanswering()
                    refuse_the_next_ones(refusal)
                raise refusal
            if not ours:
                # Opened by the analyst between the check and here.
                raise ProjectBusyError(_ALREADY_OPEN)
            if given_up.is_set():
                # Project took longer to start than the whole deadline.
                # The caller has gone, and another read may have begun.
                app.Quit(0)  # pjDoNotSave
                raise ProjectTimeoutError(_TIMED_OUT)
            started.update(only_process())
            return app

        outcome: list[tuple[T | None, BaseException | None]] = []

        def target() -> None:
            try:
                outcome.append((work(owned_dispatch), None))
            except BaseException as exc:  # noqa: BLE001 — re-raised by the caller
                outcome.append((None, exc))

        worker = threading.Thread(target=target, name="msproject-read", daemon=True)
        worker.start()
        deadline = time.monotonic() + timeout
        try:
            # In short waits, because Windows does not let Ctrl+C into a
            # long one.
            while worker.is_alive() and time.monotonic() < deadline:
                worker.join(_POLL_SECONDS)
        finally:
            if worker.is_alive():
                given_up.set()
                if started:
                    end_unseen(started)
                elif asked.is_set():
                    # Still starting. Left hidden, it would have every
                    # later read refused.
                    end_unanswering()
                worker.join(exit_wait)
                if worker.is_alive():
                    _stranded = worker
        if given_up.is_set():
            # A launch that failed while time ran out has the better reason.
            if outcome and isinstance(outcome[0][1], ProjectStartError):
                raise outcome[0][1]
            raise ProjectTimeoutError(_TIMED_OUT)

        _wait_for_exit(started, exit_wait, list_pids)
        value, failure = outcome[0]
        if failure is not None:
            raise failure
        return value  # type: ignore[return-value]
    finally:
        _LOCK.release()


def wait_until_gone(
    pids: set[int], limit: float, list_pids: Callable[[], frozenset[int]]
) -> bool | None:
    """Have ``pids`` gone within ``limit`` seconds? None when nobody can look."""
    deadline = time.monotonic() + limit
    while True:
        try:
            if not pids & list_pids():
                return True
        except ProjectBusyError:
            return None
        if time.monotonic() >= deadline:
            return False
        time.sleep(_POLL_SECONDS)


def _wait_for_exit(
    pids: set[int], limit: float, list_pids: Callable[[], frozenset[int]]
) -> None:
    """Wait for ``pids`` to go. A process that stays is left alone.

    It is not ended here: Project may have stayed because the analyst
    opened a file into it, and their work is worth more than the next
    read. That read is refused with an explanation instead.
    """
    if pids:
        wait_until_gone(pids, limit, list_pids)


__all__ = [
    "ANSWER_SECONDS",
    "EXIT_WAIT_SECONDS",
    "PARSE_TIMEOUT_SECONDS",
    "PROJECT_IMAGE_NAME",
    "end_project_process",
    "run_exclusively",
    "running_project_pids",
    "shows_a_window",
    "started_by_automation",
    "wait_until_gone",
]
