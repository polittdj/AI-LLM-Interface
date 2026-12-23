"""Say what Microsoft Project does with one ``.mpp``.

Run on the workstation, with Project closed, from the repository folder::

    .\\.venv\\Scripts\\python.exe -m app.parsers.check

With ``--compare`` it then prints ten tasks as the reader read them, to hold
against Project's own window (:mod:`app.parsers.compare_rows`), and the
calendars that tasks follow, as the model is given them. That part
has the file's dates in it and is not for pasting; it says so.

With ``--drill`` it reads nothing. It starts a hidden Project, says that the
launch failed when it did not, and shows what the clean-up after a failed
launch then does to a real process: the one thing no test can show, and no
real failure can be asked for.

With ``--withhold-a-row`` it reads the file once more, through a stand-in for
Project's task table that answers nothing for one row that holds a task. That
read must be refused. It shows on a real file that a lost row is noticed.

It exists because the only machine with Microsoft Project is not the one
this tool is written on. It opens a copy as the reader does. If that works
it reads the whole file and prints the counts and the time. If it is
refused, it tries the original file and then the fewest options, and at
last lets Project show its own message.

The rest of the output is meant to be pasted into a conversation. It is made of fixed
sentences, numbers and exception class names, so it carries no file name,
folder, user name or task name. Project's own error text can name any of
them and is not printed.
"""

from __future__ import annotations

import getpass
import logging
import os
import platform
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterable
from contextlib import suppress
from importlib import metadata
from pathlib import Path
from typing import Any

from app.config import Config
from app.documents.schedule_text import schedule_sections
from app.documents.scratch import discard
from app.engine import compute_cpm
from app.engine.project_result import (
    compare_critical,
    result_from_project,
    undated_work,
    without_summaries,
)
from app.models import Schedule
from app.parsers import com_parser
from app.parsers._com_helpers import failure_code, safe_get
from app.parsers.com_parser import OPEN_OPTIONS, MPProjectParser, parse_mpp
from app.parsers.compare_rows import rows
from app.parsers.exceptions import (
    IncompleteReadError,
    MPOpenError,
    ParserError,
    ProjectStartError,
    ProjectTimeoutError,
    ReadRefusedError,
    reason_of,
)
from app.parsers.msproject_session import (
    EXIT_WAIT_SECONDS,
    PARSE_TIMEOUT_SECONDS,
    end_project_process,
    run_exclusively,
    running_project_pids,
    shows_a_window,
    started_by_automation,
    wait_until_gone,
)
from app.parsers.read_check import block, shortfall, verdict

# openPool stays: without it Project may ask about a resource pool on a
# window nobody can see.
_FEWEST = {name: OPEN_OPTIONS[name] for name in ("ReadOnly", "openPool")}
_AT_THE_SCREEN_SECONDS = 1800.0
_WHOLE_READ_SECONDS = 3600.0


def _said(exc: ParserError) -> str:
    return str(exc) if isinstance(exc, ReadRefusedError) else reason_of(exc)


def _opens(
    label: str,
    path: Path,
    options: dict[str, Any],
    *,
    visible: bool = False,
    timeout: float = PARSE_TIMEOUT_SECONDS,
) -> bool:
    """One attempt, in a Project of its own, on one line.

    Raises when Project itself is the trouble and not this way of asking.
    """

    def work(dispatch: Callable[[str], Any]) -> str:
        with (
            MPProjectParser(dispatch=dispatch, sweep=lambda: None, visible=visible) as parser,
            parser.opened(path, options) as project,
        ):
            app = parser._app
            return (
                f"OPENED, {safe_get(safe_get(project, 'Tasks'), 'Count')} rows, by "
                f"Microsoft Project {safe_get(app, 'Version')} build {safe_get(app, 'Build')}"
                + (
                    ", automatic leveling switched off for the read"
                    if parser.leveling_was_on
                    else ""
                )
            )

    print(f"- {label}: ", end="", flush=True)
    began = time.monotonic()
    opened = False
    try:
        said = run_exclusively(work, com_parser._default_dispatch, timeout=timeout)
        opened = True
    except (MPOpenError, ProjectTimeoutError) as exc:
        said = f"NOT OPENED, {_said(exc)}"
    print(f"{said} ({time.monotonic() - began:.0f} s)", flush=True)
    return opened


