"""Microsoft Project ``.mpp`` parser via ``win32com`` COM automation.

This module is the **only** place in the application that imports
``win32com`` (audit H7 / AC A7). Every other module — the CPM
engine, the DCMA metric modules, the NASA overlay, the comparator,
the manipulation engine, the AI backend, the Flask routes —
consumes :class:`app.models.Schedule` produced here and stays
parser-agnostic.

Design contract
===============

The parser opens an ``.mpp`` file **read-only** (Gotcha 9), walks
the MS Project COM object graph, and returns a fully-validated
:class:`Schedule`. It never mutates the source file; it never
retains state between calls; it closes and releases every COM
object on every exit path (Gotcha 8).

UniqueID is the sole task identity (BUILD-PLAN §2.7,
``mpp-parsing-com-automation §5``). ``Task.ID`` is captured for UI
display only. The MS Project predecessor string references Task IDs,
not UniqueIDs — the parser builds an ``id_map`` on the first task
pass and translates in a second pass (parser gotcha P6).

Parser gotcha chosen behaviors
------------------------------

* **P7 — unknown Task ID in a predecessor string.** The parser
  raises :class:`CorruptScheduleError`, halting the parse. The
  fail-fast posture matches "no analysis before parser validated"
  from ``mpp-parsing-com-automation §4``; the permissive alternative
  (skip with warning) would silently drop logic links and corrupt
  the CPM result.

* **P12 — blank rows.** ``Tasks.Item`` answers a blank row with
  nothing. That is the only row left out, and it is counted. Until
  2026-12-23 a row with no UniqueID, or with neither a name nor a
  duration, was dropped as well, and nothing said so.

* **P15 — large schedules.** The parser iterates by ``Tasks.Count``
  index, not by materializing the ``Tasks`` collection into Python,
  so COM round-trips stay O(N) in the task count.

Whole or refused
----------------

Every question to the open project goes through :meth:`MPProjectParser._asked`.
What Project still refuses at the last try refuses the file, and so does a
count that does not agree with Project's own
(:func:`app.parsers.read_check.shortfall`). What Project answered and the
model cannot hold as given is shown another way, noted and counted. The
operator's condition of 2026-12-22: every task row and every assignment is
read, none skipped, and each read shows it.

CUI discipline
--------------

Log lines emitted from this module carry file paths, counts, parse
duration, UniqueIDs and, when a read fails, the exception class, its
numbers and its ``reason`` — never task names, WBS labels, or
resource names (``cui-compliance-constraints §2d``). The parser
returns the model; the model carries CUI fields which are
sanitized by the Milestone 12 ``DataSanitizer`` before any AI
prompt is built.
"""

from __future__ import annotations

import logging
import math
import os
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from datetime import date, datetime
from enum import IntEnum
from pathlib import PureWindowsPath
from types import MethodType, TracebackType
from typing import Any, TypeVar

from app.models import (
    DATE_BEARING_CONSTRAINTS,
    Calendar,
    CalendarInUse,
    DaysThatDiffer,
    ReadCheck,
    Relation,
    Resource,
    ResourceAssignment,
    Schedule,
    SpecialWeek,
    Task,
    WorkingTime,
)
from app.models.enums import ConstraintType, ResourceType, TaskType
from app.parsers._com_helpers import (
    cast_minutes,
    coerce_datetime_to_utc,
    failure_code,
    map_constraint_type,
    map_resource_type,
    safe_get,
    when_free,
)
from app.parsers._predecessor_parser import (
    CalendarUnits,
    parse_predecessor_string,
)
from app.parsers.exceptions import (
    COMUnavailableError,
    CorruptScheduleError,
    IncompleteReadError,
    LevelingError,
    MacroSecurityError,
    MPOpenError,
    ParserError,
    ProjectBusyError,
    reason_of,
)
from app.parsers.msproject_session import PARSE_TIMEOUT_SECONDS, run_exclusively
from app.parsers.read_check import shortfall
from app.parsers.zombie_cleanup import sweep_orphan_msproject

_logger = logging.getLogger(__name__)

# Office's MsoAutomationSecurity and Project's PjPoolOpen and PjSaveType,
# by value: late-bound COM carries no type library to name them from.
_MACROS_FORCE_DISABLED = 3  # msoAutomationSecurityForceDisable
_MACROS_NOT_DISABLED = (
    "This tool could not turn macros off in Microsoft Project, so it did not "
    "open the file: a project can carry code that runs when it is opened. If "
    "you trust the file, open it in Microsoft Project yourself, use File > "
    "Save As > XML Format, and add the .xml file instead."
)
_LEVELING_NOT_OFF = (
    "This tool could not switch off automatic resource leveling in Microsoft "
    "Project, so it did not read the file: leveling moves tasks while the file "
    "opens, and the dates and slack would not be the file's own. In Microsoft "
    "Project, open Leveling Options on the Resource tab, choose Manual, click "
    "OK, and add the file again."
)
_DO_NOT_OPEN_POOL = 4  # pjDoNotOpenPool
_DO_NOT_SAVE = 0  # pjDoNotSave

OPEN_OPTIONS: dict[str, Any] = {
    "ReadOnly": True,
    "NoAuto": True,
    "openPool": _DO_NOT_OPEN_POOL,
    "IgnoreReadOnlyRecommended": True,
    "DoNotLoadFromEnterprise": True,
}
"""What every read asks of ``FileOpenEx``. ``app.parsers.check`` starts
from the same options, so what it tries first is what the reader does."""

# Everything FileOpenEx takes after the file name, in order
# (https://learn.microsoft.com/office/vba/api/project.application.fileopenex).
OPEN_ORDER = (
    "ReadOnly",
    "Merge",
    "TaskInformation",
    "Table",
    "Sheet",
    "NoAuto",
    "UserID",
    "DatabasePassWord",
    "FormatID",
    "Map",
    "openPool",
    "Password",
    "WriteResPassword",
    "IgnoreReadOnlyRecommended",
    "XMLName",
    "DoNotLoadFromEnterprise",
)

_METHODS = ("FileNew", "FileOpenEx", "FileClose", "Quit")
_TYPE_INFORMATION_SECONDS = 15.0
_OWNER_SECONDS = 5.0

# Task.Calendar is a string, and this text is its value when the task has
# no calendar of its own
# (https://learn.microsoft.com/office/vba/api/project.task.calendar).
_NO_TASK_CALENDAR = "None"

_REFUSED = object()
"""What :meth:`MPProjectParser._value` answers when Project would not."""

_COUNTED = {
    "Tasks": "rows in its task table",
    "Resources": "rows in its resource table",
    "BaseCalendars": "base calendars",
    "Assignments": "resource assignments",
    "Exceptions": "exceptions in a calendar",
    "WorkWeeks": "special work weeks in a calendar",
    "NumberOfTasks": "tasks it counts",
    "NumberOfResources": "resources it counts",
}
"""What each count is of, in the words of a refusal.

A closed set, because the words reach the screen and the log: a phrase
passed in by the caller could one day carry something from the file.
"""

_TABLES = {"Tasks": "task table", "Resources": "resource table"}

_KINDS = {
    "task": (" task(s)", "UID"),
    "resource": (" resource(s)", "Unique ID"),
    "resource assignment": (" resource assignment(s)", "on task UID"),
    "base calendar": (" base calendar(s)", "number"),
    "task calendar": (" task calendar(s)", "on task UID"),
    "project": ("the project", ""),
    "project calendar": ("the project's calendar", ""),
    "calendar in use": (" calendar(s) that tasks follow", "number"),
    "calendar day": (" calendar day(s)", "number"),
    "calendar exception": (" calendar exception(s)", "number"),
    "work week": (" special work week(s)", "number"),
    "work shift": (" work shift(s)", "number"),
}
"""What can hold a value, how many of them are written, and how each is named."""

_PATTERN = {
    1: ("Period",),  # pjDaily
    2: ("Month", "MonthDay"),  # pjYearlyMonthDay
    3: ("Month", "MonthPosition", "MonthItem"),  # pjYearlyPositional
    4: ("Period", "MonthDay"),  # pjMonthlyMonthDay
    5: ("Period", "MonthPosition", "MonthItem"),  # pjMonthlyPositional
    6: ("Period", "DaysOfWeek"),  # pjWeekly
    7: ("Period",),  # pjDayCount
}
"""What says when an exception repeats, by its ``Type``. The rest of its
properties are not asked for: a file can have two hundred holidays.
https://learn.microsoft.com/office/vba/api/project.pjexceptiontype"""

_FIELDS = {
    "Period": "period",
    "DaysOfWeek": "days_of_week",
    "MonthPosition": "month_position",
    "MonthItem": "month_item",
    "Month": "month",
    "MonthDay": "month_day",
}

