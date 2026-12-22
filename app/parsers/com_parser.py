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

* **P12 — deleted tasks.** MS Project preserves deleted rows with
  null UniqueID / null Name / null Duration. The parser skips a
  task when ``UniqueID is None`` OR (``Name is None`` AND
  ``Duration is None``). This heuristic tolerates the two
  field-vintage combinations observed in the wild while still
  raising on a genuinely corrupt row (UniqueID present, Name and
  Duration both null — treated as a ghost row and skipped).

* **P15 — large schedules.** The parser iterates by ``Tasks.Count``
  index, not by materializing the ``Tasks`` collection into Python,
  so COM round-trips stay O(N) in the task count. See
  :meth:`MPProjectParser._iter_tasks_indexed`.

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
import os
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from functools import partial
from pathlib import PureWindowsPath
from types import TracebackType
from typing import Any

from app.models import (
    DATE_BEARING_CONSTRAINTS,
    Calendar,
    Relation,
    Resource,
    ResourceAssignment,
    Schedule,
    Task,
)
from app.models.enums import ConstraintType, TaskType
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
    LevelingError,
    MacroSecurityError,
    MPOpenError,
    ParserError,
    ProjectBusyError,
    reason_of,
)
from app.parsers.msproject_session import PARSE_TIMEOUT_SECONDS, run_exclusively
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

_UNREADABLE = object()
"""What ``safe_get`` returns when a property *raised*, as against being empty."""

_CALENDAR_NOT_READ = "Task calendar"

_SCHEDULED_BY_PROJECT = frozenset(
    {"EarlyStart", "EarlyFinish", "LateStart", "LateFinish", "TotalSlack", "FreeSlack"}
)
"""If one of these was not given for one task, none of them are used as
Project's: the blank would read as a task with no slack."""