def _agreement(schedule: Schedule) -> str:
    """How far this tool's own critical path is Project's, as counts."""
    if schedule.tasks_with_unread_links:
        # The file was read without them, so a difference would be ours.
        return "Critical path: not compared, because links were left out."
    project = result_from_project(schedule)
    if project is None:
        return (
            f"Critical path: not compared. Project did not give slack and dates for "
            f"every task; {len(undated_work(schedule))} unfinished tasks lack a date."
        )
    own = compute_cpm(without_summaries(schedule))
    found = compare_critical(schedule, project, own)
    return (
        f"Critical path: Project and this tool's own calculation disagree on "
        f"{len(found.differing)} of {found.compared} unfinished tasks."
    )


def _show(lines: Iterable[str]) -> None:
    print("\n".join(lines))


def _reads(copy: Path) -> Schedule:
    print("Reading all of it. This can take many minutes. Ctrl+C stops it.", flush=True)
    began = time.monotonic()
    timings: dict[str, float] = {}
    try:
        schedule = parse_mpp(
            copy, strict_links=False, timeout=_WHOLE_READ_SECONDS, timings=timings
        )
    except IncompleteReadError as exc:
        # As far as the read got. The sentence alone says that something is
        # missing; these say where to look.
        _show(block(exc.read_check))
        print(f"NOT READ IN FULL: {exc.reason}")
        raise
    took = time.monotonic() - began
    print(
        f"READ in {took:.0f} s: {len(schedule.tasks)} tasks, "
        f"{len(schedule.relations)} links, {len(schedule.resources)} resources, "
        f"{sum(not task.is_active for task in schedule.tasks)} inactive, "
        f"{len(schedule.reader_notes)} notes on what could not be read, about "
        f"{len(schedule.reader_summary)} kinds of thing, "
        f"{len(schedule.tasks_with_unread_links)} tasks with a link left out."
    )
    for part, seconds in timings.items():
        print(f"  {part}: {seconds:.1f} s")
    print(f"  resource assignments read: {len(schedule.assignments)}")
    print(f"  tasks delayed by leveling: {len(schedule.tasks_delayed_by_leveling)}")
    print(
        f"  tasks with a Stop date: {sum(task.stop is not None for task in schedule.tasks)}; "
        f"with a Resume date: {sum(task.resume is not None for task in schedule.tasks)}"
    )
    if schedule.read_check is not None:
        _show([*block(schedule.read_check), verdict(schedule.read_check)])
    print(_agreement(schedule))
    if took > PARSE_TIMEOUT_SECONDS:
        print(f"The tool itself gives up after {PARSE_TIMEOUT_SECONDS:.0f} s.")
    return schedule


class _OneRowShort:
    """Project's task table, answering nothing for the first row with a task.

    It is what the reader would meet if Project lost a row without a word.
    """

    def __init__(self, table: Any) -> None:
        self._table = table
        self._row: int | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._table, name)

    def Item(self, row: int, /) -> Any:
        item = self._table.Item(row)
        if item is None or self._row not in (None, row):
            return item
        self._row = row
        return None


class _ProjectOneRowShort:
    """The open project as it is, but for its task table."""

    def __init__(self, project: Any) -> None:
        self._project = project

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._project, name)
        return _OneRowShort(found) if name == "Tasks" and found is not None else found


def _withholds_a_row(copy: Path) -> bool:
    """Was the read refused, and for the row that was withheld?"""
    print(
        "Proving the check: reading again with one task row withheld from the reader. "
        "This read must be refused.",
        flush=True,
    )

    def work(dispatch: Callable[[str], Any]) -> None:
        with (
            MPProjectParser(
                dispatch=dispatch, sweep=lambda: None, strict_links=False
            ) as parser,
            parser.opened(copy) as project,
        ):
            parser._extract_schedule(_ProjectOneRowShort(project))

    try:
        run_exclusively(
            work, com_parser._default_dispatch, timeout=_WHOLE_READ_SECONDS
        )
    except IncompleteReadError as exc:
        missing = shortfall(exc.read_check)
        if missing and exc.reason.startswith(missing):
            print(f"REFUSED, AS IT SHOULD BE: {exc.reason}")
            return True
        print(f"REFUSED, BUT NOT FOR THE MISSING ROW: {exc.reason}")
        return False
    print("THE CHECK DID NOT CATCH A MISSING ROW. Paste all of this.")
    return False