_TIME = re.compile(r"(\d{1,2})[:.](\d{2})(?:[:.]\d{2})?(?:\s*([ap])\.?\s?m\.?)?", re.IGNORECASE)
"""A time as Project writes it, which is text in the form Windows is set to."""

_TRIES = 3
_AGAIN_SECONDS = 0.25
_VALUES_ASKED_AGAIN = 3
_ROWS_ASKED_AGAIN = 10
"""How many holders of one value, and how many rows, get all the tries.

A value Project refuses on every task would otherwise cost half a second for
each of them. Reading changes nothing in Project, so asking again is safe;
that it ever helps, other than while Project is busy, has not been seen.
"""

_GONE = frozenset(
    number - 2**32
    for number in (
        0x800706BA,  # RPC_S_SERVER_UNAVAILABLE
        0x80010108,  # RPC_E_DISCONNECTED
        0x80010007,  # RPC_E_SERVER_DIED
        0x80010012,  # RPC_E_SERVER_DIED_DNE
    )
)
"""Numbers that mean there is nobody left to ask again."""

_SCHEDULED_BY_PROJECT = frozenset(
    {"EarlyStart", "EarlyFinish", "LateStart", "LateFinish", "TotalSlack", "FreeSlack"}
)
"""If one of these could not be shown as given for one task, none of them are
used as Project's: the blank would read as a task with no slack."""

_UIDS_PER_NOTE = 400
"""UIDs one reader note names. The rest go in further notes, each saying
what it is about, so that no passage is a bare list of numbers."""

T = TypeVar("T")


class _HoursNotUnderstood(ValueError):
    """Project answered, and this tool cannot say what the answer means.

    The whole calendar is then "not read". A day whose hours were left out
    would read as a day off.
    """


def _minute_of_day(value: Any) -> int:
    """A shift's start or finish. Project answers "8:00 AM", as text."""
    if isinstance(value, datetime):
        return value.hour * 60 + value.minute
    found = _TIME.fullmatch(value.strip()) if isinstance(value, str) else None
    if found is None:
        raise _HoursNotUnderstood
    hour, minute, half = int(found[1]), int(found[2]), (found[3] or "").lower()
    if minute > 59 or hour > 23 or (half and not 1 <= hour <= 12):
        raise _HoursNotUnderstood
    if half:
        hour = hour % 12 + (12 if half == "p" else 0)
    return hour * 60 + minute


# ---------------------------------------------------------------------------
# Injection points for tests
# ---------------------------------------------------------------------------
#
# Tests monkey-patch the two callables below with ``FakeMSProjectApp``
# factories. Production code leaves them at their lazy-import defaults
# so ``win32com`` is not touched on Linux CI.


def _default_dispatch(prog_id: str) -> Any:
    """Lazy import of ``win32com.client.Dispatch``.

    Imported here rather than at module top so a ``COMUnavailableError``
    is raised at call time rather than at parser-module import time.
    The parser must be importable on Linux CI (no win32com available)
    per AC A2.
    """
    try:
        import win32com.client  # noqa: PLC0415 — intentional lazy import
    except ImportError as exc:
        raise COMUnavailableError(
            "win32com is not available on this host. "
            "Microsoft Project must be installed on the same "
            "workstation as the tool to parse .mpp files.",
            reason="the Windows automation package this tool uses is not installed",
        ) from exc
    return win32com.client.Dispatch(prog_id)


def _default_co_initialize() -> None:
    try:
        import pythoncom  # noqa: PLC0415
    except ImportError:
        # No-op on non-Windows — the subsequent Dispatch call will
        # surface COMUnavailableError with an actionable message.
        return
    pythoncom.CoInitialize()


def _default_co_uninitialize() -> None:
    try:
        import pythoncom  # noqa: PLC0415
    except ImportError:
        return
    pythoncom.CoUninitialize()


def _with_type_information(app: Any) -> Any:
    """``app`` wrapped again, now that Project answers.

    pywin32 asks for type information once, when it wraps an object, and
    Project refuses while it is starting. Without it every refusal reaches
    us as a bare ``AttributeError``, so "busy" cannot be told from "no such
    thing" and waited out.

    Any refusal is waited for here, whatever its number: pywin32 hid the
    one the workstation gave.
    """
    raw = getattr(app, "_oleobj_", None)
    if raw is None:
        return app
    deadline = time.monotonic() + _TYPE_INFORMATION_SECONDS
    while True:
        try:
            raw.GetTypeInfo()
            import win32com.client  # noqa: PLC0415

            return win32com.client.Dispatch(raw)
        except Exception:  # noqa: BLE001 — the calls work without it
            if time.monotonic() >= deadline:
                return app
        time.sleep(0.25)


def _has_a_folder(full_name: str | None) -> bool:
    """Is this the name of a saved file? An unsaved project's is a bare title.

    https://learn.microsoft.com/office/vba/api/project.project.fullname
    """
    return full_name is not None and ("\\" in full_name or "/" in full_name)


def _is_member(value: Any, enum: type[IntEnum]) -> bool:
    """Is this one of the numbers ``enum`` has a name for?"""
    try:
        return int(value) in {member.value for member in enum}
    except (TypeError, ValueError):
        return False


def _left_out() -> Any:
    """What stands for an optional argument that is not being given."""
    try:
        import pythoncom  # noqa: PLC0415
    except ImportError:
        return None
    return pythoncom.Empty


def open_arguments(options: dict[str, Any]) -> list[Any]:
    """``options`` as the arguments that follow the file name, in order.

    **By position, because names fail in two ways**, both reproduced with
    pywin32 312 on 2026-12-22 (``HANDOFF.md §8.1ao``):

    * An object wrapped while Project was still starting has no type
      information, for good, and takes no named argument at all: the first
      one raises ``TypeError`` and Project is never asked to open anything.
    * With type information, whatever nobody named is sent as
      ``pythoncom.Missing``, and ``PyIDispatch::InvokeTypes`` stops at the
      first one. ``Merge`` is never given, so every option after
      ``ReadOnly`` was dropped without an error.
    """
    last = max(OPEN_ORDER.index(name) for name in options)
    return [options.get(name, _left_out()) for name in OPEN_ORDER[: last + 1]]


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


