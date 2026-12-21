"""The check made before a parse: is Microsoft Project already running?

Skill §6 ordering invariant #1 (``mpp-parsing-com-automation``) asks for
a sweep of leftover Project processes before every parse, because a
Python crash between ``FileOpen`` and ``app.Quit()`` can leave a hidden
one holding a lock on the file. That sweep was
``taskkill /F /IM MSPROJECT.EXE``, and it never ended anything:
Microsoft Project's executable is ``WINPROJ.EXE``.

Correcting the name would have been worse than leaving it wrong. The
sweep ends **every** copy of Project, and it cannot tell a leftover from
the schedule the analyst has open with an hour of unsaved work in it.
Nor can the parser: if COM hands it the analyst's own session, the
``Quit`` that ends a parse ends that session. So this module asks, and
never kills. A leftover is reported the same way as an open session,
with how to end it by hand.

``taskkill`` and ``tasklist`` are Windows-only. On any other platform
the check is a no-op; the parser then fails with
:class:`~app.parsers.exceptions.COMUnavailableError` anyway. It reads
process names only, so no CUI flows through this module.
"""

from __future__ import annotations

import subprocess
import sys
import time

from app.parsers.exceptions import ProjectInUseError

#: Microsoft Project's process image name. Not ``MSPROJECT.EXE``.
PROJECT_IMAGE_NAME = "WINPROJ.EXE"

#: How long after this tool quits Project a running copy is taken to be
#: that one, still on its way out. ``Quit`` returns before the process
#: has ended, so the second of two files read in a row would otherwise be
#: refused because of the first.
EXIT_GRACE_SECONDS = 10.0

_POLL_SECONDS = 0.5

_quit_at: float | None = None


def note_project_quit() -> None:
    """Record that this tool has just told its own Project to quit."""
    global _quit_at
    _quit_at = time.monotonic()


def _is_running() -> bool:
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {PROJECT_IMAGE_NAME}", "/FO", "CSV", "/NH"],
            check=True,
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ProjectInUseError(
            "Could not check whether Microsoft Project is running, so the "
            "file was not opened: reading it could close a schedule you "
            "have open."
        ) from exc
    return PROJECT_IMAGE_NAME.lower().encode("ascii") in result.stdout.lower()


def require_project_closed() -> None:
    """Raise :class:`ProjectInUseError` unless Project is not running.

    Refuses at once unless this tool quit a copy of its own a moment ago.
    A check that fails counts as "may be running", because the loss it
    guards against cannot be undone.
    """
    if sys.platform != "win32":
        return
    while _is_running():
        if _quit_at is None or time.monotonic() - _quit_at >= EXIT_GRACE_SECONDS:
            raise ProjectInUseError(
                "Microsoft Project is running. Save your work, close Project "
                "and try again: reading a file uses Project, and could close "
                "the schedule you have open. If no Project window is open, a "
                f"hidden copy was left behind; end {PROJECT_IMAGE_NAME} in "
                "Task Manager."
            )
        time.sleep(_POLL_SECONDS)


__all__ = [
    "EXIT_GRACE_SECONDS",
    "PROJECT_IMAGE_NAME",
    "note_project_quit",
    "require_project_closed",
]