def _check(copy: Path, original: Path, *, compare: bool = False, withhold: bool = False) -> bool:
    if _opens("a copy, as the reader does it", copy, OPEN_OPTIONS):
        schedule = _reads(copy)
        good = not withhold or _withholds_a_row(copy)
        if compare:
            print(
                "\nSTOP COPYING HERE. What follows is from the file. Compare it with "
                "Microsoft Project yourself and do not paste it anywhere."
            )
            _show(rows(schedule))
            # Beside Project's Change Working Time window (Project tab).
            print()
            _show(
                section.text
                for section in schedule_sections(schedule, reader="")
                if section.label == "Calendars"
            )
        return good
    others = [
        _opens("the original file", original, OPEN_OPTIONS),
        _opens("a copy, with the fewest options", copy, _FEWEST),
    ]
    if not any(others):
        print(
            "Nothing opened it. Microsoft Project will now show itself, so that it "
            "can say why.\nPhotograph only its message, cover any file, folder or "
            "person's name in the picture, then close the message."
        )
        _opens(
            "a copy, with Project showing",
            copy,
            OPEN_OPTIONS,
            visible=True,
            timeout=_AT_THE_SCREEN_SECONDS,
        )
    return False


def _remove(copy: Path) -> None:
    """Delete the copy, and wait for the person when Project still has it."""
    with suppress(EOFError, KeyboardInterrupt):
        for _ in range(5):
            if discard(copy):
                shutil.rmtree(copy.parent, ignore_errors=True)
                return
            input("Close Microsoft Project, then press Enter here: ")
    # Named without its path, which has the user name in it.
    where = (
        "the folder that UPLOAD_ROOT names"
        if os.environ.get("UPLOAD_ROOT")
        else "the asas_uploads folder of your %TEMP% folder"
    )
    print(
        "A copy of the schedule could not be deleted. Delete it yourself: it is in "
        f"{where}."
    )


class _PretendFailure(Exception):
    """What the drill raises in place of Windows, after a launch that worked."""