class MPProjectParser(AbstractContextManager["MPProjectParser"]):
    """Context manager for reading one ``.mpp`` file via COM automation.

    Usage
    -----

    >>> with MPProjectParser() as parser:      # doctest: +SKIP
    ...     schedule = parser.parse("C:/Tool/schedules/baseline.mpp")

    The context manager guarantees that :meth:`close` runs even if
    :meth:`parse` raises, satisfying parser gotcha P14 (no orphaned
    MSPROJECT.EXE processes).

    Dependency injection
    --------------------

    The three ``_default_*`` callables above are overridable via
    constructor keyword arguments for tests. Production code leaves
    them at their defaults.
    """

    def __init__(
        self,
        *,
        dispatch: Any = None,
        co_initialize: Any = None,
        co_uninitialize: Any = None,
        sweep: Any = None,
        strict_links: bool = True,
        visible: bool = False,
    ) -> None:
        # Only for a person at the screen who wants to see what Project says.
        self._visible = visible
        self._dispatch = dispatch or _default_dispatch
        self._co_initialize = co_initialize or _default_co_initialize
        self._co_uninitialize = co_uninitialize or _default_co_uninitialize
        self._sweep = sweep or sweep_orphan_msproject
        # Strict is what the CPM engine needs: a link left out gives a
        # wrong critical path. A caller that only shows the schedule may
        # pass False, and each link left out is then in ``reader_notes``.
        self._strict_links = strict_links
        self._notes: list[str] = []
        # (kind of thing, what is said of it) -> which ones.
        self._noted: dict[tuple[str, str], list[int]] = defaultdict(list)
        # (kind of thing, property) -> how many, and the first error's code.
        self._refused: dict[tuple[str, str], int] = defaultdict(int)
        self._refusal_codes: dict[tuple[str, str], str] = {}
        self._given_up: dict[tuple[str, str], int] = defaultdict(int)
        self._not_as_given: set[str] = set()
        # A calendar's name -> the tasks that name it.
        self._followed_by: dict[str, list[int]] = defaultdict(list)
        self._unread_calendars: list[int] = []
        self._check = ReadCheck()
        # Seconds spent in each part of a read, for ``app.parsers.check``.
        self.timings: dict[str, float] = {}
        self._app: Any = None
        self._co_initialized: bool = False
        # True once the active project is not the file this parser opened.
        self._taken_over: bool = False
        # True once this parser has switched automatic leveling off, and so
        # has it to put back.
        self.leveling_was_on: bool = False
        # Name of the empty project that had to be made to do that.
        self._blank: str | None = None

    # -- context manager protocol -----------------------------------------

    def __enter__(self) -> MPProjectParser:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- lifecycle --------------------------------------------------------

    def close(self) -> None:
        """Release COM resources.

        Parser gotcha P14: ``Quit()`` inside a ``finally`` block is
        the only defense against a stray MSPROJECT.EXE holding a
        file lock on the ``.mpp`` after a crash. This method is
        idempotent; tests may call it multiple times safely.
        """
        app = self._app
        self._app = None
        if app is not None:
            try:
                # Quit exits the application, not one file. Unless
                # Project says plainly that nobody else is using this
                # instance, it may be the analyst's.
                ours = self._is_ours(app)
                self._put_leveling_back(app, ours)
                if ours:
                    # The default asks about unsaved projects, on a
                    # window nobody can see.
                    when_free(lambda: app.Quit(_DO_NOT_SAVE))
            except Exception:  # noqa: BLE001 — COM cleanup must not re-raise
                _logger.debug("MSProject.Application.Quit raised; suppressed", exc_info=True)
        if self._co_initialized:
            try:
                self._co_uninitialize()
            except Exception:  # noqa: BLE001
                _logger.debug("CoUninitialize raised; suppressed", exc_info=True)
            self._co_initialized = False

    def _is_ours(self, app: Any) -> bool:
        """Is this instance still ours to close files in and to quit?

        Asked again while there is no answer: a hidden Project left behind
        has every later read refused.
        """
        deadline = time.monotonic() + _OWNER_SECONDS
        while not self._taken_over:
            answer = safe_get(app, "UserControl")
            if answer is not None or time.monotonic() >= deadline:
                return answer is False
            time.sleep(0.25)
        return False

    def _is_active(self, abs_path: str) -> bool:
        """Is the file this parser opened the one Project has active?

        ``FileClose`` takes no file: it closes the active project, and
        ``Save=0`` discards its changes. If the analyst opened something
        into this instance during a read, that is what it would close.
        Compared by name without extension, because the folder may come
        back in its long or its short form.
        """
        full_name = self._active_name()
        if full_name is None:
            return True
        return (
            PureWindowsPath(full_name).stem.casefold()
            == PureWindowsPath(abs_path).stem.casefold()
        )

    def start(self) -> Any:
        """Start Project, unattended and with macros off, opening nothing.

        Raises :class:`COMUnavailableError` or :class:`MacroSecurityError`.
        """
        # Skill §6 ordering invariant #1: orphan MSPROJECT.EXE sweep
        # runs BEFORE CoInitialize. No-op on non-Windows; secondary
        # defense to the mandatory finally-Quit() in close().
        self._sweep()

        # ------------------------------------------------------------
        # P1 — COM unavailable: dispatch raises COMUnavailableError.
        # ------------------------------------------------------------
        self._co_initialize()
        self._co_initialized = True
        try:
            self._app = _with_type_information(self._dispatch("MSProject.Application"))
        except ParserError:
            raise
        except Exception as exc:
            raise COMUnavailableError(
                "Failed to instantiate MSProject.Application. "
                "Verify that Microsoft Project is installed and "
                "registered on this host.",
                reason=f"Windows would not start it ({failure_code(exc)})",
            ) from exc

        # Gotcha 2: Visible / DisplayAlerts must be set BEFORE the open.
        try:
            self._set("Visible", self._visible)
            self._set("DisplayAlerts", self._visible)
        except ProjectBusyError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise COMUnavailableError(
                "Failed to configure MS Project headless mode",
                reason=f"it started and would not take this tool's settings "
                f"({failure_code(exc)})",
            ) from exc

        # An object without type information cannot tell a method from a
        # property, and pywin32 finds out by asking Project for FileOpenEx
        # with no arguments, which is documented as showing the Open dialog.
        # Declaring the methods avoids that. The calls work without it.
        flag = getattr(self._app, "_FlagAsMethod", None)
        if flag is not None:
            with suppress(Exception):
                flag(*_METHODS)

        # A schedule under review came from someone else and may carry
        # code that runs when it is opened. Project's default follows the
        # Trust Center, which may allow all macros; this turns them off
        # without a prompt. If it does not take, the file is not opened.
        try:
            self._set("AutomationSecurity", _MACROS_FORCE_DISABLED)
        except ProjectBusyError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise MacroSecurityError(_MACROS_NOT_DISABLED) from exc
        if safe_get(self._app, "AutomationSecurity") != _MACROS_FORCE_DISABLED:
            raise MacroSecurityError(_MACROS_NOT_DISABLED)
        self._switch_leveling_off()
        return self._app

    def _switch_leveling_off(self) -> None:
        """Stop Project from moving tasks while it opens the file.

        "Level automatically" is the analyst's own setting and applies to
        every file. When Project meets an overallocation it cannot resolve,
        it asks whether to skip it or stop. With its questions hidden nobody
        can stop it: 127 of 2125 tasks came back on other dates, and a task
        with months of slack came back late (``BUILD-PLAN.md §2.34``).
        """
        was_on = safe_get(self._app, "AutoLevel")
        if was_on is False:
            return
        if was_on is not True:
            raise LevelingError(_LEVELING_NOT_OFF)
        try:
            # Project refuses the setting while no project is open (error
            # 1100). False: no Project Information dialog.
            when_free(lambda: self._app.FileNew(False))
            self._blank = self._active_name()
            self.leveling_was_on = True
            self._set("AutoLevel", False)
        except ProjectBusyError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LevelingError(_LEVELING_NOT_OFF) from exc
        self._require_leveling_off()

    def _require_leveling_off(self) -> None:
        if safe_get(self._app, "AutoLevel") is not False:
            raise LevelingError(_LEVELING_NOT_OFF)

    def _put_leveling_back(self, app: Any, ours: bool) -> None:
        """Restore the analyst's setting, unless that would level their file."""
        if not self.leveling_was_on:
            return
        self.leveling_was_on = False
        try:
            if ours:
                when_free(lambda: setattr(app, "AutoLevel", True))
                return
        except Exception:  # noqa: BLE001 — cleanup must go on to Quit
            _logger.debug("AutoLevel could not be restored", exc_info=True)
        _logger.warning(
            "Automatic leveling was on in Microsoft Project and may now be off"
        )

    def _set(self, name: str, value: Any) -> None:
        when_free(lambda: setattr(self._app, name, value))

    # -- public entry point ----------------------------------------------

    def parse(self, path: str | os.PathLike[str]) -> Schedule:
        """Open ``path``, read the schedule, close the file.

        Emits two log events at INFO:

        * ``mpp.parse.begin`` — file path and wall-clock start time
        * ``mpp.parse.end`` — task / relation / resource counts and
          elapsed seconds

        Neither event includes task names or any other CUI-bearing
        field value (``cui-compliance-constraints §2d``).

        Raises
        ------
        COMUnavailableError
            ``win32com`` cannot be imported or MS Project is not
            registered with the host OS (parser gotcha P1).
        MPOpenError
            Project did not open the file (parser gotcha P2). Its
            ``reason`` says which of four things happened.
        CorruptScheduleError
            MS Project opened the file but the schedule could not be
            extracted cleanly (parser gotcha P3, P7, validation
            failures).
        """
        abs_path = os.path.abspath(os.fspath(path))
        started_at = time.monotonic()
        _logger.info("mpp.parse.begin path=%s", abs_path)

        self.timings = {}
        with self.opened(abs_path) as project:
            self.timings["starting Project and opening the file"] = (
                time.monotonic() - started_at
            )
            try:
                schedule = self._extract_schedule(project)
            except ParserError:
                raise
            except Exception as exc:
                raise CorruptScheduleError(
                    f"MS Project failed mid-parse on {abs_path}: {exc}",
                    reason=f"the read stopped part way ({failure_code(exc)})",
                ) from exc
            # A Project that died after 40 of 100 tasks once came back as a
            # schedule of 40, and was scored as one.
            self._require_an_answer()

        elapsed = time.monotonic() - started_at
        _logger.info(
            "mpp.parse.end path=%s tasks=%d relations=%d resources=%d elapsed=%.3fs",
            abs_path,
            len(schedule.tasks),
            len(schedule.relations),
            len(schedule.resources),
            elapsed,
        )
        return schedule

    @contextmanager
    def opened(
        self, path: str | os.PathLike[str], options: dict[str, Any] | None = None
    ) -> Iterator[Any]:
        """Start Project, open ``path``, hand over its project, close it.

        A file somebody else opened in this instance is neither closed nor
        quit over, whether the open worked or was refused.
        """
        abs_path = os.path.abspath(os.fspath(path))
        self.start()
        try:
            self._open(abs_path, OPEN_OPTIONS if options is None else options)
        except ParserError:
            # Project may have an empty project of its own open. Only a
            # saved file is somebody's.
            if _has_a_folder(self._active_name()):
                self._look_for_another_file(abs_path)
            raise
        try:
            project = safe_get(self._app, "ActiveProject")
            if project is None:
                raise CorruptScheduleError(
                    f"MS Project reported no active project after opening {abs_path}",
                    reason="Project reported no open file after opening it",
                )
            if not self._is_active(abs_path):
                raise MPOpenError(
                    f"MS Project has another file active, not {abs_path}",
                    reason="Project reported success, and then a different file "
                    "as the one open",
                )
            # Microsoft documents the setting as the active project's, and
            # that is a different project now.
            self._require_leveling_off()
            yield project
        finally:
            # Gotcha 9: closed unsaved. Swallowed, so that a failure here
            # does not replace the one on its way out.
            try:
                self._look_for_another_file(abs_path)
                if self._is_ours(self._app):
                    when_free(lambda: self._app.FileClose(_DO_NOT_SAVE))
                    # Theirs may have been behind ours all along.
                    if _has_a_folder(self._active_name()):
                        self._look_for_another_file(abs_path)
            except Exception:  # noqa: BLE001
                _logger.debug("FileClose raised; suppressed", exc_info=True)

    def _active_name(self) -> str | None:
        name = safe_get(safe_get(self._app, "ActiveProject"), "FullName")
        return name if isinstance(name, str) and name else None

    def _look_for_another_file(self, abs_path: str) -> None:
        """From here on, leave this instance alone if it holds one."""
        if self._blank is not None and self._active_name() == self._blank:
            return
        self._taken_over = self._taken_over or not self._is_active(abs_path)

    def _open(self, abs_path: str, options: dict[str, Any]) -> None:
        """Ask Project to open the file, and say which way it did not.

        Each way out carries its own ``reason``. One sentence for all of
        them is why the first failure on a workstation could not be told
        from the other three.
        """
        arguments = open_arguments(options)
        try:
            opened = when_free(lambda: self._app.FileOpenEx(abs_path, *arguments))
        except ProjectBusyError:
            raise
        except Exception as exc:
            raise MPOpenError(
                f"MS Project refused to open {abs_path}: {exc}",
                reason=self._absent(abs_path)
                or f"the request failed ({failure_code(exc)})",
            ) from exc
        if opened is False:
            # Documented as a Boolean with no word on what False means.
            # Reading on would take whatever project is active instead.
            raise MPOpenError(
                f"MS Project did not open {abs_path}",
                reason=self._absent(abs_path)
                or "Project answered that it did not open it, and gave no cause",
            )

    @staticmethod
    def _absent(abs_path: str) -> str:
        """Why the open failed, if the file is simply not there."""
        if os.path.exists(abs_path):
            return ""
        return "the file was not on disk when this tool looked, after the attempt"

    # -- extraction orchestration ----------------------------------------

    def _extract_schedule(self, project: Any) -> Schedule:
        """Walk the ``Project`` COM graph into a :class:`Schedule`, or refuse.

        Resources come first, so that an assignment to one that is not in
        the list is refused where it is read. Everything about a task is
        read while its row is held: until 2026-12-23 a second walk over the
        table fetched the assignments, and what it could not fetch again was
        left out. Links come last, because Project writes them by row ID and
        not by UniqueID (parser gotcha P6): ``id_map`` has to be complete.
        """
        self._notes = []
        self._noted = defaultdict(list)
        self._refused = defaultdict(int)
        self._refusal_codes = {}
        self._given_up = defaultdict(int)
        self._not_as_given = set()
        self._followed_by = defaultdict(list)
        self._unread_calendars = []
        self._check = check = ReadCheck()

        # Calendar conversion factors for the predecessor-lag parser.
        # Project has HoursPerWeek and no MinutesPerWeek; this read the
        # latter until 2026-12-21 and so reported 40 hours for every file.
        hours_per_day = self._hours(project, "HoursPerDay", 8)
        minutes_per_week = int(round(self._hours(project, "HoursPerWeek", 40) * 60))
        project_calendar = self._value(project, "project", "Calendar")
        default_calendar_name = self._calendar_name(project_calendar, "project calendar")
        # The two settings are independent, and a round-the-clock project
        # left at 8 hours a day works out to more days than a week has.
        working_days_per_week = min(
            7, max(1, int(round(minutes_per_week / (hours_per_day * 60.0))))
        )
        name = self._value(project, "project", "Name") or ""
        status_date, project_start, project_finish = (
            self._project_date(project, prop)
            for prop in ("StatusDate", "ProjectStart", "ProjectFinish")
        )

        began = time.monotonic()
        resource_table, resources = self._extract_resources(project)
        resource_types = {each.unique_id: each.resource_type for each in resources}
        self.timings["resources"] = time.monotonic() - began

        # ------------------------------------------------------------
        # Tasks and their assignments (by index per P15)
        # ------------------------------------------------------------
        task_table = self._table(project, "Tasks")
        check.rows_before = self._count(task_table, "Tasks")
        check.tasks_counted = self._count(project, "NumberOfTasks")
        tasks: list[Task] = []
        assignments: list[ResourceAssignment] = []
        id_map: dict[int, int] = {}
        raw_predecessors: list[tuple[int, str | None]] = []
        delayed: list[int] = []

        # When each row began. Whether the last quarter of a table takes
        # longer than the first says if twice the tasks is twice the time.
        marks: list[float] = []
        for row in range(1, check.rows_before + 1):
            marks.append(time.monotonic())
            raw_task = self._row(task_table, "Tasks", row)
            if raw_task is _REFUSED:
                check.rows_unanswered += 1
                continue
            if raw_task is None:  # Gotcha 4 / P12 — a blank row
                check.rows_blank += 1
                continue
            unique_id = self._unique_id(raw_task, "task", row)
            held = self._assignments_of(raw_task)
            listed = 0 if held is None else self._count(held, "Assignments", unique_id)
            try:
                task = self._build_task(raw_task, unique_id, listed)
            except ValueError as exc:
                raise CorruptScheduleError(
                    f"Task UniqueID={unique_id} failed model validation: {exc}",
                    reason=f"UID {unique_id} holds a value this tool cannot use",
                ) from exc

            check.tasks += 1
            check.assignments_listed += listed
            check.rows_numbered_as_fetched += task.task_id == row
            tasks.append(task)
            assignments.extend(
                self._read_assignments(held, unique_id, listed, resource_types)
            )
            id_map[task.task_id] = task.unique_id
            delay = self._minutes(raw_task, unique_id, "LevelingDelay")
            if delay and task.is_active and not task.is_summary:
                delayed.append(task.unique_id)
            raw_predecessors.append(
                (unique_id, self._value(raw_task, "task", "Predecessors"))
            )
        marks.append(time.monotonic())
        for quarter in range(4):
            first, last = (len(marks) - 1) * quarter // 4, (len(marks) - 1) * (quarter + 1) // 4
            self.timings[f"tasks and their assignments, quarter {quarter + 1} of 4"] = (
                marks[last] - marks[first]
            )

        check.rows_after = self._count(task_table, "Tasks")
        check.resource_rows_after = self._count(resource_table, "Resources")
        began = time.monotonic()
        base_calendars = self._base_calendars(project)
        calendars = self._extract_calendars(
            [name for name, _ in base_calendars] or [default_calendar_name],
            hours_per_day,
            working_days_per_week,
            minutes_per_week,
        )
        calendars_in_use = self._calendars_in_use(
            project_calendar, default_calendar_name, dict(reversed(base_calendars))
        )
        self.timings["calendars"] = time.monotonic() - began
        if self._unread_calendars:
            # Once, with a count. It was once per task, and the first real
            # file buried the launcher's window under 2119 of them. The
            # calendar's name is file content and stays out of the log
            # (cui-compliance-constraints §2d).
            _logger.warning(
                "%d task(s) have a calendar of their own, which was not read",
                len(self._unread_calendars),
            )
        check.inserted_projects = self._figure(lambda: project.Subprojects.Count)
        # Before the links: a row or an ID that was not given would show as
        # a link to a task that is not there.
        self._require_whole()
        for number, times in Counter(task.task_id for task in tasks).items():
            if times > 1:  # a link to it could be to either, so it is to neither
                del id_map[number]

        # ------------------------------------------------------------
        # Relations (via Predecessors string + id_map)
        # ------------------------------------------------------------
        relations: list[Relation] = []
        unread_links: list[int] = []
        check.predecessor_lists = len(raw_predecessors)
        check.links_not_followed = 0
        for successor_uid, pred_string in raw_predecessors:
            unread: list[str] = []
            relations.extend(
                parse_predecessor_string(
                    pred_string,
                    successor_unique_id=successor_uid,
                    id_map=id_map,
                    units=CalendarUnits(
                        hours_per_day=hours_per_day,
                        working_days_per_week=working_days_per_week,
                    ),
                    on_unreadable=None if self._strict_links else unread.append,
                )
            )
            if unread:
                unread_links.append(successor_uid)
            check.links_not_followed += len(unread)
            self._notes.extend(
                f"UID {successor_uid} has a predecessor link that was not read "
                f"and is missing from the task list. Microsoft Project writes "
                f"it, by row ID and not by UID, as: {text}"
                for text in unread
            )
        check.links_followed = len(relations)

        summary = self._default_notes(with_uids=False)
        if check.links_not_followed:
            summary.insert(
                0,
                f"{check.links_not_followed} predecessor link(s) were not read and are "
                f"missing from the task list",
            )
        if check.inserted_projects:
            said = (
                f"{check.inserted_projects} project(s) are inserted in this file, and "
                f"their own tasks are not read"
            )
            self._notes.append(said)
            summary.insert(0, said)
        try:
            return Schedule(
                name=name,
                status_date=status_date,
                project_start=project_start,
                project_finish=project_finish,
                default_calendar_name=default_calendar_name,
                project_calendar_hours_per_day=hours_per_day,
                tasks=tasks,
                relations=relations,
                resources=resources,
                assignments=assignments,
                calendars=calendars,
                calendars_in_use=calendars_in_use,
                tasks_with_unread_calendars=self._unread_calendars,
                reader_notes=[*self._notes, *self._default_notes()],
                reader_summary=summary,
                slack_is_from_project=self._not_as_given.isdisjoint(_SCHEDULED_BY_PROJECT),
                tasks_with_unread_links=unread_links,
                tasks_delayed_by_leveling=delayed,
                read_check=check.model_copy(),
            )
        except ValueError as exc:
            raise CorruptScheduleError(
                f"Schedule failed cross-model validation: {exc}",
                reason="the tasks, links and resources do not agree with each other",
            ) from exc

    # -- asking, and what became of it ------------------------------------

    def _asked(
        self, call: Callable[[], T], what: tuple[str, str], patience: int = _VALUES_ASKED_AGAIN
    ) -> T:
        """``call()``, made again when Project refuses it, up to three times.

        Raises what Project raised at the last try. ``patience`` is how many
        times ``what`` may use up all its tries; after that it gets one.
        ``when_free`` waits out a Project that is busy inside each try.
        """
        left = _TRIES if self._given_up[what] < patience else 1
        while True:
            try:
                answer = when_free(call)
                if isinstance(answer, MethodType):
                    # Without type information pywin32 takes five of Project's
                    # error numbers to mean that a property is a method.
                    raise AttributeError
                return answer
            except ParserError:
                raise
            except Exception as exc:
                left -= 1
                if left and getattr(exc, "hresult", None) not in _GONE:
                    self._check.asked_again += 1
                    if left == 1:
                        # An object wrapped while Project was busy says so
                        # without the number ``when_free`` waits for. The
                        # application's own object has it.
                        self._require_an_answer()
                    time.sleep(_AGAIN_SECONDS)
                    continue
                self._given_up[what] += 1
                # Here and not at the end of the table: a dead Project would
                # otherwise be asked for every row that is left.
                self._require_an_answer()
                raise

    def _require_an_answer(self) -> None:
        if safe_get(self._app, "AutomationSecurity") is None:
            raise self._incomplete(
                "MS Project went away during the read",
                reason="Project stopped answering part way through the read",
            )

    def _value(self, raw: Any, kind: str, prop: str, refused: Any = None) -> Any:
        """``raw.prop``. A refusal is counted, and refuses the file later.

        Not at once, so that one run shows every value Project will not
        give. ``refused`` is what to go on with until then, and is never
        in a schedule that is handed over.
        """
        try:
            return self._asked(lambda: getattr(raw, prop), (kind, prop))
        except ParserError:
            raise
        except Exception as exc:  # noqa: BLE001
            self._not_given(kind, prop, f" ({failure_code(exc)})")
            return refused

    def _not_given(self, kind: str, prop: str, code: str = "") -> None:
        self._refused[kind, prop] += 1
        self._refusal_codes.setdefault((kind, prop), code)
        self._check.values_refused += 1

    def _note(self, kind: str, which: int, said: str) -> None:
        self._noted[kind, said].append(which)

    def _shown_another_way(self, kind: str, which: int, prop: str, said: str) -> None:
        """Project answered, and the model cannot hold the answer as it is."""
        self._note(kind, which, f"{prop} {said}")
        self._not_as_given.add(prop)
        self._check.values_shown_another_way += 1

    def _incomplete(self, message: str, *, reason: str) -> IncompleteReadError:
        """The refusal, with every value refused so far, so that one run on the
        only machine with Project shows all of them."""
        refused = self._refused_values()
        return IncompleteReadError(
            message,
            reason="; ".join(part for part in (reason, refused) if part),
            read_check=self._check.model_copy(),
        )

    def _refused_values(self) -> str:
        if not self._refused:
            return ""
        said = "; ".join(
            f"{prop} for {count if _KINDS[kind][1] else ''}{_KINDS[kind][0]}"
            f"{self._refusal_codes[kind, prop]}"
            for (kind, prop), count in self._refused.items()
        )
        return (
            f"Microsoft Project would not give {len(self._refused)} kind(s) of value: {said}"
        )

    def _require_whole(self) -> None:
        """The verdict: every row accounted for and every value given."""
        difference = shortfall(self._check)
        if difference or self._refused:
            raise self._incomplete("not everything was read", reason=difference)

    def _default_notes(self, *, with_uids: bool = True) -> list[str]:
        """One note per kind of thing noted, naming the tasks.

        Without the UniqueIDs it is one sentence per kind, for a screen.
        """
        notes = []
        for (kind, what), which in self._noted.items():
            plural, named_by = _KINDS[kind]
            if not named_by:
                notes.append(f"{what}, for {plural}")
                continue
            ordered = sorted(which)
            if not with_uids:
                notes.append(f"{what}, for {len(ordered)}{plural}")
                continue
            for start in range(0, len(ordered), _UIDS_PER_NOTE):
                named = ordered[start : start + _UIDS_PER_NOTE]
                scope = f"{len(ordered)}{plural}"
                if len(ordered) > _UIDS_PER_NOTE:
                    scope += f", {start + 1} to {start + len(named)} of them here"
                notes.append(
                    f"{what}, for {scope}: {named_by} {', '.join(map(str, named))}"
                )
        return notes

    # -- one value, in the shape the model holds ---------------------------

    def _number(self, raw: Any, kind: str, which: int, prop: str, instead: float = 0) -> float:
        value = self._value(raw, kind, prop, _REFUSED)
        if value is _REFUSED:
            return instead
        with suppress(TypeError, ValueError):
            if math.isfinite(number := float(value)):
                return number
        self._shown_another_way(
            kind, which, prop, f"is not a number and is shown as {instead:g}"
        )
        return instead

    def _minutes(
        self, raw: Any, which: int, prop: str, *, kind: str = "task", signed: bool = False
    ) -> int:
        """Gotcha 5: minutes, whatever Project's window shows (skill §3.5)."""
        number = self._number(raw, kind, which, prop)
        if not signed and round(number) < 0:
            self._shown_another_way(kind, which, prop, "is negative and is shown as 0")
        return cast_minutes(number, allow_negative=signed)

    def _required(self, raw: Any, kind: str, which: int, prop: str) -> Any:
        """An answer that must be a number. The caller converts it, and text
        there refuses the file, as it always has."""
        value = self._value(raw, kind, prop, 0)
        if value is None or value == "":
            self._shown_another_way(kind, which, prop, "is blank and is shown as 0")
            return 0
        return value

    def _date(self, raw: Any, unique_id: int, prop: str) -> datetime | None:
        """Gotcha 10 + audit Minor #3: tz-aware UTC at the boundary."""
        value = self._value(raw, "task", prop)
        if value is None or (isinstance(value, str) and value.strip().upper() in ("", "NA")):
            return None
        date = coerce_datetime_to_utc(value)
        if date is None:
            self._shown_another_way(
                "task",
                unique_id,
                prop,
                "is a date that stands for none and is shown as blank"
                if isinstance(value, datetime)
                else "is not a date this tool can read and is shown as blank",
            )
        return date

    def _project_date(self, project: Any, prop: str) -> datetime | None:
        """A blank here says that the file has none, so it is never a guess."""
        value = self._value(project, "project", prop)
        date = coerce_datetime_to_utc(value)
        if date is None and not (
            value is None
            or isinstance(value, datetime)
            or (isinstance(value, str) and value.strip().upper() in ("", "NA"))
        ):
            raise CorruptScheduleError(
                f"{prop} of the project cannot be read",
                reason=f"the project's {prop} is not a date this tool can read",
            )
        return date

    def _flag(self, raw: Any, unique_id: int, prop: str, *, instead: bool = False) -> bool:
        value = self._value(raw, "task", prop, instead)
        if isinstance(value, (bool, int)):
            return bool(value)
        self._shown_another_way(
            "task",
            unique_id,
            prop,
            f"is neither yes nor no and is shown as {'yes' if instead else 'no'}",
        )
        return instead

    def _hours(self, project: Any, prop: str, instead: int) -> float:
        hours = self._number(project, "project", 0, prop, instead)
        if hours <= 0:
            self._shown_another_way(
                "project", 0, prop, f"is not above zero and is shown as {instead}"
            )
            return float(instead)
        return hours

    def _unique_id(self, raw: Any, kind: str, row: int) -> int:
        """What everything else about the row hangs on, so it cannot wait."""
        try:
            value = self._asked(lambda: raw.UniqueID, (kind, "UniqueID"))
        except ParserError:
            raise
        except Exception as exc:
            raise self._incomplete(
                f"no UniqueID on row {row}: {exc}",
                reason=f"the {kind} on row {row} would not give its Unique ID "
                f"({failure_code(exc)})",
            ) from exc
        if value is None:
            raise self._incomplete(
                f"no UniqueID on row {row}",
                reason=f"the {kind} on row {row} would not give its Unique ID",
            )
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise self._incomplete(
                f"UniqueID on row {row}: {exc}",
                reason=f"the {kind} on row {row} has a Unique ID that is not a number",
            ) from exc

    # -- task building ---------------------------------------------------

    def _build_task(self, raw: Any, unique_id: int, resource_count: int) -> Task:
        """Construct a validated :class:`Task` from a COM task row.

        Each field below cites the COM property and the skill
        section establishing the mapping (AC A6).

        Four model fields are left at their defaults, because Project
        documents nothing to fill them from. ``is_loe``,
        ``is_rolling_wave`` and ``is_schedule_margin`` have no property on
        ``Task``. ``calendar_hours_per_day`` is one number, and a calendar's
        days can have different hours; ``Schedule.calendars_in_use`` has
        them all. Until 2026-12-23 the
        first three were asked for by invented names, and the fourth
        through a ``Calendar.HoursPerDay`` that does not exist.
        """
        # Identification
        task_id = int(self._required(raw, "task", unique_id, "ID"))  # Task.ID (skill §5)
        name = self._value(raw, "task", "Name") or ""  # Task.Name (skill §3.4)
        wbs = self._value(raw, "task", "WBS") or ""  # Task.WBS
        outline_level = int(self._required(raw, "task", unique_id, "OutlineLevel"))

        start = self._date(raw, unique_id, "Start")
        finish = self._date(raw, unique_id, "Finish")
        early_start = self._date(raw, unique_id, "EarlyStart")
        early_finish = self._date(raw, unique_id, "EarlyFinish")
        late_start = self._date(raw, unique_id, "LateStart")
        late_finish = self._date(raw, unique_id, "LateFinish")
        baseline_start = self._date(raw, unique_id, "BaselineStart")
        baseline_finish = self._date(raw, unique_id, "BaselineFinish")
        actual_start = self._date(raw, unique_id, "ActualStart")
        actual_finish = self._date(raw, unique_id, "ActualFinish")
        # "NA" until progress is entered. Kept as Project gives them.
        stop = self._date(raw, unique_id, "Stop")
        resume = self._date(raw, unique_id, "Resume")
        deadline = self._date(raw, unique_id, "Deadline")

        # Constraint — Task.ConstraintType / Task.ConstraintDate.
        raw_constraint = self._value(raw, "task", "ConstraintType", 0)
        constraint_type = map_constraint_type(raw_constraint)
        if not _is_member(raw_constraint, ConstraintType):
            self._shown_another_way(
                "task",
                unique_id,
                "ConstraintType",
                "is not one this tool knows and is shown as As Soon As Possible",
            )
        constraint_date = self._date(raw, unique_id, "ConstraintDate")
        if constraint_type in (
            ConstraintType.AS_SOON_AS_POSSIBLE,
            ConstraintType.AS_LATE_AS_POSSIBLE,
        ):
            # Parser gotcha P9: nulled before the model is built, because
            # the model refuses a date on either of these.
            if constraint_date is not None:
                self._shown_another_way(
                    "task",
                    unique_id,
                    "ConstraintDate",
                    "is on a task whose constraint uses none and is not shown",
                )
            constraint_date = None
        elif (
            constraint_type in DATE_BEARING_CONSTRAINTS
            and constraint_date is None
        ):
            # Date-bearing constraint without a date is a corrupt COM
            # row — Pydantic G7 would reject it. Fall back to ASAP
            # so the overall parse does not hard-fail on one row.
            self._shown_another_way(
                "task",
                unique_id,
                "Constraint",
                f"{constraint_type.name.replace('_', ' ').lower()} had no readable "
                f"date and is shown as As Soon As Possible",
            )
            constraint_type = ConstraintType.AS_SOON_AS_POSSIBLE

        # Percent complete — clamp [0, 100] (model G8).
        given = float(self._required(raw, "task", unique_id, "PercentComplete"))
        percent_complete = max(0.0, min(100.0, given))
        if percent_complete != given:
            self._shown_another_way(
                "task",
                unique_id,
                "PercentComplete",
                f"is outside 0 to 100 and is shown as {percent_complete:g}",
            )

        # Task scheduling type — Task.Type (PjTaskFixedType).
        raw_type = self._value(raw, "task", "Type", 0)
        if _is_member(raw_type, TaskType):
            task_type = TaskType(int(raw_type))
        else:
            task_type = TaskType.FIXED_UNITS
            self._shown_another_way(
                "task",
                unique_id,
                "Type",
                "is not one this tool knows and is shown as fixed units",
            )

        if self._flag(raw, unique_id, "ExternalTask"):
            self._check.external_tasks += 1
            self._note(
                "task",
                unique_id,
                "The row stands for a task in another project's file and is "
                "listed and counted here as if it were this file's own",
            )

        # A calendar of the task's own. ``Task.Calendar`` is the calendar's
        # name as a string, and the text "None" when the task inherits the
        # project's. An object with a Name is accepted as well.
        calendar = self._value(raw, "task", "Calendar")
        if calendar is not None and not isinstance(calendar, str):
            calendar = self._value(calendar, "task calendar", "Name")
        if calendar and calendar != _NO_TASK_CALENDAR:
            self._followed_by[calendar].append(unique_id)

        return Task(
            unique_id=unique_id,
            task_id=task_id,
            name=name,
            wbs=wbs,
            outline_level=outline_level,
            start=start,
            finish=finish,
            early_start=early_start,
            early_finish=early_finish,
            late_start=late_start,
            late_finish=late_finish,
            baseline_start=baseline_start,
            baseline_finish=baseline_finish,
            actual_start=actual_start,
            actual_finish=actual_finish,
            stop=stop,
            resume=resume,
            deadline=deadline,
            duration_minutes=self._minutes(raw, unique_id, "Duration"),
            remaining_duration_minutes=self._minutes(raw, unique_id, "RemainingDuration"),
            actual_duration_minutes=self._minutes(raw, unique_id, "ActualDuration"),
            baseline_duration_minutes=self._minutes(raw, unique_id, "BaselineDuration"),
            total_slack_minutes=self._minutes(raw, unique_id, "TotalSlack", signed=True),
            free_slack_minutes=self._minutes(raw, unique_id, "FreeSlack", signed=True),
            constraint_type=constraint_type,
            constraint_date=constraint_date,
            percent_complete=percent_complete,
            task_type=task_type,
            is_milestone=self._flag(raw, unique_id, "Milestone"),
            is_summary=self._flag(raw, unique_id, "Summary"),
            is_critical_from_msp=self._flag(raw, unique_id, "Critical"),
            # Inactive tasks (parser gotcha P13): flag preserved, still parsed.
            is_active=self._flag(raw, unique_id, "Active", instead=True),
            resource_count=resource_count,
        )

    # -- resources + assignments -----------------------------------------

    def _extract_resources(self, project: Any) -> tuple[Any, list[Resource]]:
        """The resource table, to be counted again, and what it holds."""
        check = self._check
        table = self._table(project, "Resources")
        check.resource_rows_before = self._count(table, "Resources")
        check.resources_counted = self._count(project, "NumberOfResources")
        resources: list[Resource] = []
        for row in range(1, check.resource_rows_before + 1):
            raw = self._row(table, "Resources", row)
            if raw is _REFUSED:
                check.resource_rows_unanswered += 1
                continue
            if raw is None:
                check.resource_rows_blank += 1
                continue
            unique_id = self._unique_id(raw, "resource", row)
            raw_type = self._value(raw, "resource", "Type", 0)
            if not _is_member(raw_type, ResourceType):
                self._shown_another_way(
                    "resource",
                    unique_id,
                    "Type",
                    "is not one this tool knows and is shown as work",
                )
            resource_type = map_resource_type(raw_type)
            try:
                resources.append(
                    Resource(
                        unique_id=unique_id,
                        resource_id=int(self._required(raw, "resource", unique_id, "ID")),
                        name=self._value(raw, "resource", "Name") or "",
                        resource_type=resource_type,
                        initials=self._value(raw, "resource", "Initials") or "",
                        group=self._value(raw, "resource", "Group") or "",
                        # "Does not return any meaningful information for
                        # material resources", in Microsoft's words
                        # (.../vba/api/project.resource.maxunits).
                        max_units=self._number(raw, "resource", unique_id, "MaxUnits", 1)
                        if resource_type is ResourceType.WORK
                        else 1.0,
                    )
                )
            except ValueError as exc:
                raise CorruptScheduleError(
                    f"Resource UniqueID={unique_id} failed validation: {exc}",
                    reason="a resource holds a value this tool cannot use",
                ) from exc
            check.resources += 1
            listed = self._figure(lambda held=raw: held.Assignments.Count)
            if listed is None or check.assignments_on_resources is None:
                check.assignments_on_resources = None
            else:
                check.assignments_on_resources += listed
        return table, resources

    @staticmethod
    def _figure(call: Callable[[], Any]) -> int | None:
        """A count that is only shown. Project refusing it costs the figure and
        not the file, and it is asked for once."""
        try:
            return int(when_free(call))
        except ParserError:
            raise
        except Exception:  # noqa: BLE001
            return None

    def _assignments_of(self, raw_task: Any) -> Any:
        """A task's ``Assignments``, or ``None`` once it is counted as refused.

        A task with no assignments answers an empty collection. Nothing at
        all is not that answer.
        """
        held = self._value(raw_task, "task", "Assignments", _REFUSED)
        if held is None:
            self._not_given("task", "Assignments")
        return None if held is _REFUSED else held

    def _read_assignments(
        self,
        held: Any,
        unique_id: int,
        listed: int,
        resource_types: dict[int, ResourceType],
    ) -> Iterator[ResourceAssignment]:
        """Every one of the ``listed`` assignments a task holds, or a refusal.

        One that names no resource is read and noted, and is not among them.
        Read through the tasks because Project documents no collection of a
        project's assignments.
        """
        for number in range(1, listed + 1):
            raw = self._item(
                held,
                number,
                "resource assignment",
                f"resource assignment {number} of {listed} on UID {unique_id}",
            )
            assignment = self._build_assignment(raw, unique_id, resource_types)
            self._check.assignments_read += 1
            if assignment is not None:
                yield assignment

    def _build_assignment(
        self, raw: Any, unique_id: int, resource_types: dict[int, ResourceType]
    ) -> ResourceAssignment | None:
        """``None`` for one that names no resource, which is noted.

        Work is asked of people only. For a cost Project answers an empty
        text, and for a material it is a quantity and not time. A cost has no
        units either, and Project answers the same (seen in a real file,
        2026-12-23; Microsoft's page on ``Units`` does not say so). So a blank
        is no news there, and anything else is kept or told as elsewhere.
        """
        kind = "resource assignment"
        given = self._value(raw, kind, "ResourceUniqueID", _REFUSED)
        if given is _REFUSED:
            return None
        try:
            resource_uid = int(given or 0)
            if resource_uid <= 0:
                self._check.assignments_without_resource += 1
                self._note(kind, unique_id, "It names no resource and is not listed")
                return None
            if resource_uid not in resource_types:
                raise self._incomplete(
                    f"resource {resource_uid} of UniqueID={unique_id} is not in the list",
                    reason=f"a resource assignment on UID {unique_id} names a resource "
                    f"that is not in the resource list",
                )
            return ResourceAssignment(
                resource_unique_id=resource_uid,
                task_unique_id=unique_id,
                units=self._units(
                    raw, kind, unique_id, resource_types[resource_uid] is ResourceType.COST
                ),
                work_minutes=self._minutes(raw, unique_id, "Work", kind=kind)
                if resource_types[resource_uid] is ResourceType.WORK
                else 0,
            )
        except (TypeError, ValueError) as exc:
            raise CorruptScheduleError(
                f"Assignment (resource={given}, task={unique_id}) "
                f"failed validation: {exc}",
                reason=f"a resource assignment on UID {unique_id} holds a "
                f"value this tool cannot use",
            ) from exc

    def _units(self, raw: Any, kind: str, unique_id: int, cost: bool) -> float | None:
        value = self._value(raw, kind, "Units", _REFUSED)
        if value is _REFUSED or (cost and value in (None, "")):
            return None
        with suppress(TypeError, ValueError):
            if math.isfinite(number := float(value)):
                return number
        self._shown_another_way(kind, unique_id, "Units", "is not a number and is left out")
        return None

    # -- calendars --------------------------------------------------------

    def _calendar_name(self, raw: Any, kind: str, number: int = 0) -> str:
        """A calendar's name. ``raw`` is ``None`` if there is no calendar, which
        is already counted when Project refused it."""
        name = None if raw is None else self._value(raw, kind, "Name", "Standard")
        if name:
            return name
        if ("project", "Calendar") not in self._refused:
            self._shown_another_way(
                kind, number, "Name", "is blank and is shown as Standard"
            )
        return "Standard"

    def _base_calendars(self, project: Any) -> list[tuple[str, Any]]:
        """Every calendar in the file that is not a resource's, with its name."""
        table = self._value(project, "project", "BaseCalendars", _REFUSED)
        found: list[tuple[str, Any]] = []
        if table is not None and table is not _REFUSED:
            count = self._count(table, "BaseCalendars")
            for number in range(1, count + 1):
                raw = self._item(
                    table, number, "base calendar", f"base calendar {number} of {count}"
                )
                found.append((self._calendar_name(raw, "base calendar", number), raw))
        if not found and table is not _REFUSED:
            self._shown_another_way(
                "project",
                0,
                "BaseCalendars",
                "is empty and is shown as the project's own calendar",
            )
        return found

    @staticmethod
    def _extract_calendars(
        names: list[str],
        hours_per_day: float,
        working_days_per_week: int,
        minutes_per_week: int,
    ) -> list[Calendar]:
        """What the CPM engine works from: the names, and on every one the
        project's own ``HoursPerDay`` and ``HoursPerWeek`` (BUILD-PLAN §2.6).

        The hours and holidays that are read (:meth:`_calendars_in_use`) are
        kept away from it. It takes an exception for an unbroken run of days,
        so a holiday that repeats for nine years would be nine years off.
        """
        try:
            return [
                Calendar(
                    name=name,
                    hours_per_day=hours_per_day,
                    working_days_per_week=working_days_per_week,
                    minutes_per_week=minutes_per_week,
                )
                for name in names
            ]
        except ValueError as exc:
            raise CorruptScheduleError(
                f"Calendar failed validation: {exc}",
                reason="a calendar holds a value this tool cannot use",
            ) from exc

    def _calendars_in_use(
        self, projects: Any, projects_name: str, by_name: dict[str, Any]
    ) -> list[CalendarInUse]:
        """The project's calendar, then each one a task names.

        Read whole or named as not read. What Project refuses to give
        refuses the file, like any other value.
        """
        read: list[CalendarInUse] = []
        for number, name in enumerate(
            dict.fromkeys([projects_name, *self._followed_by]), start=1
        ):
            own = name == projects_name
            raw = projects if own else by_name.get(name)
            uids = self._followed_by.get(name, [])
            if raw is not None:
                try:
                    calendar = CalendarInUse(
                        name=name,
                        is_projects=own,
                        task_unique_ids=uids,
                        week=self._week(raw, "calendar in use"),
                        exceptions=self._exceptions(raw),
                        work_weeks=self._work_weeks(raw),
                    )
                except ParserError:
                    raise
                except (TypeError, ValueError):  # not understood, or not a number
                    _logger.debug("calendar %d was not understood", number)
                else:
                    self._check.calendars += 1
                    self._check.calendar_exceptions += len(calendar.exceptions)
                    self._check.work_weeks += len(calendar.work_weeks)
                    read.append(calendar)
                    continue
            if own:
                self._note(
                    "project calendar", 0, "Its working hours and holidays were not read"
                )
            self._unread_calendars.extend(uids)
            for uid in uids:
                self._note(
                    "task",
                    uid,
                    f"Task calendar {name!r} was not read. "
                    f"Microsoft Project's dates and slack follow its working "
                    f"hours and holidays; anything this tool calculates itself "
                    f"does not",
                )
        return read

    def _week(self, raw: Any, kind: str) -> list[list[WorkingTime]]:
        """The hours of the seven days, Sunday first (``PjWeekday``)."""
        table = self._value(raw, kind, "WeekDays", _REFUSED)
        if table is _REFUSED:
            return [[] for _ in range(7)]  # the file is refused later
        days = []
        for number in range(1, 8):
            day = self._item(table, number, "calendar day", f"calendar day {number} of 7")
            hours = self._shifts(day, "calendar day")
            working = self._value(day, "calendar day", "Working", _REFUSED)
            if working is not _REFUSED and bool(working) != bool(hours):
                raise _HoursNotUnderstood
            days.append(hours)
        return days

    def _shifts(self, raw: Any, kind: str) -> list[WorkingTime]:
        """The hours in ``Shift1`` to ``Shift5``. An unused one answers 0 twice.

        All five are asked for: nothing says that an unused one is the last.
        """
        hours = []
        for number in range(1, 6):
            shift = self._value(raw, kind, f"Shift{number}", _REFUSED)
            if shift is _REFUSED:
                continue
            start, finish = (
                self._value(shift, "work shift", prop, _REFUSED) for prop in ("Start", "Finish")
            )
            if _REFUSED in (start, finish) or (not start and not finish):
                continue
            # A shift that ends at midnight ends at the end of its day.
            hours.append(
                WorkingTime(
                    from_minute=_minute_of_day(start),
                    to_minute=_minute_of_day(finish) or 24 * 60,
                )
            )
            if len(hours) > 1 and hours[-1].from_minute < hours[-2].to_minute:
                # "8:00 to 12:00, 1:00 to 5:00": Windows set to a 12-hour clock
                # that does not write AM and PM.
                raise _HoursNotUnderstood
        return hours

    def _exceptions(self, raw: Any) -> list[DaysThatDiffer]:
        kind = "calendar exception"
        table = self._value(raw, "calendar in use", "Exceptions", _REFUSED)
        if table is _REFUSED:
            return []
        count = self._count(table, "Exceptions")
        found = []
        for number in range(1, count + 1):
            each = self._item(table, number, kind, f"calendar exception {number} of {count}")
            pattern = int(self._value(each, kind, "Type", 0))
            found.append(
                DaysThatDiffer(
                    name=self._value(each, kind, "Name") or "",
                    kind=pattern,
                    start=self._day(each, kind, "Start"),
                    finish=self._day(each, kind, "Finish"),
                    occurrences=int(self._value(each, kind, "Occurrences", 0)),
                    hours=self._shifts(each, kind),
                    **{
                        _FIELDS[prop]: int(self._value(each, kind, prop, 0))
                        for prop in _PATTERN.get(pattern, ())
                    },
                )
            )
        return found

    def _work_weeks(self, raw: Any) -> list[SpecialWeek]:
        kind = "work week"
        table = self._value(raw, "calendar in use", "WorkWeeks", _REFUSED)
        if table is _REFUSED:
            return []
        count = self._count(table, "WorkWeeks")
        found = []
        for number in range(1, count + 1):
            each = self._item(table, number, kind, f"special work week {number} of {count}")
            found.append(
                SpecialWeek(
                    name=self._value(each, kind, "Name") or "",
                    start=self._day(each, kind, "Start"),
                    finish=self._day(each, kind, "Finish"),
                    week=self._week(each, kind),
                )
            )
        return found

    def _day(self, raw: Any, kind: str, prop: str) -> date:
        value = self._value(raw, kind, prop, _REFUSED)
        if value is _REFUSED:
            return date.min  # the file is refused later
        if not isinstance(value, datetime):
            raise _HoursNotUnderstood
        return value.date()

    # -- collections ------------------------------------------------------

    def _table(self, project: Any, which: str) -> Any:
        """One of the two tables, or no schedule: a table that was not given
        is not an empty one."""
        code = ""
        cause: Exception | None = None
        try:
            table = self._asked(lambda: getattr(project, which), ("project", which))
            if table is not None:
                return table
        except ParserError:
            raise
        except Exception as exc:  # noqa: BLE001
            cause, code = exc, f" ({failure_code(exc)})"
        raise self._incomplete(
            f"MS Project would not give {which}: {cause}",
            reason=f"Microsoft Project would not give its {_TABLES[which]}{code}",
        ) from cause

    def _count(self, raw: Any, which: str, unique_id: int | None = None) -> int:
        """How many there are, or no schedule at all.

        It is the one thing that shows a collection was read to its end.
        The operator decided on 2026-12-23 that a value Project will not
        give refuses the file (``docs/STATE/READER-UNIT-DESIGN.md``,
        decision 2). Walking a collection without its count, as this did
        where ``Count`` failed, could end early and look whole.

        ``which`` is a key of ``_COUNTED``; ``unique_id`` is the task's,
        for a collection that belongs to one. The error's number is kept,
        because only the number tells one refusal from another.
        """
        prop = which if which.startswith("NumberOf") else "Count"

        def counted() -> int:
            number = int(getattr(raw, prop))
            if number < 0:
                raise ValueError
            return number

        try:
            return self._asked(counted, (which, prop))
        except ParserError:
            raise
        except Exception as exc:
            raise self._incomplete(
                f"MS Project would not give {which}.{prop} (UniqueID={unique_id}): {exc}",
                reason=f"Microsoft Project would not give the number of {_COUNTED[which]}"
                + (f" on UID {unique_id}" if unique_id is not None else "")
                + f" ({failure_code(exc)})",
            ) from exc

    def _row(self, table: Any, which: str, row: int) -> Any:
        """What a row answers: an object, ``None`` for blank, or ``_REFUSED``.

        A blank row may raise, for all that is documented, so a refusal is
        not yet a loss. Project's own count decides (:meth:`_require_whole`).
        """
        try:
            return self._asked(lambda: table.Item(row), (which, "Item"), _ROWS_ASKED_AGAIN)
        except ParserError:
            raise
        except Exception:  # noqa: BLE001
            return _REFUSED

    def _item(self, raw: Any, number: int, kind: str, said: str) -> Any:
        """An item that cannot be blank, so one that is not there is lost."""
        try:
            item = self._asked(lambda: raw.Item(number), (kind, "Item"))
        except ParserError:
            raise
        except Exception as exc:
            raise self._incomplete(
                f"{said}: {exc}", reason=f"{said} would not answer ({failure_code(exc)})"
            ) from exc
        if item is None:
            raise self._incomplete(said, reason=f"{said} gave nothing")
        return item


