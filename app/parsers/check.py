"""Say what Microsoft Project does with one ``.mpp``.

Run on the workstation, with Project closed, from the repository folder::

    .\\.venv\\Scripts\\python.exe -m app.parsers.check

With ``--compare`` it then prints ten tasks as the reader read them, to hold
against Project's own window (:mod:`app.parsers.compare_rows`). That part
has the file's dates in it and is not for pasting; it says so.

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
from collections.abc import Callable
from contextlib import suppress
from importlib import metadata
from pathlib import Path
from typing import Any

from app.config import Config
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
    MPOpenError,
    ParserError,
    ProjectTimeoutError,
    ReadRefusedError,
    reason_of,
)
from app.parsers.msproject_session import PARSE_TIMEOUT_SECONDS, run_exclusively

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


def _reads(copy: Path, *, compare: bool = False) -> None:
    print("Reading all of it. This can take many minutes. Ctrl+C stops it.", flush=True)
    began = time.monotonic()
    timings: dict[str, float] = {}
    schedule = parse_mpp(
        copy, strict_links=False, timeout=_WHOLE_READ_SECONDS, timings=timings
    )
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
    print(_agreement(schedule))
    if took > PARSE_TIMEOUT_SECONDS:
        print(f"The tool itself gives up after {PARSE_TIMEOUT_SECONDS:.0f} s.")
    if compare:
        print(
            "\nSTOP COPYING HERE. What follows is from the file. Compare it with "
            "Microsoft Project yourself and do not paste it anywhere."
        )
        for line in rows(schedule):
            print(line)


def _check(copy: Path, original: Path, *, compare: bool = False) -> bool:
    if _opens("a copy, as the reader does it", copy, OPEN_OPTIONS):
        _reads(copy, compare=compare)
        return True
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
    """0 when the file was read, 1 when it was not."""
    given = list(sys.argv[1:] if argv is None else argv)
    compare = "--compare" in given
    given = [argument for argument in given if argument != "--compare"]
    # The same kind of name in the same folder the reader is given.
    copy = Path(Config.UPLOAD_ROOT) / uuid.uuid4().hex / f"{uuid.uuid4().hex}.mpp"
    try:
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
        return 0 if _check(copy, original.resolve(), compare=compare) else 1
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