def _drill() -> bool:
    """The clean-up after a failed launch, on a real hidden Project of our own.

    Everything but the failure is what a read runs: the same session, the
    same questions to Windows, the same ending by process id.
    """
    print(
        "Drill: this starts a hidden Microsoft Project of this tool's own, opens no "
        "file and changes no setting. Then it acts as if the start had failed.",
        flush=True,
    )
    held: list[Any] = []
    really_started = False
    ended: list[int] = []
    asked_to_quit = False
    counts: list[int] = []
    answers: dict[str, bool] = {}

    def dispatch(prog_id: str) -> Any:
        # Held, or a Project nobody refers to may leave before it is looked at.
        nonlocal really_started
        held.append(com_parser._default_dispatch(prog_id))
        really_started = True
        raise _PretendFailure

    def let_go() -> None:
        # What the clean-up left alone is still this drill's to close, if
        # Project itself says that no person is using it.
        nonlocal asked_to_quit
        if held and not ended and safe_get(held[0], "UserControl") in (False, 0):
            asked_to_quit = True
            with suppress(Exception):
                held[0].Quit(0)  # pjDoNotSave
        # Before COM is taken down: a release after that is an error.
        held.clear()
        com_parser._default_co_uninitialize()

    def list_pids() -> frozenset[int]:
        found = running_project_pids()
        counts.append(len(found))
        return found

    # The first answer is printed. What is returned is always the answer for
    # the process that was asked about.
    def by_automation(pid: int) -> bool:
        answer = started_by_automation(pid)
        answers.setdefault("started for a program", answer)
        return answer

    def in_view(pid: int) -> bool:
        answer = shows_a_window(pid)
        answers.setdefault("showing a window", answer)
        return answer

    def end_process(pid: int) -> None:
        ended.append(pid)
        end_project_process(pid)

    def work(owned: Callable[[str], Any]) -> None:
        with MPProjectParser(
            dispatch=owned, sweep=lambda: None, co_uninitialize=let_go
        ) as parser:
            parser.start()

    said = ""
    try:
        run_exclusively(
            work,
            dispatch,
            list_pids=list_pids,
            end_process=end_process,
            in_view=in_view,
            by_automation=by_automation,
        )
    except ProjectStartError as exc:
        said = str(exc)
    if not said:
        print("DRILL NOT RUN: the start was not taken for a failed one.")
        return False
    print(f"  Project processes before: {counts[0]}")
    print(f"  Project processes after the start: {counts[1] if len(counts) > 1 else 'unknown'}")
    for question in ("started for a program", "showing a window"):
        answer = {True: "yes", False: "no", None: "not asked"}[answers.get(question)]
        print(f"  {question}: {answer}")
    if asked_to_quit:
        print("  left alone by the clean-up, so this drill asked it to quit")
        wait_until_gone(set(running_project_pids()), EXIT_WAIT_SECONDS, running_project_pids)
    now = len(running_project_pids())
    print(f"  Project processes now: {now}")
    print(f"  An analyst would have read: {said}")
    if not really_started:
        print("THE START REALLY FAILED. This was no drill. Paste all of this.")
        return False
    good = counts[:2] == [0, 1] and now == 0 and "This tool ended the hidden" in said
    print("DRILL DONE: as expected." if good else "DRILL NOT AS EXPECTED. Paste all of this.")
    return good


def _versions() -> str:
    def ask(what: Callable[[], str]) -> str:
        try:
            return what()
        except Exception:  # noqa: BLE001 — a missing version is not worth a failure
            return "unknown"

    commit = ask(
        lambda: subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    )
    pywin32 = ask(lambda: metadata.version("pywin32"))
    return f"Commit {commit}, Python {platform.python_version()}, pywin32 {pywin32}"


def main(argv: list[str] | None = None) -> int:
    """0 when the file was read, and what was asked to be proven was; else 1."""
    given = list(sys.argv[1:] if argv is None else argv)
    asked = {name for name in ("--compare", "--drill", "--withhold-a-row") if name in given}
    given = [argument for argument in given if argument not in asked]
    # The same kind of name in the same folder the reader is given.
    copy = Path(Config.UPLOAD_ROOT) / uuid.uuid4().hex / f"{uuid.uuid4().hex}.mpp"
    try:
        if "--drill" in asked:
            print(_versions())
            return 0 if _drill() else 1
        # Not echoed: the path would be the first line of what gets pasted.
        typed = given[0] if given else getpass.getpass(
            "Drag the .mpp file onto this window, then press Enter. "
            "Nothing appears when you drop it: "
        )
        original = Path(typed.strip().strip("\"'"))
        if original.suffix.lower() != ".mpp" or not original.is_file():
            print("That is not an .mpp file on this computer.")
            return 1
        payload = original.read_bytes()
        print(f"{_versions()}, file of {len(payload):,} bytes")
        copy.parent.mkdir(parents=True)
        copy.write_bytes(payload)
        good = _check(
            copy,
            original.resolve(),
            compare="--compare" in asked,
            withhold="--withhold-a-row" in asked,
        )
        return 0 if good else 1
    except KeyboardInterrupt:
        print("\nStopped.")
    except ParserError as exc:
        print(f"\nSTOPPED ({type(exc).__name__}): {_said(exc)}")
    except Exception as exc:  # noqa: BLE001 — a traceback would print the path
        print(f"\nFAILED ({failure_code(exc)}).")
    finally:
        _remove(copy)
    return 1


if __name__ == "__main__":
    # What the reader warns about is counted in the lines above.
    logging.getLogger("app.parsers").setLevel(logging.CRITICAL)
    sys.exit(main())
