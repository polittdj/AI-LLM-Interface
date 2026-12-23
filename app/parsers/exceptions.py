"""Parser-layer exception hierarchy.

The Milestone 3 COM adapter raises one of the typed errors below at
every documented failure mode rather than leaking ``pywintypes`` /
``OSError`` / ``AttributeError`` to its callers. Downstream layers
(the upload route, the CPM engine, the manipulation engine) catch on
``ParserError`` and surface a specification-grade message to the
analyst per the Milestone 13 tool-to-user voice (``CLAUDE.md §8``).

An error's *message* may carry the file path, with the Windows user name
in it, and fragments of file content, so it stays off the screen and out
of the log. Its ``reason`` may be shown and logged: see
:class:`ParserError`.
"""

from __future__ import annotations

from app.models.read_check import ReadCheck


class ParserError(Exception):
    """Root of the parser exception tree.

    Catching ``ParserError`` is the supported way for upstream Flask
    routes to recognize any parse-time failure without depending on
    the COM library being importable on the caller's platform (the
    parser is the only module that imports ``win32com``; see audit
    H7).

    ``reason`` says which step failed: sentences fixed in this package,
    exception class names, numeric codes and UniqueIDs, never a path and
    never file content. Until 2026-12-22 there was nothing of the kind,
    and four different failures to open a file reached the analyst as one
    sentence guessing at three causes (``HANDOFF.md §8.1ao``).
    """

    def __init__(self, *args: object, reason: str = "") -> None:
        super().__init__(*args)
        self.reason = reason


class COMUnavailableError(ParserError):
    """Raised when the Microsoft Project COM server cannot be reached.

    Triggered when ``pywin32`` is not installed (non-Windows hosts,
    Linux CI runners) or when ``win32com.client.Dispatch`` raises
    because MS Project is not registered with the OS. The message is
    deliberately actionable — the analyst is told that MS Project must
    be installed locally on the same workstation per
    ``mpp-parsing-com-automation §1`` and ``CLAUDE.md §7``.
    """


class MPOpenError(ParserError):
    """Raised when Microsoft Project did not open the file.

    Distinct from :class:`CorruptScheduleError`, where the file opened
    and its contents could not be read. Four things end here, and
    ``reason`` says which: the call raised, the file was not on disk, the
    call answered ``False``, or another file was active afterwards.
    """


class CorruptScheduleError(ParserError):
    """Raised when MS Project opens the file but extraction fails.

    Covers two distinct cases: (a) MS Project surfaces a COM error
    while iterating tasks / relations / resources, and (b) the
    parser detects a structural defect (for example, a predecessor
    string that points at a Task ID with no matching task) that makes
    the schedule unsafe to forward to the CPM engine. The originating
    error class is preserved as ``__cause__`` so the analyst can read
    the underlying MS Project diagnostic.
    """


class IncompleteReadError(CorruptScheduleError):
    """Raised when something Microsoft Project lists could not be read.

    A row, a resource, an assignment or a value. The operator decided on
    2026-12-22 and 2026-12-23 that such a file is refused and not shown
    with a part missing (``docs/STATE/READER-UNIT-DESIGN.md``).
    ``read_check`` holds the counts as far as the read got.
    """

    def __init__(self, *args: object, reason: str = "", read_check: ReadCheck) -> None:
        super().__init__(*args, reason=reason)
        self.read_check = read_check


class UnsupportedVersionError(ParserError):
    """Raised when the file format pre-dates the supported COM surface.

    Reserved for the case where MS Project agrees to open the file
    but the parser detects a vintage (pre-Project 2010, MPX export,
    etc.) that lacks fields the forensic engine requires. Phase 1
    treats this as fail-fast — the parser does not attempt a
    "best-effort" parse on unsupported vintages.
    """


class ReadRefusedError(ParserError):
    """Root of the refusals whose text is written for the analyst.

    Every other parser error can carry a path or file content, so its
    text stays off the screen. These are fixed sentences that say what to
    do, and a surface may show them as they are.
    """


class ProjectBusyError(ReadRefusedError):
    """Raised when Microsoft Project is not free to be driven.

    The analyst has it open, another read is still running, or neither
    could be ruled out. The message is a fixed sentence written for the
    analyst; it carries no path and no file content.
    """


class ProjectStartError(ReadRefusedError):
    """Raised when Windows could not start Microsoft Project.

    Not :class:`COMUnavailableError`: Project is registered on the machine,
    and the launch failed. The message is made of fixed sentences, the
    error's class and number and the seconds it took, and says what became
    of a process the attempt left behind.
    """


class ProjectTimeoutError(ReadRefusedError):
    """Raised when Microsoft Project does not finish before the deadline.

    Usually a prompt on a window nobody can see. The message is a fixed
    sentence written for the analyst; it carries no path and no file
    content.
    """


class MacroSecurityError(ReadRefusedError):
    """Raised when Microsoft Project would not turn macros off.

    The file is not opened. A project can carry code that runs when it is
    opened, and the file came from someone else.
    """


class LevelingError(ReadRefusedError):
    """Raised when Microsoft Project would not stop leveling by itself.

    With that setting on, opening a file moves its tasks. The dates and
    slack read afterwards are not the file's.
    """


def reason_of(exc: BaseException) -> str:
    """The part of a failure that may be shown, or "" when there is none.

    Only a :class:`ParserError` makes that promise. Python's own
    ``UnicodeError`` also has a ``reason``, and other libraries put
    whatever they like in theirs.
    """
    return exc.reason if isinstance(exc, ParserError) else ""