_UIDS_PER_NOTE = 400
"""UIDs one reader note names. The rest go in further notes, each saying
what it is about, so that no passage is a bare list of numbers."""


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
        self._defaulted: dict[str, list[int]] = defaultdict(list)
        self._unreadable_rows = 0
        self._unreadable_items: dict[str, int] = defaultdict(int)
        self._not_given: set[str] = set()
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
            # Every property is read through safe_get, which turns a failure
            # into a blank. A Project that died after 40 of 100 tasks would
            # come back as a schedule of 40, and be scored as one.
            if safe_get(self._app, "AutomationSecurity") is None:
                raise CorruptScheduleError(
                    f"MS Project went away while reading {abs_path}",
                    reason="Project stopped answering part way through the read",
                )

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
        """Walk the ``Project`` COM graph into a :class:`Schedule`.

        Two-pass task extraction satisfies parser gotcha P6:

        1. First pass builds ``id_map: dict[task_id → unique_id]`` and
           constructs every :class:`Task` (without predecessors).
        2. Second pass parses each task's ``Predecessors`` string
           into :class:`Relation` objects, translating Task IDs to
           UniqueIDs via the ``id_map`` built in pass 1.
        """
        self._notes = []
        self._defaulted = defaultdict(list)
        self._unreadable_rows = 0
        self._unreadable_items = defaultdict(int)
        self._not_given = set()

        # Calendar conversion factors for the predecessor-lag parser.
        # Project has HoursPerWeek and no MinutesPerWeek; this read the
        # latter until 2026-12-21 and so reported 40 hours for every file.
        hours_per_day = float(safe_get(project, "HoursPerDay", 8.0) or 8.0)
        minutes_per_week = int(
            round(float(safe_get(project, "HoursPerWeek", 40.0) or 40.0) * 60)
        )
        default_calendar_name = (
            safe_get(safe_get(project, "Calendar"), "Name") or "Standard"
        )
        # The two settings are independent, and a round-the-clock project
        # left at 8 hours a day works out to more days than a week has.
        working_days_per_week = min(
            7, max(1, int(round(minutes_per_week / (hours_per_day * 60.0))))
        )
        cal_units = CalendarUnits(
            hours_per_day=hours_per_day,
            working_days_per_week=working_days_per_week,
        )

        # Build a name→hours_per_day lookup from the project's BaseCalendars
        # collection so per-task calendar overrides can be resolved during
        # the first pass without a second COM walk. Populated lazily; an
        # empty dict means "no calendars iterable available".
        task_calendar_hours: dict[str, float] = self._build_calendar_hours_map(
            project
        )

        # ------------------------------------------------------------
        # Pass 1 — tasks (by index per P15)
        # ------------------------------------------------------------
        tasks: list[Task] = []
        id_map: dict[int, int] = {}
        raw_predecessors: list[tuple[int, str | None]] = []
        unread_links: list[int] = []
        delayed: list[int] = []

        # When each row began. Whether the last quarter of a table takes
        # longer than the first says if twice the tasks is twice the time.
        marks: list[float] = []
        for raw_task in self._iter_tasks_indexed(project):
            marks.append(time.monotonic())
            # Gotcha 4 / P12 — null / deleted rows
            if raw_task is None:
                continue
            unique_id = safe_get(raw_task, "UniqueID")
            name = safe_get(raw_task, "Name")
            duration_raw = safe_get(raw_task, "Duration")
            if unique_id is None:
                continue
            # P12 heuristic — genuinely-empty ghost rows
            if name is None and duration_raw is None:
                continue

            try:
                task = self._build_task(raw_task, task_calendar_hours)
            except ValueError as exc:
                raise CorruptScheduleError(
                    f"Task UniqueID={unique_id} failed model validation: {exc}",
                    reason=f"UID {unique_id} holds a value this tool cannot use",
                ) from exc

            tasks.append(task)
            id_map[task.task_id] = task.unique_id
            delay = cast_minutes(self._read(raw_task, task.unique_id, "LevelingDelay", 0))
            if delay and task.is_active and not task.is_summary:
                delayed.append(task.unique_id)
            predecessors = self._read(
                raw_task, task.unique_id, "Predecessors", _UNREADABLE
            )
            if predecessors is _UNREADABLE:
                # Not the same as having none. Which links are missing is
                # unknown, so nothing may be computed from the rest.
                if self._strict_links:
                    raise CorruptScheduleError(
                        f"MS Project would not give the predecessor list of "
                        f"UniqueID={task.unique_id}",
                        reason=f"the predecessors of UID {task.unique_id} could "
                        f"not be read",
                    )
                unread_links.append(task.unique_id)
                predecessors = None
            raw_predecessors.append((task.unique_id, predecessors))
        marks.append(time.monotonic())
        for quarter in range(4):
            first, last = (len(marks) - 1) * quarter // 4, (len(marks) - 1) * (quarter + 1) // 4
            self.timings[f"tasks, quarter {quarter + 1} of 4"] = marks[last] - marks[first]

        without_hours = sum(
            len(uids)
            for what, uids in self._defaulted.items()
            if what.startswith(_CALENDAR_NOT_READ)
        )
        if without_hours:
            # Once, with a count. It was once per task, and the first real
            # file buried the launcher's window under 2119 of them. The
            # calendar's name is file content and stays out of the log
            # (cui-compliance-constraints §2d).
            _logger.warning(
                "%d task(s) have a calendar of their own, which was not read",
                without_hours,
            )

        # ------------------------------------------------------------
        # Pass 2 — relations (via Predecessors string + id_map)
        # ------------------------------------------------------------
        relations: list[Relation] = []
        unread_link_count = 0
        for successor_uid, pred_string in raw_predecessors:
            unread: list[str] = []
            relations.extend(
                parse_predecessor_string(
                    pred_string,
                    successor_unique_id=successor_uid,
                    id_map=id_map,
                    units=cal_units,
                    on_unreadable=None if self._strict_links else unread.append,
                )
            )
            if unread:
                unread_links.append(successor_uid)
            unread_link_count += len(unread)
            self._notes.extend(
                f"UID {successor_uid} has a predecessor link that was not read "
                f"and is missing from the task list. Microsoft Project writes "
                f"it, by row ID and not by UID, as: {text}"
                for text in unread
            )

        # ------------------------------------------------------------
        # Resources + assignments
        # ------------------------------------------------------------
        began = time.monotonic()
        resources, assignments = self._extract_resources(project)
        self.timings["resources and assignments"] = time.monotonic() - began

        # ------------------------------------------------------------
        # Calendars
        # ------------------------------------------------------------
        calendars = self._extract_calendars(
            project,
            default_calendar_name,
            hours_per_day,
            working_days_per_week,
            minutes_per_week,
        )

        summary = self._default_notes(with_uids=False)
        if unread_link_count:
            summary.insert(
                0,
                f"{unread_link_count} predecessor link(s) were not read and are "
                f"missing from the task list",
            )
        try:
            return Schedule(
                name=safe_get(project, "Name", "") or "",
                status_date=coerce_datetime_to_utc(safe_get(project, "StatusDate")),
                project_start=coerce_datetime_to_utc(
                    safe_get(project, "ProjectStart")
                ),
                project_finish=coerce_datetime_to_utc(
                    safe_get(project, "ProjectFinish")
                ),
                default_calendar_name=default_calendar_name,
                project_calendar_hours_per_day=hours_per_day,
                tasks=tasks,
                relations=relations,
                resources=resources,
                assignments=assignments,
                calendars=calendars,
                reader_notes=[*self._notes, *self._default_notes()],
                reader_summary=summary,
                slack_is_from_project=self._not_given.isdisjoint(_SCHEDULED_BY_PROJECT),
                tasks_with_unread_links=unread_links,
                tasks_delayed_by_leveling=delayed,
            )
        except ValueError as exc:
            raise CorruptScheduleError(
                f"Schedule failed cross-model validation: {exc}",
                reason="the tasks, links and resources do not agree with each other",
            ) from exc

    def _default_notes(self, *, with_uids: bool = True) -> list[str]:
        """One note per kind of value that was replaced, naming the tasks.

        Without the UniqueIDs it is one sentence per kind, for a screen.
        """
        rows = (
            [
                f"{self._unreadable_rows} row(s) of the task table were blank "
                f"or could not be read, and are not in the task list"
            ]
            if self._unreadable_rows
            else []
        )
        notes = rows + [
            f"{count} {what}(s) could not be read and are left out"
            for what, count in self._unreadable_items.items()
        ]
        for what, uids in self._defaulted.items():
            ordered = sorted(uids)
            if not with_uids:
                notes.append(f"{what}, for {len(ordered)} task(s)")
                continue
            for start in range(0, len(ordered), _UIDS_PER_NOTE):
                named = ordered[start : start + _UIDS_PER_NOTE]
                scope = f"{len(ordered)} task(s)"
                if len(ordered) > _UIDS_PER_NOTE:
                    scope += f", {start + 1} to {start + len(named)} of them here"
                notes.append(f"{what}, for {scope}: UID {', '.join(map(str, named))}")
        return notes

    def _read(self, raw: Any, unique_id: int, prop: str, default: Any = None) -> Any:
        """``raw.prop``, recording the task when Project would not give it.

        ``safe_get`` alone turns a failed read into the default, and "0 %
        complete" or "no predecessor" is then stated as the file's own.
        """
        value = safe_get(raw, prop, _UNREADABLE)
        if value is not _UNREADABLE:
            return value
        self._not_given.add(prop)
        self._defaulted[
            f"{prop} could not be read and is shown as blank or zero"
        ].append(unique_id)
        return default

    # -- task iteration (P15) --------------------------------------------

    def _iter_tasks_indexed(self, project: Any) -> Any:
        """Iterate ``project.Tasks`` by 1-based index.

        Parser gotcha P15: materializing the whole COM ``Tasks``
        collection into a Python list doubles the COM round-trips
        and hits a wall on schedules with tens of thousands of
        tasks. Iterating by index keeps traffic O(N). Falls back to
        direct iteration when ``Count`` is unavailable (tests using
        a plain Python list of :class:`FakeTask` doubles).
        """
        raw = safe_get(project, "Tasks")
        if raw is None:
            return
        count = safe_get(raw, "Count")
        if count is None:
            # Fixture path — raw is a plain Python iterable.
            yield from raw
            return
        # Real COM path — 1-based indexing, ``Item`` accessor.
        for i in range(1, int(count) + 1):
            try:
                item = when_free(partial(raw.Item, i))
            except ProjectBusyError:
                raise
            except Exception:  # noqa: BLE001
                # A blank row may raise on Item access; treat as null. A
                # real failure looks the same from here, so it is counted.
                self._unreadable_rows += 1
                item = None
            yield item

    # -- task building ---------------------------------------------------

    def _build_task(
        self, raw: Any, calendar_hours: dict[str, float] | None = None
    ) -> Task:
        """Construct a validated :class:`Task` from a COM task row.

        Each field below cites the COM property and the skill
        section establishing the mapping (AC A6).

        ``calendar_hours`` is the project-level name→hours_per_day map
        used to resolve a task-specific calendar override into a
        ``calendar_hours_per_day`` value. ``None`` or an empty map
        forces every task's ``calendar_hours_per_day`` to ``None``
        (meaning "inherit the project default").
        """
        # Identification
        unique_id = int(safe_get(raw, "UniqueID"))  # Task.UniqueID (skill §5)
        task_id = int(self._read(raw, unique_id, "ID", 0) or 0)  # Task.ID (skill §5)
        name = self._read(raw, unique_id, "Name", "") or ""  # Task.Name (skill §3.4)
        wbs = self._read(raw, unique_id, "WBS", "") or ""  # Task.WBS
        outline_level = int(self._read(raw, unique_id, "OutlineLevel", 0) or 0)

        # Dates — Gotcha 10 + audit Minor #3: tz-aware UTC at boundary.
        # (skill §3.10 amendment AM1 this PR)
        start = coerce_datetime_to_utc(self._read(raw, unique_id, "Start"))
        finish = coerce_datetime_to_utc(self._read(raw, unique_id, "Finish"))
        early_start = coerce_datetime_to_utc(self._read(raw, unique_id, "EarlyStart"))
        early_finish = coerce_datetime_to_utc(self._read(raw, unique_id, "EarlyFinish"))
        late_start = coerce_datetime_to_utc(self._read(raw, unique_id, "LateStart"))
        late_finish = coerce_datetime_to_utc(self._read(raw, unique_id, "LateFinish"))
        baseline_start = coerce_datetime_to_utc(self._read(raw, unique_id, "BaselineStart"))
        baseline_finish = coerce_datetime_to_utc(self._read(raw, unique_id, "BaselineFinish"))
        actual_start = coerce_datetime_to_utc(self._read(raw, unique_id, "ActualStart"))
        actual_finish = coerce_datetime_to_utc(self._read(raw, unique_id, "ActualFinish"))
        deadline = coerce_datetime_to_utc(self._read(raw, unique_id, "Deadline"))

        # Durations / slack — Gotcha 5, minutes (skill §3.5). cast_minutes
        # turns anything that is not a number into 0, and a zero slack
        # reads as critical, so the substitution is recorded.
        minutes = {
            prop: self._read(raw, unique_id, prop, 0)
            for prop in ("Duration", "RemainingDuration", "TotalSlack", "FreeSlack")
        }
        for prop, value in minutes.items():
            if not isinstance(value, (int, float)):
                self._not_given.add(prop)
                self._defaulted[f"{prop} is not a number and is shown as 0"].append(
                    unique_id
                )
        duration_minutes = cast_minutes(minutes["Duration"])
        remaining_duration_minutes = cast_minutes(minutes["RemainingDuration"])
        actual_duration_minutes = cast_minutes(self._read(raw, unique_id, "ActualDuration"))
        baseline_duration_minutes = cast_minutes(
            self._read(raw, unique_id, "BaselineDuration")
        )
        total_slack_minutes = cast_minutes(
            minutes["TotalSlack"], allow_negative=True
        )
        free_slack_minutes = cast_minutes(
            minutes["FreeSlack"], allow_negative=True
        )

        # Constraint — Task.ConstraintType / Task.ConstraintDate.
        # Parser gotcha P9: ASAP / ALAP must null out the constraint
        # date before model construction even if COM hands one back.
        constraint_type = map_constraint_type(self._read(raw, unique_id, "ConstraintType"))
        constraint_date = coerce_datetime_to_utc(self._read(raw, unique_id, "ConstraintDate"))
        if constraint_type in (
            ConstraintType.AS_SOON_AS_POSSIBLE,
            ConstraintType.AS_LATE_AS_POSSIBLE,
        ):
            constraint_date = None
        elif (
            constraint_type in DATE_BEARING_CONSTRAINTS
            and constraint_date is None
        ):
            # Date-bearing constraint without a date is a corrupt COM
            # row — Pydantic G7 would reject it. Fall back to ASAP
            # so the overall parse does not hard-fail on one row.
            self._defaulted[
                f"Constraint {constraint_type.name.replace('_', ' ').lower()} "
                f"had no readable date and is shown as As Soon As Possible"
            ].append(unique_id)
            constraint_type = ConstraintType.AS_SOON_AS_POSSIBLE

        # Percent complete — clamp [0, 100] (model G8).
        percent_complete = float(self._read(raw, unique_id, "PercentComplete", 0.0) or 0.0)
        percent_complete = max(0.0, min(100.0, percent_complete))

        # Task scheduling type — Task.Type (PjTaskFixedType).
        try:
            task_type_raw = int(self._read(raw, unique_id, "Type", 0) or 0)
        except (TypeError, ValueError):
            task_type_raw = 0
        task_type = (
            TaskType(task_type_raw)
            if task_type_raw in (0, 1, 2)
            else TaskType.FIXED_UNITS
        )

        # Booleans.
        is_milestone = bool(self._read(raw, unique_id, "Milestone", False))
        is_summary = bool(self._read(raw, unique_id, "Summary", False))
        is_critical = bool(self._read(raw, unique_id, "Critical", False))
        # Inactive tasks (parser gotcha P13): flag preserved, still parsed.
        is_active = bool(self._read(raw, unique_id, "Active", True))
        # ``is_loe`` / ``is_rolling_wave`` / ``is_schedule_margin`` are
        # custom MSP fields with no uniform COM surface. Default False.
        is_loe = bool(safe_get(raw, "IsLevelOfEffort", False))
        is_rolling_wave = bool(safe_get(raw, "IsRollingWave", False))
        is_schedule_margin = bool(safe_get(raw, "IsScheduleMargin", False))
        if safe_get(raw, "ExternalTask") is True:
            self._defaulted[
                "The row stands for a task in another project's file and is "
                "listed and counted here as if it were this file's own"
            ].append(unique_id)

        # Task-specific calendar override. ``Task.Calendar`` is the
        # calendar's name as a string, and the text "None" when the task
        # inherits the project default, in which case
        # calendar_hours_per_day stays None.
        task_calendar_hours_per_day: float | None = None
        task_calendar_name: str | None = None
        cal_obj = self._read(raw, unique_id, "Calendar")
        if cal_obj is not None:
            # An object with a Name is accepted as well as the string.
            if isinstance(cal_obj, str):
                task_calendar_name = cal_obj or None
            else:
                task_calendar_name = safe_get(cal_obj, "Name")
        if task_calendar_name and task_calendar_name != _NO_TASK_CALENDAR:
            hours = (calendar_hours or {}).get(task_calendar_name)
            if hours is None:
                self._defaulted[
                    f"{_CALENDAR_NOT_READ} {task_calendar_name!r} was not read. "
                    f"Microsoft Project's dates and slack follow its working "
                    f"hours and holidays; anything this tool calculates itself "
                    f"does not"
                ].append(unique_id)
            else:
                task_calendar_hours_per_day = hours

        # Resource count — len(Task.Assignments). COM exposes Count.
        assignments = self._read(raw, unique_id, "Assignments")
        if assignments is None:
            resource_count = 0
        else:
            count = safe_get(assignments, "Count")
            if count is None:
                try:
                    resource_count = sum(1 for _ in assignments)
                except TypeError:
                    resource_count = 0
            else:
                resource_count = int(count)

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
            deadline=deadline,
            duration_minutes=duration_minutes,
            remaining_duration_minutes=remaining_duration_minutes,
            actual_duration_minutes=actual_duration_minutes,
            baseline_duration_minutes=baseline_duration_minutes,
            total_slack_minutes=total_slack_minutes,
            free_slack_minutes=free_slack_minutes,
            constraint_type=constraint_type,
            constraint_date=constraint_date,
            percent_complete=percent_complete,
            task_type=task_type,
            is_milestone=is_milestone,
            is_summary=is_summary,
            is_critical_from_msp=is_critical,
            is_active=is_active,
            is_loe=is_loe,
            is_rolling_wave=is_rolling_wave,
            is_schedule_margin=is_schedule_margin,
            resource_count=resource_count,
            calendar_hours_per_day=task_calendar_hours_per_day,
        )

    # -- resources + assignments -----------------------------------------

    def _extract_resources(
        self, project: Any
    ) -> tuple[list[Resource], list[ResourceAssignment]]:
        """Build resource and assignment lists.

        Assignment resource-uid / task-uid pairs are filtered against
        the already-parsed task UIDs in :meth:`_extract_schedule`
        (Schedule's model_validator G11 handles the referential
        check). This method only reads; it does not validate.
        """
        resources: list[Resource] = []
        raw_resources = safe_get(project, "Resources")
        if raw_resources is not None:
            for raw in self._iter_collection(raw_resources, "resource"):
                if raw is None:
                    continue
                rid = safe_get(raw, "UniqueID")
                if rid is None:
                    continue
                try:
                    resources.append(
                        Resource(
                            unique_id=int(rid),
                            resource_id=int(safe_get(raw, "ID", 0) or 0),
                            name=safe_get(raw, "Name", "") or "",
                            resource_type=map_resource_type(
                                safe_get(raw, "Type")
                            ),
                            initials=safe_get(raw, "Initials", "") or "",
                            group=safe_get(raw, "Group", "") or "",
                            max_units=float(
                                safe_get(raw, "MaxUnits", 1.0) or 1.0
                            ),
                        )
                    )
                except ValueError as exc:
                    raise CorruptScheduleError(
                        f"Resource UniqueID={rid} failed validation: {exc}",
                        reason="a resource holds a value this tool cannot use",
                    ) from exc

        # Assignments are walked via each task's Assignments collection
        # rather than project.Assignments because older MS Project
        # vintages do not expose a project-level Assignments property.
        assignments: list[ResourceAssignment] = []
        raw_tasks = safe_get(project, "Tasks")
        if raw_tasks is not None:
            for raw_task in self._iter_collection(raw_tasks):
                if raw_task is None:
                    continue
                tuid = safe_get(raw_task, "UniqueID")
                if tuid is None:
                    continue
                raw_assigns = safe_get(raw_task, "Assignments")
                if raw_assigns is None:
                    continue
                for raw_a in self._iter_collection(raw_assigns, "resource assignment"):
                    if raw_a is None:
                        continue
                    ruid = safe_get(raw_a, "ResourceUniqueID")
                    if ruid is None or int(ruid) <= 0:
                        # Unassigned placeholder — skip.
                        continue
                    try:
                        assignments.append(
                            ResourceAssignment(
                                resource_unique_id=int(ruid),
                                task_unique_id=int(tuid),
                                units=float(
                                    safe_get(raw_a, "Units", 1.0) or 1.0
                                ),
                                work_minutes=cast_minutes(
                                    safe_get(raw_a, "Work")
                                ),
                            )
                        )
                    except ValueError as exc:
                        raise CorruptScheduleError(
                            f"Assignment (resource={ruid}, task={tuid}) "
                            f"failed validation: {exc}",
                            reason=f"a resource assignment on UID {tuid} holds a "
                            f"value this tool cannot use",
                        ) from exc

        return resources, assignments

    # -- calendar hours map (task-level override lookup) -----------------

    def _build_calendar_hours_map(self, project: Any) -> dict[str, float]:
        """Return a name→hours_per_day map from ``project.BaseCalendars``.

        **Empty on a real file.** Project's ``Calendar`` object documents
        no ``HoursPerDay``; its hours are only in ``WeekDays`` and
        ``WorkWeeks``, which nothing here reads yet. The lookup stays so
        that a reader able to supply the figure has somewhere to put it,
        and a task whose calendar does not resolve is recorded in
        ``reader_notes``.

        Used by :meth:`_build_task` to resolve a task-specific calendar
        assignment into a concrete ``calendar_hours_per_day`` value
        without a second COM walk. Calendars that do not expose a
        parseable ``HoursPerDay`` are omitted; the task-level resolver
        treats omission as "override unresolved" and falls back to the
        project default per Block 2 §4.2(3).
        """
        out: dict[str, float] = {}
        raw_calendars = safe_get(project, "BaseCalendars")
        if raw_calendars is None:
            return out
        for raw in self._iter_collection(raw_calendars):
            if raw is None:
                continue
            cal_name = safe_get(raw, "Name")
            if not cal_name:
                continue
            hpd_raw = safe_get(raw, "HoursPerDay")
            if hpd_raw is None:
                continue
            try:
                hpd = float(hpd_raw)
            except (TypeError, ValueError):
                continue
            if hpd > 0:
                out[cal_name] = hpd
        return out

    # -- calendars --------------------------------------------------------

    def _extract_calendars(
        self,
        project: Any,
        default_calendar_name: str,
        hours_per_day: float,
        working_days_per_week: int,
        minutes_per_week: int,
    ) -> list[Calendar]:
        """Build the :class:`Calendar` list.

        The project's default calendar is populated with the
        ``HoursPerDay`` / ``MinutesPerWeek`` values read at parse
        time. Additional per-task calendars (if any) are copied
        across with the same hours-per-day default; working-time
        exceptions are out of scope for Phase 1 (M8 overlay only
        reads ``hours_per_day`` per BUILD-PLAN §2.6).
        """
        calendars: list[Calendar] = []
        raw_calendars = safe_get(project, "BaseCalendars")
        if raw_calendars is None:
            # Fallback: synthesize a single default calendar so
            # downstream consumers always have at least one.
            calendars.append(
                Calendar(
                    name=default_calendar_name,
                    hours_per_day=hours_per_day,
                    working_days_per_week=working_days_per_week,
                    minutes_per_week=minutes_per_week,
                )
            )
            return calendars

        for raw in self._iter_collection(raw_calendars):
            if raw is None:
                continue
            try:
                calendars.append(
                    Calendar(
                        name=safe_get(raw, "Name", "Standard") or "Standard",
                        hours_per_day=hours_per_day,
                        working_days_per_week=working_days_per_week,
                        minutes_per_week=minutes_per_week,
                    )
                )
            except ValueError as exc:
                raise CorruptScheduleError(
                    f"Calendar failed validation: {exc}",
                    reason="a calendar holds a value this tool cannot use",
                ) from exc
        if not calendars:
            calendars.append(
                Calendar(
                    name=default_calendar_name,
                    hours_per_day=hours_per_day,
                    working_days_per_week=working_days_per_week,
                    minutes_per_week=minutes_per_week,
                )
            )
        return calendars

    # -- generic COM iterator --------------------------------------------

    def _iter_collection(self, raw: Any, counted_as: str | None = None) -> Any:
        """Iterate a COM collection by index when ``Count`` exists.

        Falls back to plain Python iteration for fixture paths. An item
        that raises is yielded as ``None``, and counted under
        ``counted_as`` when the caller has not already counted it.
        """
        count = safe_get(raw, "Count")
        if count is None:
            yield from raw
            return
        for i in range(1, int(count) + 1):
            try:
                item = when_free(partial(raw.Item, i))
            except ProjectBusyError:
                raise
            except Exception:  # noqa: BLE001
                if counted_as is not None:
                    self._unreadable_items[counted_as] += 1
                item = None
            yield item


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