# ---------------------------------------------------------------------------
# Module-level convenience
# ---------------------------------------------------------------------------


def parse_mpp(
    path: str | os.PathLike[str],
    *,
    strict_links: bool = True,
    timeout: float = PARSE_TIMEOUT_SECONDS,
    timings: dict[str, float] | None = None,
) -> Schedule:
    """Parse ``path`` in a Microsoft Project instance of its own.

    ``timings``, if given, receives the seconds each part of the read took.

    The one entry point both the dashboard and the document path use.
    It never runs beside a Project the analyst has open, never runs two
    reads at once, and gives up after a deadline
    (:func:`~app.parsers.msproject_session.run_exclusively`). The
    image-name sweep is switched off for the same reason: see
    :mod:`app.parsers.zombie_cleanup`.

    Raises :class:`ParserError` subclasses, as :meth:`MPProjectParser.parse`
    does, plus :class:`ProjectBusyError` and :class:`ProjectTimeoutError`.
    """

    def work(dispatch: Any) -> Schedule:
        with MPProjectParser(
            dispatch=dispatch, sweep=lambda: None, strict_links=strict_links
        ) as parser:
            schedule = parser.parse(path)
            if timings is not None:
                timings.update(parser.timings)
            return schedule

    try:
        return run_exclusively(work, _default_dispatch, timeout=timeout)
    except Exception as exc:
        # The one line a failed read leaves in the launcher's window. The
        # exception's own text can carry the path, so it is not in it.
        _logger.warning("mpp.parse.failed %s: %s", failure_code(exc), reason_of(exc))
        raise
