"""Integration tests for :class:`MPProjectParser`.

These tests exercise the parser end-to-end with synthetic COM-shaped
fixtures (``tests/fixtures``). They run on Linux CI because the
parser accepts injected ``dispatch`` / ``co_initialize`` /
``co_uninitialize`` callables. A separate test class verifies the
real-win32com import path gracefully raises COMUnavailableError
when pywin32 is absent (P1).

Parser gotcha coverage map
==========================

* P1  — COM unavailable path (``win32com`` absent)     → TestComUnavailable
* P2  — file not found                                  → TestFileOpenErrors
* P3  — corrupt file / mid-parse COM error              → TestCorruptSchedule
* P8  — naive COM datetime → tz-aware UTC               → TestTaskDates
* P9  — ASAP/ALAP with a stray constraint date          → TestConstraintNullOut
* P10 — summary tasks parsed, flag preserved            → TestTaskFlags
* P11 — milestone tasks parsed (zero duration legal)    → TestTaskFlags
* P12 — deleted / null tasks skipped                    → TestNullTasks
* P13 — inactive tasks parsed, flag preserved           → TestTaskFlags
* P14 — Quit called on error (no orphaned process)      → TestCleanup
* P15 — indexed iteration on large schedules            → TestLargeSchedule
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

from app.models.enums import ConstraintType, RelationType
from app.parsers import _com_helpers, com_parser
from app.parsers.com_parser import MPProjectParser, parse_mpp
from app.parsers.exceptions import (
    COMUnavailableError,
    CorruptScheduleError,
    MacroSecurityError,
    MPOpenError,
    ProjectBusyError,
)
from app.parsers.msproject_session import run_exclusively
from tests.fixtures import (
    FakeAssignment,
    FakeCalendar,
    FakeComError,
    FakeMSProjectApp,
    FakeProject,
    FakeResource,
    FakeTask,
    RowThatRaises,
    make_minimal_project,
)


def _dispatch_factory(app: FakeMSProjectApp):
    """Return a ``dispatch`` callable that always hands back ``app``."""

    def dispatch(prog_id: str) -> FakeMSProjectApp:
        assert prog_id == "MSProject.Application"
        return app

    return dispatch


@pytest.fixture(autouse=True)
def _no_waiting_for_an_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(com_parser, "_OWNER_SECONDS", 0.0)


def _parser_with(app: FakeMSProjectApp) -> MPProjectParser:
    """Construct a parser wired to ``app`` with no-op CoInit / CoUninit."""
    return MPProjectParser(
        dispatch=_dispatch_factory(app),
        co_initialize=lambda: None,
        co_uninitialize=lambda: None,
    )


# ---------------------------------------------------------------------------
# P1 — COM unavailable
# ---------------------------------------------------------------------------


class TestComUnavailable:
    def test_dispatch_raising_comunavailable_surfaces(self, tmp_path) -> None:
        """Parser gotcha P1: win32com missing → COMUnavailableError."""
        def dispatch(prog_id: str) -> Any:
            raise COMUnavailableError("win32com not installed")

        parser = MPProjectParser(
            dispatch=dispatch,
            co_initialize=lambda: None,
            co_uninitialize=lambda: None,
        )
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"stub")
        with pytest.raises(COMUnavailableError):
            parser.parse(mpp)

    def test_generic_dispatch_error_becomes_comunavailable(self, tmp_path) -> None:
        """Any Dispatch failure is surfaced as COMUnavailableError."""
        def dispatch(prog_id: str) -> Any:
            raise RuntimeError("OLE error 0x80040154 — class not registered")

        parser = MPProjectParser(
            dispatch=dispatch,
            co_initialize=lambda: None,
            co_uninitialize=lambda: None,
        )
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"stub")
        with pytest.raises(COMUnavailableError):
            parser.parse(mpp)


# ---------------------------------------------------------------------------
# P2 — file not found / unable to open
# ---------------------------------------------------------------------------


class TestFileOpenErrors:
    def test_missing_file_raises_mpopenerror(self) -> None:
        """Parser gotcha P2: missing file → MPOpenError (not IOError)."""
        app = FakeMSProjectApp(
            file_open_should_raise=FileNotFoundError("file not found"),
        )
        with _parser_with(app) as parser, pytest.raises(MPOpenError) as exc:
            parser.parse("/nonexistent/never-existed.mpp")
        assert "never-existed.mpp" in str(exc.value)

    def test_permission_denied_raises_mpopenerror(self, tmp_path) -> None:
        """A locked/unreadable file also routes through MPOpenError."""
        mpp = tmp_path / "locked.mpp"
        mpp.write_bytes(b"")
        app = FakeMSProjectApp(
            file_open_should_raise=PermissionError("file is locked"),
        )
        with _parser_with(app) as parser, pytest.raises(MPOpenError):
            parser.parse(mpp)

    def test_each_way_of_not_opening_gives_its_own_reason(self, tmp_path) -> None:
        """All four were one sentence guessing at three causes.

        On 2026-12-22 the first file ever dropped on a workstation failed
        in one of them, and nothing said which.
        """
        mpp = tmp_path / "Classified widget.mpp"
        mpp.write_bytes(b"")
        theirs = make_minimal_project()
        theirs.FullName = r"C:\Work\Theirs.mpp"
        refuses = FakeMSProjectApp()
        refuses.FileOpenEx = lambda path, *_: False  # type: ignore[method-assign]
        said = f"Cannot open '{mpp}'."
        cases = {
            "0x80020009 0x800A03EC": FakeMSProjectApp(
                file_open_should_raise=FakeComError(
                    -2147352567, "Exception occurred.", (0, "P", said, None, 0, -2146827284)
                )
            ),
            "(TypeError)": FakeMSProjectApp(file_open_should_raise=TypeError(said)),
            "answered that it did not open it": refuses,
            "a different file as the one open": FakeMSProjectApp(theirs),
        }
        reasons = []
        for expected, app in cases.items():
            with _parser_with(app) as parser, pytest.raises(MPOpenError) as exc:
                parser.parse(mpp)
            assert expected in exc.value.reason
            reasons.append(exc.value.reason)
        for app in (refuses, FakeMSProjectApp(file_open_should_raise=OSError("gone"))):
            with _parser_with(app) as parser, pytest.raises(MPOpenError) as exc:
                parser.parse(tmp_path / "absent.mpp")
            assert "was not on disk" in exc.value.reason
            reasons.append(exc.value.reason)
        assert len(set(reasons)) == len(cases) + 1
        assert not [r for r in reasons if "widget" in r or "Theirs" in r or str(tmp_path) in r]

    def test_the_log_says_why_and_not_which_file(self, tmp_path, monkeypatch, caplog) -> None:
        """At WARNING, the level that reaches the launcher's window unasked."""
        mpp = tmp_path / "Classified widget.mpp"
        mpp.write_bytes(b"")
        app = FakeMSProjectApp(
            file_open_should_raise=FakeComError(-2147467259, f"rejected {mpp}")
        )
        monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: app)
        monkeypatch.setitem(run_exclusively.__kwdefaults__, "list_pids", frozenset)
        with caplog.at_level("WARNING"), pytest.raises(MPOpenError):
            parse_mpp(mpp)
        (record,) = caplog.records
        assert "MPOpenError: the request failed (FakeComError 0x80004005)" in record.getMessage()
        assert "widget" not in caplog.text


# ---------------------------------------------------------------------------
# P3 — corrupt schedule / mid-parse COM error
# ---------------------------------------------------------------------------


class TestCorruptSchedule:
    def test_no_active_project_after_open(self, tmp_path) -> None:
        """Gotcha P3: FileOpen succeeded but ActiveProject is None."""
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")

        app = FakeMSProjectApp()
        # Force ActiveProject to remain None after FileOpen.
        app.FileOpenEx = lambda path, *_: True  # type: ignore[method-assign]
        with _parser_with(app) as parser, pytest.raises(CorruptScheduleError):
            parser.parse(mpp)

    def test_bad_unique_id_becomes_corrupt(self, tmp_path) -> None:
        """A task whose UniqueID is non-integer fails int() conversion;
        the parser must wrap that in CorruptScheduleError rather than
        leaking a ``ValueError`` / ``TypeError``.
        """
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        bad = FakeTask(unique_id="not-a-number", task_id=1, name="T")  # type: ignore[arg-type]
        project = FakeProject(tasks=[bad])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser, pytest.raises(CorruptScheduleError):
            parser.parse(mpp)

    def test_duplicate_unique_ids_becomes_corrupt(self, tmp_path) -> None:
        """Model G10 rejects duplicate UniqueIDs; parser surfaces as
        CorruptScheduleError.
        """
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        a = FakeTask(unique_id=1, task_id=1, name="A")
        b = FakeTask(unique_id=1, task_id=2, name="B")
        project = FakeProject(tasks=[a, b])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser, pytest.raises(CorruptScheduleError):
            parser.parse(mpp)


# ---------------------------------------------------------------------------
# Gotcha-2 ordering — Visible/DisplayAlerts set BEFORE FileOpen
# ---------------------------------------------------------------------------


class TestHeadlessOrdering:
    def test_visible_and_displayalerts_precede_fileopen(self, tmp_path) -> None:
        """Skill §3.2 Gotcha 2: headless flags set before FileOpen."""
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        app = FakeMSProjectApp(make_minimal_project())
        with _parser_with(app) as parser:
            parser.parse(mpp)

        # Both writes land before the FileOpen entry in the call log.
        fileopen_idx = next(
            i for i, s in enumerate(app.call_log) if s.startswith("FileOpenEx:")
        )
        visible_idx = next(
            i for i, s in enumerate(app.call_log) if s == "set:Visible=False"
        )
        alerts_idx = next(
            i
            for i, s in enumerate(app.call_log)
            if s == "set:DisplayAlerts=False"
        )
        assert visible_idx < fileopen_idx
        assert alerts_idx < fileopen_idx

    def test_readonly_true_on_fileopen(self, tmp_path) -> None:
        """Gotcha 9 — FileOpen ReadOnly=True."""
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        app = FakeMSProjectApp(make_minimal_project())
        with _parser_with(app) as parser:
            parser.parse(mpp)

        assert [options["ReadOnly"] for _, options in app.opened] == [True]

    def test_fileclose_save_zero(self, tmp_path) -> None:
        """Gotcha 9 — FileClose with Save=0 so source is never mutated."""
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        app = FakeMSProjectApp(make_minimal_project())
        with _parser_with(app) as parser:
            parser.parse(mpp)

        assert "FileClose:Save=0" in app.call_log


# ---------------------------------------------------------------------------
# P8 — task dates arrive tz-aware UTC
# ---------------------------------------------------------------------------


class TestTaskDates:
    def test_naive_datetime_becomes_utc_aware(self) -> None:
        """P8: COM returns naive; model sees UTC-aware."""
        t = FakeTask(
            unique_id=1,
            task_id=1,
            name="T",
            start=datetime(2025, 1, 1, 8, 0, 0),
            finish=datetime(2025, 1, 8, 17, 0, 0),
        )
        project = FakeProject(tasks=[t])

        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)

        task = schedule.tasks[0]
        assert task.start is not None
        assert task.start.tzinfo is UTC
        assert task.start == datetime(2025, 1, 1, 8, 0, 0, tzinfo=UTC)
        assert task.finish.tzinfo is UTC

    def test_status_date_sentinel_becomes_none(self) -> None:
        """Gotcha 6: OLE-zero normalizes to None."""
        project = make_minimal_project(status_date=datetime(1899, 12, 30))
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.status_date is None

    def test_status_date_na_string_becomes_none(self) -> None:
        project = make_minimal_project(status_date="NA")
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.status_date is None

    def test_status_date_set_is_preserved(self) -> None:
        project = make_minimal_project(status_date=datetime(2025, 3, 1))
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.status_date == datetime(2025, 3, 1, tzinfo=UTC)


def _parse_with(parser: MPProjectParser, project: FakeProject):
    """Drive ``parser.parse`` using the fixture ``project`` directly.

    Wraps a temp-file dance so tests don't need to create empty files
    on disk. The dispatch-injected FakeMSProjectApp serves the
    fixture project on FileOpen.
    """
    import os
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".mpp", delete=False) as tf:
        path = tf.name
    try:
        return parser.parse(path)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# P9 — ASAP/ALAP null out constraint_date
# ---------------------------------------------------------------------------


class TestConstraintNullOut:
    def test_asap_with_stray_constraint_date_nulled(self) -> None:
        """Gotcha P9: COM may return constraint_date on ASAP rows."""
        t = FakeTask(
            unique_id=1,
            task_id=1,
            name="T",
            constraint_type=0,  # ASAP
            constraint_date=datetime(2025, 1, 1),  # bogus — COM noise
        )
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        task = schedule.tasks[0]
        assert task.constraint_type is ConstraintType.AS_SOON_AS_POSSIBLE
        assert task.constraint_date is None

    def test_alap_with_stray_constraint_date_nulled(self) -> None:
        t = FakeTask(
            unique_id=1,
            task_id=1,
            name="T",
            constraint_type=1,  # ALAP
            constraint_date=datetime(2025, 1, 1),
        )
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.tasks[0].constraint_type is ConstraintType.AS_LATE_AS_POSSIBLE
        assert schedule.tasks[0].constraint_date is None

    def test_mso_preserves_constraint_date(self) -> None:
        t = FakeTask(
            unique_id=1,
            task_id=1,
            name="T",
            constraint_type=2,  # MSO
            constraint_date=datetime(2025, 3, 15),
        )
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        task = schedule.tasks[0]
        assert task.constraint_type is ConstraintType.MUST_START_ON
        assert task.constraint_date == datetime(2025, 3, 15, tzinfo=UTC)

    def test_mso_missing_date_falls_back_to_asap(self) -> None:
        """Date-bearing constraint without a date would fail G7;
        parser degrades to ASAP rather than hard-failing the parse.
        """
        t = FakeTask(
            unique_id=1,
            task_id=1,
            name="T",
            constraint_type=2,  # MSO
            constraint_date=None,
        )
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.tasks[0].constraint_type is ConstraintType.AS_SOON_AS_POSSIBLE


# ---------------------------------------------------------------------------
# P10 / P11 / P13 — task flags (summary, milestone, inactive)
# ---------------------------------------------------------------------------


class TestTaskFlags:
    def test_summary_task_parsed_and_flagged(self, tmp_path) -> None:
        """P10: summary tasks still parse; M4 filters them."""
        summary = FakeTask(
            unique_id=1,
            task_id=1,
            name="Summary",
            summary=True,
            outline_level=1,
        )
        child = FakeTask(
            unique_id=2, task_id=2, name="Child", summary=False, outline_level=2
        )
        project = FakeProject(tasks=[summary, child])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.tasks) == 2
        parsed_summary = next(t for t in schedule.tasks if t.unique_id == 1)
        assert parsed_summary.is_summary is True
        parsed_child = next(t for t in schedule.tasks if t.unique_id == 2)
        assert parsed_child.is_summary is False

    def test_milestone_zero_duration_legal(self, tmp_path) -> None:
        """P11: zero-duration milestone tasks are valid."""
        m = FakeTask(
            unique_id=1,
            task_id=1,
            name="M",
            milestone=True,
            duration=0,
        )
        project = FakeProject(tasks=[m])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.tasks[0].is_milestone is True
        assert schedule.tasks[0].duration_minutes == 0

    def test_critical_flag_preserved(self, tmp_path) -> None:
        t = FakeTask(unique_id=1, task_id=1, name="Crit", critical=True)
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.tasks[0].is_critical_from_msp is True

    def test_inactive_task_still_parsed(self, tmp_path) -> None:
        """P13: inactive tasks parse; flag preserved for M4 filter."""
        t = FakeTask(unique_id=1, task_id=1, name="Inactive", active=False)
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.tasks) == 1
        assert schedule.tasks[0].unique_id == 1
        assert schedule.tasks[0].is_active is False


# ---------------------------------------------------------------------------
# P12 — null / deleted tasks
# ---------------------------------------------------------------------------


class TestNullTasks:
    def test_none_row_skipped(self, tmp_path) -> None:
        """Gotcha 4 / P12: None entries in Tasks collection skip cleanly.

        Following tasks are not lost.
        """
        good1 = FakeTask(unique_id=1, task_id=1, name="A")
        good2 = FakeTask(unique_id=2, task_id=2, name="B")
        # The MS Project COM Tasks collection may contain None entries.
        project = FakeProject(tasks=[good1, None, good2])  # type: ignore[list-item]
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert [t.unique_id for t in schedule.tasks] == [1, 2]

    def test_null_unique_id_skipped(self, tmp_path) -> None:
        """P12: a row with null UniqueID is a deleted ghost — skip."""
        ghost = FakeTask(
            unique_id=None,  # type: ignore[arg-type]
            task_id=99,
            name=None,
        )
        good = FakeTask(unique_id=1, task_id=1, name="Real")
        project = FakeProject(tasks=[ghost, good])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert [t.unique_id for t in schedule.tasks] == [1]

    def test_null_name_and_duration_skipped(self, tmp_path) -> None:
        """P12 heuristic: UniqueID present but Name and Duration both
        null → ghost row, skip.
        """
        ghost = FakeTask(
            unique_id=1,
            task_id=1,
            name=None,
            duration=None,  # type: ignore[arg-type]
        )
        good = FakeTask(unique_id=2, task_id=2, name="Real")
        project = FakeProject(tasks=[ghost, good])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert [t.unique_id for t in schedule.tasks] == [2]


# ---------------------------------------------------------------------------
# Relations — predecessor-string parsing with Task ID → UniqueID translation
# ---------------------------------------------------------------------------


class TestRelations:
    def test_simple_predecessor(self, tmp_path) -> None:
        t1 = FakeTask(unique_id=100, task_id=1, name="A")
        t2 = FakeTask(unique_id=200, task_id=2, name="B", predecessors="1FS")
        project = FakeProject(tasks=[t1, t2])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.relations) == 1
        r = schedule.relations[0]
        assert r.predecessor_unique_id == 100
        assert r.successor_unique_id == 200
        assert r.relation_type is RelationType.FS

    def test_task_id_translated_to_unique_id(self, tmp_path) -> None:
        """P6: Task IDs in predecessor string → UniqueIDs via id_map.

        Task ID 1 maps to UniqueID 4217 below — simulating a task
        that was renumbered across versions.
        """
        t1 = FakeTask(unique_id=4217, task_id=1, name="A")
        t2 = FakeTask(unique_id=200, task_id=2, name="B", predecessors="1FS+2d")
        project = FakeProject(tasks=[t1, t2])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        r = schedule.relations[0]
        assert r.predecessor_unique_id == 4217
        # 2 working days * 8h * 60min = 960 minutes
        assert r.lag_minutes == 960

    def test_unknown_task_id_in_predecessor_raises(self, tmp_path) -> None:
        """P7: predecessor referencing non-existent Task ID → corrupt."""
        t1 = FakeTask(unique_id=1, task_id=1, name="A", predecessors="99FS")
        project = FakeProject(tasks=[t1])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser, pytest.raises(CorruptScheduleError):
            _parse_with(parser, project)

    def test_empty_predecessor_is_ok(self, tmp_path) -> None:
        """P4: empty predecessor string yields no relations."""
        t1 = FakeTask(unique_id=1, task_id=1, name="A", predecessors="")
        project = FakeProject(tasks=[t1])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.relations == []

    def test_multiple_predecessors(self, tmp_path) -> None:
        t1 = FakeTask(unique_id=100, task_id=1, name="A")
        t2 = FakeTask(unique_id=200, task_id=2, name="B")
        t3 = FakeTask(
            unique_id=300, task_id=3, name="C", predecessors="1FS,2SS+1d"
        )
        project = FakeProject(tasks=[t1, t2, t3])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.relations) == 2


# ---------------------------------------------------------------------------
# Resources + calendars
# ---------------------------------------------------------------------------


class TestResourcesAndCalendars:
    def test_resources_parsed(self, tmp_path) -> None:
        r = FakeResource(unique_id=1, resource_id=1, name="Alice")
        project = FakeProject(
            tasks=[FakeTask(unique_id=1, task_id=1, name="T")],
            resources=[r],
        )
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.resources) == 1
        assert schedule.resources[0].unique_id == 1

    def test_assignments_parsed(self, tmp_path) -> None:
        a = FakeAssignment(resource_unique_id=1, task_unique_id=1, units=0.5, work=480)
        t = FakeTask(unique_id=1, task_id=1, name="T", assignments=[a])
        r = FakeResource(unique_id=1, resource_id=1, name="Alice")
        project = FakeProject(tasks=[t], resources=[r])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.assignments) == 1
        assert schedule.assignments[0].units == 0.5
        assert schedule.assignments[0].work_minutes == 480
        # resource_count derived from len(Task.Assignments)
        assert schedule.tasks[0].resource_count == 1

    def test_default_calendar_captured(self, tmp_path) -> None:
        project = make_minimal_project()
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.default_calendar_name == "Standard"
        assert len(schedule.calendars) >= 1
        assert schedule.calendars[0].hours_per_day == 8.0

    def test_nonstandard_calendar_factors(self, tmp_path) -> None:
        """A 10h day / 4d week project propagates into the calendar."""
        project = make_minimal_project()
        project.HoursPerDay = 10.0
        project.HoursPerWeek = 40.0
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.calendars[0].hours_per_day == 10.0
        assert schedule.calendars[0].working_days_per_week == 4


# ---------------------------------------------------------------------------
# M1.1 — calendar hours-per-day propagation (Schedule + Task denormalized)
# ---------------------------------------------------------------------------


class TestCalendarHoursPerDayPropagation:
    def test_parser_populates_project_calendar_hours_per_day(self) -> None:
        """Project HoursPerDay=8.0 → Schedule.project_calendar_hours_per_day."""
        project = make_minimal_project()
        assert project.HoursPerDay == 8.0
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.project_calendar_hours_per_day == 8.0

    def test_parser_populates_project_calendar_hours_per_day_10h(self) -> None:
        """Project HoursPerDay=10.0 propagates to the Schedule field."""
        project = make_minimal_project()
        project.HoursPerDay = 10.0
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.project_calendar_hours_per_day == 10.0

    def test_parser_task_without_task_calendar_has_none(self) -> None:
        """A task with no task-specific calendar has calendar_hours_per_day=None."""
        project = make_minimal_project()
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert all(t.calendar_hours_per_day is None for t in schedule.tasks)

    @pytest.mark.parametrize("given", ["its name", "an object with a name"])
    def test_a_task_calendars_hours_are_not_known_and_are_named_as_not_read(
        self, given: str
    ) -> None:
        """Also when the calendar is in the project's own list.

        Two tests here had 24 hours a day come back, from a
        ``Calendar.HoursPerDay`` that only the double had.
        """
        nights = FakeCalendar(name="Nights")
        task = FakeTask(
            unique_id=1, task_id=1, calendar="Nights" if given == "its name" else nights
        )
        project = FakeProject(tasks=[task], calendars=[FakeCalendar(), nights])
        with _parser_with(FakeMSProjectApp(project)) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.tasks[0].calendar_hours_per_day is None
        assert len(schedule.reader_notes) == 1
        assert schedule.reader_notes[0].startswith("Task calendar 'Nights' was not read")

    def test_parser_task_with_unresolvable_calendar_name_falls_back_to_none(
        self, caplog
    ) -> None:
        """Unresolvable task calendar name → None + warning log."""
        standard = FakeCalendar(name="Standard")
        t = FakeTask(
            unique_id=1,
            task_id=1,
            name="orphan-calendar",
            calendar="NotInProject",
        )
        project = FakeProject(tasks=[t], calendars=[standard])
        app = FakeMSProjectApp(project)
        with caplog.at_level("WARNING", logger="app.parsers.com_parser"):
            with _parser_with(app) as parser:
                schedule = _parse_with(parser, project)
        assert schedule.tasks[0].calendar_hours_per_day is None
        messages = [rec.getMessage() for rec in caplog.records]
        assert messages == ["1 task(s) have a calendar of their own, which was not read"]
        # The calendar's name is file content (cui-compliance §2d).
        assert not any("NotInProject" in text for text in messages)
        assert any("NotInProject" in note for note in schedule.reader_notes)


# ---------------------------------------------------------------------------
# P14 — cleanup on error (Quit called even if parse raises)
# ---------------------------------------------------------------------------


class TestCleanup:
    def test_quit_called_on_successful_parse(self, tmp_path) -> None:
        app = FakeMSProjectApp(make_minimal_project())
        with _parser_with(app) as parser:
            _parse_with(parser, app._project)
        assert app.quit_called is True

    def test_quit_called_on_mpopen_failure(self, tmp_path) -> None:
        """P14: FileOpen failure must still Quit the app."""
        app = FakeMSProjectApp(
            file_open_should_raise=FileNotFoundError("missing"),
        )
        with _parser_with(app) as parser:
            with pytest.raises(MPOpenError):
                parser.parse("/does-not-exist.mpp")
        assert app.quit_called is True

    def test_quit_called_on_corrupt_parse(self, tmp_path) -> None:
        """P14: mid-parse failure must still Quit the app."""
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        bad = FakeTask(unique_id="bogus", task_id=1, name="T")  # type: ignore[arg-type]
        project = FakeProject(tasks=[bad])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            with pytest.raises(CorruptScheduleError):
                parser.parse(mpp)
        assert app.quit_called is True

    def test_co_uninitialize_called_after_close(self, tmp_path) -> None:
        """CoUninitialize must fire on close() even on failure."""
        counter = {"called": 0}

        def counting_uninit() -> None:
            counter["called"] += 1

        app = FakeMSProjectApp(make_minimal_project())
        parser = MPProjectParser(
            dispatch=_dispatch_factory(app),
            co_initialize=lambda: None,
            co_uninitialize=counting_uninit,
        )
        with parser:
            _parse_with(parser, app._project)
        assert counter["called"] == 1

    def test_close_is_idempotent(self, tmp_path) -> None:
        """Double-close must not raise."""
        app = FakeMSProjectApp(make_minimal_project())
        parser = MPProjectParser(
            dispatch=_dispatch_factory(app),
            co_initialize=lambda: None,
            co_uninitialize=lambda: None,
        )
        with parser:
            _parse_with(parser, app._project)
        parser.close()  # second close — no-op
        assert app.quit_called is True


# ---------------------------------------------------------------------------
# P15 — large schedule performance (indexed iteration)
# ---------------------------------------------------------------------------


class TestLargeSchedule:
    def test_ten_thousand_tasks_parses(self, tmp_path) -> None:
        """P15: parser iterates by index; 10k tasks parse under a
        reasonable ceiling (generous in mock — target is <5min on
        real COM for the same size; unmockable in CI).
        """
        tasks = [
            FakeTask(
                unique_id=i,
                task_id=i,
                name=f"T{i}",
                duration=480,
                remaining_duration=480,
            )
            for i in range(1, 10_001)
        ]
        project = FakeProject(tasks=tasks)
        app = FakeMSProjectApp(project)
        import time

        started = time.monotonic()
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        elapsed = time.monotonic() - started
        assert len(schedule.tasks) == 10_000
        # Mocked fixture is in-process; 30s is a loose upper bound.
        assert elapsed < 30.0

    @pytest.mark.parametrize(
        ("which", "of_what"),
        [
            ("Tasks", "rows in its task table"),
            ("Resources", "rows in its resource table"),
            ("BaseCalendars", "base calendars"),
            ("Assignments", "resource assignments on UID 7"),
        ],
    )
    @pytest.mark.parametrize("strict", [True, False])
    def test_a_collection_that_will_not_give_its_count_gives_no_schedule(
        self, which: str, of_what: str, strict: bool
    ) -> None:
        """It was walked without one, and whatever came was taken for all of it."""

        class Countless:
            def __iter__(self) -> Any:
                return iter([FakeTask(unique_id=7, task_id=1)])

            def Item(self, _i: int) -> Any:
                return FakeTask(unique_id=7, task_id=1)

        task = FakeTask(unique_id=7, task_id=1)
        project = FakeProject(tasks=[task])
        with _parser_with(FakeMSProjectApp(project)) as parser:
            parser._strict_links = strict
            assert len(_parse_with(parser, project).tasks) == 1

        setattr(task if which == "Assignments" else project, which, Countless())
        with _parser_with(FakeMSProjectApp(project)) as parser:
            parser._strict_links = strict
            with pytest.raises(CorruptScheduleError) as exc:
                _parse_with(parser, project)
        assert exc.value.reason == (
            f"Microsoft Project would not give the number of {of_what} (AttributeError)"
        )

    @pytest.mark.parametrize("which", ["Tasks", "Assignments"])
    def test_a_count_refused_the_second_time_gives_no_schedule_either(self, which: str) -> None:
        """Both are counted twice, and the assignments are read the second time.

        They would be missing from a schedule that said nothing about it.
        """

        class CountedOnce:
            def __init__(self, item: object) -> None:
                self._item, self._asked = item, 0

            @property
            def Count(self) -> int:
                self._asked += 1
                if self._asked > 1:
                    raise FakeComError(-2147023174, "The RPC server is unavailable.")
                return 1

            def Item(self, _i: int) -> object:
                return self._item

        assignment = FakeAssignment(resource_unique_id=1, task_unique_id=7)
        task = FakeTask(unique_id=7, task_id=1, assignments=[assignment])
        project = FakeProject(tasks=[task], resources=[FakeResource(unique_id=1)])
        if which == "Tasks":
            project.Tasks = CountedOnce(task)
        else:
            task.Assignments = CountedOnce(assignment)
        with _parser_with(FakeMSProjectApp(project)) as parser:
            with pytest.raises(CorruptScheduleError) as exc:
                _parse_with(parser, project)
        what = "rows in its task table" if which == "Tasks" else "resource assignments on UID 7"
        assert what in exc.value.reason
        # A Project that has gone away is told by its number and nothing else.
        assert "0x800706BA" in exc.value.reason


# ---------------------------------------------------------------------------
# Module-level convenience / top-level parse_mpp
# ---------------------------------------------------------------------------


class TestParseMppConvenience:
    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Linux-only COMUnavailableError path; Windows path tested separately",
    )
    def test_parse_mpp_on_linux_raises_comunavailable(self, tmp_path) -> None:
        """parse_mpp uses the default Dispatch which requires win32com.

        On Linux CI, win32com is unavailable → COMUnavailableError.
        """
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"stub")
        with pytest.raises(COMUnavailableError):
            parse_mpp(mpp)


# ---------------------------------------------------------------------------
# Silence unused-import warnings for references kept for future use.
# ---------------------------------------------------------------------------


_UNUSED = (ConstraintType, MagicMock)


# ---------------------------------------------------------------------------
# Extra coverage — rare branches that are safely testable on Linux
# ---------------------------------------------------------------------------


class TestRareBranches:
    def test_project_with_no_tasks_collection(self, tmp_path) -> None:
        """Defensive: project.Tasks is None → empty schedule."""
        project = FakeProject()
        project.Tasks = None  # type: ignore[assignment]
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.tasks == []

    def test_project_with_no_calendars_synthesizes_default(self, tmp_path) -> None:
        """Defensive: project.BaseCalendars is None → synthesized default."""
        project = make_minimal_project()
        project.BaseCalendars = None  # type: ignore[assignment]
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.calendars) >= 1
        assert schedule.calendars[0].name == "Standard"

    def test_project_with_empty_calendars_synthesizes_default(self, tmp_path) -> None:
        """Defensive: project.BaseCalendars is an empty iterable → default."""
        project = make_minimal_project()
        project.BaseCalendars = []  # type: ignore[assignment]
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert len(schedule.calendars) >= 1

    def test_invalid_task_type_defaults_to_fixed_units(self, tmp_path) -> None:
        """A garbage Task.Type falls back to FIXED_UNITS (model default)."""
        t = FakeTask(unique_id=1, task_id=1, name="T")
        t.Type = "garbage"  # type: ignore[attr-defined]
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        # FIXED_UNITS is the MSP default; we do not crash on bad input.
        assert schedule.tasks[0].task_type.value == 0

    def test_task_with_no_assignments_collection(self, tmp_path) -> None:
        t = FakeTask(unique_id=1, task_id=1, name="T")
        t.Assignments = None  # type: ignore[attr-defined]
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.tasks[0].resource_count == 0

    def test_assignment_with_null_resource_uid_skipped(self, tmp_path) -> None:
        """Unassigned placeholders (ResourceUniqueID null) are skipped."""
        t = FakeTask(
            unique_id=1,
            task_id=1,
            name="T",
            assignments=[FakeAssignment(resource_unique_id=0, task_unique_id=1)],
        )
        project = FakeProject(tasks=[t])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        # Assignment with resource_uid == 0 is treated as a placeholder
        # and does NOT land in schedule.assignments.
        assert schedule.assignments == []

    def test_resource_with_null_unique_id_skipped(self, tmp_path) -> None:
        r = FakeResource(unique_id=0, resource_id=1, name="ghost")
        r.UniqueID = None  # type: ignore[attr-defined]
        project = make_minimal_project()
        project.Resources = [r]  # type: ignore[assignment]
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.resources == []


# ---------------------------------------------------------------------------
# What the parser asks Microsoft Project for, against what Project has
# ---------------------------------------------------------------------------


class TestStopAndResume:
    """Where a started task's finished part ends and where the rest goes on."""

    @staticmethod
    def _read(**progress: Any) -> Any:
        project = FakeProject(tasks=[FakeTask(unique_id=9, task_id=1, **progress)])
        with _parser_with(FakeMSProjectApp(project)) as parser:
            return _parse_with(parser, project)

    def test_each_comes_from_its_own_property(self) -> None:
        schedule = self._read(
            percent_complete=40.0,
            stop=datetime(2026, 3, 31, 17),
            resume=datetime(2026, 4, 1, 8),
        )
        task = schedule.tasks[0]
        assert task.stop == datetime(2026, 3, 31, 17, tzinfo=UTC)
        assert task.resume == datetime(2026, 4, 1, 8, tzinfo=UTC)
        assert schedule.reader_notes == []

    def test_one_without_the_other_is_kept_as_it_is(self) -> None:
        """Nothing is evened out, though a finished task had both when it was seen."""
        finish = datetime(2026, 3, 31, 17)
        task = self._read(percent_complete=100.0, actual_finish=finish, stop=finish).tasks[0]
        assert task.stop == task.actual_finish == finish.replace(tzinfo=UTC)
        assert task.resume is None

    def test_na_is_the_files_own_answer_and_leaves_no_note(self) -> None:
        started = self._read(stop=datetime(2026, 3, 31, 17)).tasks[0]
        assert started.stop is not None  # or what follows would prove nothing
        schedule = self._read()
        assert (schedule.tasks[0].stop, schedule.tasks[0].resume) == (None, None)
        assert schedule.reader_notes == []

    @pytest.mark.parametrize("prop", ["stop", "resume"])
    def test_an_answer_that_is_no_date_is_not_shown_as_no_progress(self, prop: str) -> None:
        schedule = self._read(percent_complete=40.0, **{prop: "Thu 3/5/26 5:00 PM"})
        assert getattr(schedule.tasks[0], prop) is None
        assert schedule.reader_notes == [
            f"{prop.title()} is not a date this tool can read and is shown as blank, "
            f"for 1 task(s): UID 9"
        ]
        for empty in ("NA", " na ", "", None):
            assert self._read(**{prop: empty}).reader_notes == []

    @pytest.mark.parametrize("prop", ["Stop", "Resume"])
    def test_a_refusal_is_not_shown_as_no_progress(self, prop: str) -> None:
        task = FakeTask(unique_id=9, task_id=1)
        delattr(task, prop)
        project = FakeProject(tasks=[task])
        with _parser_with(FakeMSProjectApp(project)) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.reader_notes == [
            f"{prop} could not be read and is shown as blank or zero, for 1 task(s): UID 9"
        ]
        # Neither decides whether slack is Project's own.
        assert schedule.slack_is_from_project


class TestDocumentedProperties:
    """``safe_get`` turns a property that does not exist into a default.

    So a wrong name is not an error; it is the same plausible constant for
    every file. The parser read ``MinutesPerWeek``, ``DefaultCalendarName``
    and ``Calendars`` from a ``Project`` that has none of them, and the
    fakes supplied all three.
    """

    def test_the_week_and_the_calendar_are_the_files_own(self) -> None:
        project = FakeProject(
            tasks=[FakeTask(unique_id=1, task_id=1)],
            calendars=[FakeCalendar(name="Standard"), FakeCalendar(name="Four Tens")],
            hours_per_day=10.0,
            hours_per_week=60.0,
            default_calendar_name="Four Tens",
        )
        with _parser_with(FakeMSProjectApp(project)) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.default_calendar_name == "Four Tens"
        assert [c.name for c in schedule.calendars] == ["Standard", "Four Tens"]
        assert schedule.calendars[0].minutes_per_week == 3600
        assert schedule.calendars[0].working_days_per_week == 6

    def test_a_lag_in_weeks_uses_the_files_own_week(self) -> None:
        """``MinutesPerWeek`` defaulted to 2400, a four-day week at 10 h."""
        project = FakeProject(
            tasks=[
                FakeTask(unique_id=1, task_id=1),
                FakeTask(unique_id=2, task_id=2, predecessors="1FS+1 wk"),
            ],
            hours_per_day=10.0,
            hours_per_week=50.0,
        )
        with _parser_with(FakeMSProjectApp(project)) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.relations[0].lag_minutes == 5 * 10 * 60

    @pytest.mark.parametrize("week", [60.0, 84.0, 168.0])
    def test_a_long_week_at_eight_hours_a_day_is_read(self, week: float) -> None:
        """Seven and a half days is not a reason to refuse the file."""
        project = FakeProject(tasks=[FakeTask(unique_id=1, task_id=1)], hours_per_week=week)
        with _parser_with(FakeMSProjectApp(project)) as parser:
            schedule = _parse_with(parser, project)
        assert schedule.calendars[0].working_days_per_week == 7
        assert schedule.calendars[0].minutes_per_week == week * 60

    def test_the_text_none_is_not_a_calendar(self, caplog) -> None:
        """``Task.Calendar`` is the string ``"None"`` when there is none."""
        project = FakeProject(tasks=[FakeTask(unique_id=1, task_id=1, calendar="None")])
        with caplog.at_level("WARNING", logger="app.parsers.com_parser"):
            with _parser_with(FakeMSProjectApp(project)) as parser:
                schedule = _parse_with(parser, project)
        assert schedule.reader_notes == []
        assert caplog.records == []


class TestReaderNotes:
    def _tolerant(self, project: FakeProject, **kwargs: Any):
        app = FakeMSProjectApp(project)
        with MPProjectParser(
            dispatch=_dispatch_factory(app),
            co_initialize=lambda: None,
            co_uninitialize=lambda: None,
            **kwargs,
        ) as parser:
            return _parse_with(parser, project)

    @pytest.mark.parametrize(
        "link", ["C:\\other\\master.mpp\\12", "1FS+50%", "99", "2"]
    )
    def test_an_unreadable_link_costs_one_link_only_when_asked(self, link: str) -> None:
        """Another project's file, a percent lag, a missing row, itself."""
        project = FakeProject(
            tasks=[
                FakeTask(unique_id=10, task_id=1),
                FakeTask(unique_id=20, task_id=2, predecessors=f"1,{link}"),
            ]
        )
        with pytest.raises(CorruptScheduleError):
            self._tolerant(project)

        schedule = self._tolerant(project, strict_links=False)
        assert [r.predecessor_unique_id for r in schedule.relations] == [10]
        assert len(schedule.reader_notes) == 1
        assert schedule.reader_notes[0].startswith("UID 20 has a predecessor link")
        assert "by row ID and not by UID" in schedule.reader_notes[0]
        assert schedule.reader_notes[0].endswith(link)
        assert schedule.tasks_with_unread_links == [20]

    def test_a_substituted_zero_and_a_dropped_constraint_are_recorded(self) -> None:
        slackless = FakeTask(unique_id=7, task_id=1)
        del slackless.TotalSlack
        undated = FakeTask(unique_id=8, task_id=2, constraint_type=2)
        schedule = self._tolerant(FakeProject(tasks=[slackless, undated]))
        notes = " / ".join(schedule.reader_notes)
        assert "TotalSlack could not be read and is shown as blank or zero" in notes
        assert "for 1 task(s): UID 7" in notes
        assert "must start on had no readable date" in notes
        assert "UID 8" in notes

    @pytest.mark.parametrize(
        "prop",
        ["Predecessors", "Critical", "PercentComplete", "ConstraintType", "BaselineStart"],
    )
    def test_a_field_project_refuses_to_give_is_not_stated_as_empty(self, prop: str) -> None:
        """``0 % complete`` and ``no predecessor`` are claims about the file."""
        task = FakeTask(unique_id=5, task_id=1)
        delattr(task, prop)
        schedule = self._tolerant(FakeProject(tasks=[task]), strict_links=False)
        assert schedule.reader_notes == [
            f"{prop} could not be read and is shown as blank or zero, for 1 task(s): UID 5"
        ]

    def test_a_predecessor_list_that_cannot_be_read_is_not_an_empty_one(self) -> None:
        """The dashboard would compute a critical path with the links missing."""
        task = FakeTask(unique_id=20, task_id=2, predecessors="1")
        del task.Predecessors
        project = FakeProject(tasks=[FakeTask(unique_id=10, task_id=1), task])
        with pytest.raises(CorruptScheduleError, match="predecessor list of UniqueID=20"):
            self._tolerant(project)
        schedule = self._tolerant(project, strict_links=False)
        assert schedule.tasks_with_unread_links == [20]
        assert schedule.relations == []

    @pytest.mark.parametrize("empty", [None, "", " "])
    def test_a_predecessor_list_that_is_empty_is_still_read_as_one(self, empty) -> None:
        project = FakeProject(tasks=[FakeTask(unique_id=10, task_id=1, predecessors=empty)])
        schedule = self._tolerant(project)
        assert schedule.tasks_with_unread_links == []
        assert schedule.reader_notes == []

    def test_an_ordinary_task_leaves_no_notes(self) -> None:
        assert self._tolerant(make_minimal_project()).reader_notes == []

    def test_a_note_about_many_tasks_is_cut_into_notes_that_say_what_they_are(self) -> None:
        tasks = [FakeTask(unique_id=i, task_id=i, calendar="Nights") for i in range(1, 1001)]
        notes = self._tolerant(FakeProject(tasks=tasks)).reader_notes
        assert len(notes) == 3
        assert all("Task calendar 'Nights' was not read" in note for note in notes)
        assert "1000 task(s), 401 to 800 of them here: UID 401, " in notes[1]

    def test_a_screen_gets_one_sentence_for_each_kind_and_no_uids(self) -> None:
        """Two calendars came out as "6 items" and four hundred UIDs."""
        tasks = [
            FakeTask(unique_id=i, task_id=i, calendar="Nights" if i > 100 else "Days")
            for i in range(1, 1001)
        ]
        tasks[4].Predecessors = "99999"
        schedule = self._tolerant(FakeProject(tasks=tasks), strict_links=False)
        assert len(schedule.reader_notes) == 5
        assert len(schedule.reader_summary) == 3
        links, days, nights = schedule.reader_summary
        assert links.startswith("1 predecessor link(s) were not read")
        assert days.startswith("Task calendar 'Days' was not read")
        assert days.endswith("for 100 task(s)")
        assert nights.endswith("for 900 task(s)")
        assert "UID" not in " ".join(schedule.reader_summary)

    def test_the_window_gets_one_line_and_not_one_for_every_task(self, caplog) -> None:
        tasks = [FakeTask(unique_id=i, task_id=i, calendar="Nights") for i in range(1, 51)]
        with caplog.at_level("WARNING", logger="app.parsers.com_parser"):
            self._tolerant(FakeProject(tasks=tasks))
        assert [r.getMessage() for r in caplog.records] == [
            "50 task(s) have a calendar of their own, which was not read"
        ]

    def test_slack_is_projects_only_when_every_task_gave_it(self) -> None:
        def project(**broken: Any) -> FakeProject:
            tasks = [FakeTask(unique_id=i, task_id=i) for i in (1, 2)]
            for prop, value in broken.items():
                if value is None:
                    delattr(tasks[1], prop)
                else:
                    setattr(tasks[1], prop, value)
            return FakeProject(tasks=tasks)

        assert self._tolerant(project()).slack_is_from_project
        assert self._tolerant(project(BaselineStart=None)).slack_is_from_project
        for prop in (
            "TotalSlack",
            "FreeSlack",
            "EarlyStart",
            "EarlyFinish",
            "LateStart",
            "LateFinish",
        ):
            assert not self._tolerant(project(**{prop: None})).slack_is_from_project, prop
        assert not self._tolerant(project(TotalSlack="#ERROR")).slack_is_from_project

    def test_where_the_time_went_is_kept(self) -> None:
        project = FakeProject(tasks=[FakeTask(unique_id=i, task_id=i) for i in range(1, 4)])
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            _parse_with(parser, project)
            assert list(parser.timings) == [
                "starting Project and opening the file",
                *(f"tasks, quarter {n} of 4" for n in (1, 2, 3, 4)),
                "resources and assignments",
            ]
            assert min(parser.timings.values()) >= 0

    def test_a_placeholder_for_another_projects_task_is_noted(self) -> None:
        task = FakeTask(unique_id=50, task_id=1)
        task.ExternalTask = True
        notes = self._tolerant(FakeProject(tasks=[task])).reader_notes
        assert "another project's file" in notes[0]
        assert notes[0].endswith("UID 50")

    def test_a_row_that_raises_is_counted(self) -> None:
        project = FakeProject(tasks=[FakeTask(unique_id=1, task_id=1), RowThatRaises()])
        schedule = self._tolerant(project)
        assert len(schedule.tasks) == 1
        assert schedule.reader_notes[0].startswith("1 row(s) of the task table")

    def test_notes_do_not_carry_over_to_the_next_file(self) -> None:
        bad = FakeProject(tasks=[FakeTask(unique_id=8, task_id=1, constraint_type=2)])
        app = FakeMSProjectApp(bad)
        with _parser_with(app) as parser:
            assert _parse_with(parser, bad).reader_notes
            app._project = FakeProject(tasks=[FakeTask(unique_id=1, task_id=1)])
            assert _parse_with(parser, app._project).reader_notes == []

    def test_slack_missing_from_one_file_is_not_missing_from_the_next(self) -> None:
        good, bad = (FakeTask(unique_id=1, task_id=1) for _ in "ab")
        del bad.TotalSlack
        app = FakeMSProjectApp(FakeProject(tasks=[bad]))
        with _parser_with(app) as parser:
            assert not _parse_with(parser, app._project).slack_is_from_project
            app._project = FakeProject(tasks=[good])
            assert _parse_with(parser, app._project).slack_is_from_project


class TestUnattendedOpen:
    def test_macros_are_off_and_no_question_is_invited(self) -> None:
        """A schedule under review came from someone else."""
        app = FakeMSProjectApp(make_minimal_project())
        with _parser_with(app) as parser:
            _parse_with(parser, app._project)
        opened = next(i for i, s in enumerate(app.call_log) if s.startswith("FileOpenEx:"))
        assert app.call_log.index("set:AutomationSecurity=3") < opened
        ((_, options),) = app.opened
        assert options == {
            "ReadOnly": True,
            "NoAuto": True,
            "openPool": 4,
            "IgnoreReadOnlyRecommended": True,
            "DoNotLoadFromEnterprise": True,
        }
        assert "Quit:SaveChanges=0" in app.call_log

    def test_the_gaps_are_what_pywin32_sends_as_not_given(self, monkeypatch) -> None:
        """``None`` would arrive as a value, and ``Missing`` ends the list.

        Run against the Windows ``pywin32`` 312 with a stand-in for
        Project, 2026-12-22: ``Empty`` arrives as "parameter not found"
        and everything after it still arrives.
        """
        pythoncom = MagicMock()
        monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
        arguments = com_parser.open_arguments(com_parser.OPEN_OPTIONS)
        assert len(arguments) == len(com_parser.OPEN_ORDER)
        given = dict(zip(com_parser.OPEN_ORDER, arguments, strict=True))
        gaps = {name for name, value in given.items() if value is pythoncom.Empty}
        assert gaps == set(com_parser.OPEN_ORDER) - set(com_parser.OPEN_OPTIONS)
        assert com_parser.open_arguments({"ReadOnly": True}) == [True]

    def test_the_order_is_the_documented_one(self) -> None:
        """Copied from Microsoft's page for ``FileOpenEx``, 2026-12-22.

        Written out here because the fake takes its order from the parser,
        and would agree with a wrong one.
        """
        documented = (
            "Name, ReadOnly, Merge, TaskInformation, Table, Sheet, NoAuto, UserID, "
            "DatabasePassWord, FormatID, Map, openPool, Password, WriteResPassword, "
            "IgnoreReadOnlyRecommended, XMLName, DoNotLoadFromEnterprise"
        )
        assert ("Name", *com_parser.OPEN_ORDER) == tuple(documented.split(", "))

    def test_the_fake_takes_no_named_argument(self) -> None:
        """Neither does Project's object, when it was wrapped too early.

        That is how the first two workstation reads failed: ``TypeError``
        on ``ReadOnly``, reported as a file Project would not open.
        """
        app = FakeMSProjectApp()
        for call in (app.FileOpenEx, app.FileClose, app.Quit):
            with pytest.raises(TypeError):
                call("x.mpp", ReadOnly=True)

    @pytest.mark.parametrize("accepted", [True, False])
    def test_methods_are_declared_before_anything_is_opened(self, accepted: bool) -> None:
        """pywin32 otherwise asks for ``FileOpenEx`` with no arguments."""

        class WithoutTypeInformation(FakeMSProjectApp):
            def _FlagAsMethod(self, *names: str) -> None:
                self.call_log.append(f"methods:{names}")
                if not accepted:
                    raise FakeComError(-2147352570, "Unknown name.")

        app = WithoutTypeInformation(make_minimal_project())
        with _parser_with(app) as parser:
            parser.parse("x.mpp")
        declared = app.call_log.index("methods:('FileNew', 'FileOpenEx', 'FileClose', 'Quit')")
        assert declared < app.call_log.index(
            next(entry for entry in app.call_log if entry.startswith("FileOpenEx:"))
        )

    def test_every_call_waits_while_project_is_busy(self, monkeypatch) -> None:
        """One refusal of ``Quit`` left a hidden Project blocking every later read."""
        monkeypatch.setattr(_com_helpers, "_BUSY_PAUSE_SECONDS", 0)
        refused: set[str] = set()

        def busy_once(what: str) -> None:
            if what not in refused:
                refused.add(what)
                raise FakeComError(-2147418111, "busy")

        class Rows:
            Count = 2

            def Item(self, i: int) -> FakeTask:
                busy_once(f"row {i}")
                return FakeTask(unique_id=i, task_id=i, name=f"T{i}")

        class Busy(FakeMSProjectApp):
            def __setattr__(self, name: str, value: object) -> None:
                if vars(self).get("starting") and name != "ActiveProject":
                    busy_once(f"set {name}")
                super().__setattr__(name, value)

            def FileOpenEx(self, path: str, /, *args: object) -> bool:
                busy_once("open")
                return super().FileOpenEx(path, *args)

            def FileClose(self, Save: int = 2, /) -> None:
                busy_once("close")
                super().FileClose(Save)

            def Quit(self, SaveChanges: int = 2, /) -> None:
                busy_once("quit")
                super().Quit(SaveChanges)

        project = FakeProject()
        project.Tasks = Rows()
        app = Busy(project)
        app.starting = True
        with _parser_with(app) as parser:
            assert [task.unique_id for task in parser.parse("x.mpp").tasks] == [1, 2]
        assert {"open", "close", "quit", "row 1", "row 2"} <= refused
        assert {"set Visible", "set DisplayAlerts", "set AutomationSecurity"} <= refused
        assert app.closed and app.quit_called

    @pytest.mark.parametrize("what", ["set", "open", "count", "row", "Finish", "resource"])
    def test_a_project_that_stays_busy_gives_no_schedule(self, monkeypatch, what: str) -> None:
        """It recovers before the last question, so only the wait itself can tell."""
        monkeypatch.setattr(_com_helpers, "BUSY_SECONDS", 0.0)

        refused: list[str] = []

        def busy(when: str) -> None:
            if when == what and not refused:
                refused.append(when)
                raise FakeComError(-2147418111, "busy")

        class Row(FakeTask):
            def __getattribute__(self, name: str) -> Any:
                busy(name)
                return super().__getattribute__(name)

        class Items:
            def __init__(self, name: str, item: object) -> None:
                self.name, self.item = name, item

            @property
            def Count(self) -> int:
                busy("count")
                return 1

            def Item(self, _i: int) -> object:
                busy(self.name)
                return self.item

        class Busy(FakeMSProjectApp):
            def __setattr__(self, name: str, value: object) -> None:
                if vars(self).get("starting") and name == "Visible":
                    busy("set")
                super().__setattr__(name, value)

            def FileOpenEx(self, path: str, /, *args: object) -> bool:
                busy("open")
                return super().FileOpenEx(path, *args)

        project = FakeProject()
        project.Tasks = Items("row", Row(unique_id=1, task_id=1, name="T"))
        project.Resources = Items("resource", FakeResource(unique_id=1, resource_id=1))
        app = Busy(project)
        app.starting = True
        with _parser_with(app) as parser, pytest.raises(ProjectBusyError, match="stayed busy"):
            parser.parse("x.mpp")

    @pytest.mark.parametrize("strict", [True, False])
    @pytest.mark.parametrize("rows_given", [0, 40, 100])
    def test_a_project_that_dies_part_way_gives_no_schedule(
        self, strict: bool, rows_given: int
    ) -> None:
        """40 of 100 tasks were returned as the file, and the dashboard scored them."""

        class Mortal(FakeMSProjectApp):
            dead = False

            def __getattribute__(self, name: str) -> Any:
                if not name.startswith("_") and name not in ("dead", "quit_called", "call_log"):
                    if object.__getattribute__(self, "dead"):
                        raise FakeComError(-2147023174, "The RPC server is unavailable.")
                return super().__getattribute__(name)

        app = Mortal()

        class Rows:
            Count = 100

            def Item(self, i: int) -> FakeTask:
                app.dead = app.dead or i > rows_given
                if app.dead:
                    raise FakeComError(-2147023174, "The RPC server is unavailable.")
                return FakeTask(unique_id=i, task_id=i, name=f"T{i}")

        app._project.Tasks = Rows()
        parser = _parser_with(app)
        parser._strict_links = strict
        if rows_given == 100:
            # Dies after the last task, before the dates and the resources.
            real = parser._extract_resources

            def dies(project: Any) -> Any:
                app.dead = True
                return real(project)

            parser._extract_resources = dies  # type: ignore[method-assign]
        with parser, pytest.raises(CorruptScheduleError) as exc:
            parser.parse("x.mpp")
        assert exc.value.reason == "Project stopped answering part way through the read"

    def test_an_object_wrapped_too_early_is_wrapped_again(self, monkeypatch) -> None:
        """With type information a refusal has a number, and can be waited out."""
        monkeypatch.setattr(com_parser.time, "sleep", lambda _seconds: None)
        monkeypatch.setitem(sys.modules, "win32com", MagicMock())
        client = MagicMock()
        monkeypatch.setitem(sys.modules, "win32com.client", client)
        sys.modules["win32com"].client = client

        class Raw:
            asked = 0

            def GetTypeInfo(self) -> None:
                self.asked += 1
                if self.asked < 4:
                    raise FakeComError(-2147352567, "not a number that means busy")

        early = FakeMSProjectApp(make_minimal_project())
        early._oleobj_ = Raw()
        again = FakeMSProjectApp(make_minimal_project())
        client.Dispatch.return_value = again
        with _parser_with(early) as parser:
            parser.parse("x.mpp")
        client.Dispatch.assert_called_once_with(early._oleobj_)
        assert (len(early.opened), len(again.opened)) == (0, 1)

        monkeypatch.setattr(com_parser, "_TYPE_INFORMATION_SECONDS", 0.0)
        client.Dispatch.side_effect = OSError("no")
        with _parser_with(early) as parser:
            parser.parse("x.mpp")
        assert len(early.opened) == 1, "it works without, so it goes on without"

    @pytest.mark.parametrize("then", ["is refused", "is read", "is read while theirs is edited"])
    def test_a_file_somebody_opened_before_ours_is_left_alone(self, then: str) -> None:
        """It was taken for Project's own empty project, and quit over unsaved.

        They opened it in this instance while it was starting.
        """
        theirs = make_minimal_project()
        theirs.FullName = r"C:\Work\Budget.mpp"

        class Both(FakeMSProjectApp):
            def FileOpenEx(self, path: str, /, *args: object) -> bool:
                if then == "is refused":
                    raise FakeComError(-2147352567, "no")
                self._project.FullName = path
                return super().FileOpenEx(path, *args)

            def FileClose(self, Save: int = 2, /) -> None:
                closed.append(self.ActiveProject.FullName)
                self.ActiveProject = theirs

        closed: list[str] = []
        app = Both(make_minimal_project())
        app.ActiveProject = theirs
        if then == "is read while theirs is edited":
            real = app._project.Tasks

            class Rows:
                @property
                def Count(self) -> int:
                    app.ActiveProject = theirs
                    return real.Count

                def Item(self, i: int) -> FakeTask:
                    return real.Item(i)

            app._project.Tasks = Rows()
        with _parser_with(app) as parser:
            if then == "is refused":
                with pytest.raises(MPOpenError):
                    parser.parse("ours.mpp")
            else:
                assert len(parser.parse("ours.mpp").tasks) == 2
        assert app.quit_called is False
        assert [name for name in closed if "Budget" in name] == []
        assert len(closed) == (1 if then == "is read" else 0)

    @pytest.mark.parametrize("answer", ["raises", "false"])
    def test_a_refused_open_does_not_quit_over_somebody_elses_file(self, answer: str) -> None:
        """They opened it in this instance while ours was being refused."""
        theirs = make_minimal_project()
        theirs.FullName = r"C:\Work\Theirs.mpp"

        class Interrupted(FakeMSProjectApp):
            def FileOpenEx(self, path: str, /, *args: object) -> bool:
                self.ActiveProject = theirs
                if answer == "raises":
                    raise FakeComError(-2147352567, "no")
                return False

        app = Interrupted()
        with _parser_with(app) as parser, pytest.raises(MPOpenError):
            parser.parse("x.mpp")
        assert app.quit_called is False
        assert app.closed is False

    def test_a_refused_open_does_quit_over_projects_own_empty_project(self) -> None:
        """Left running, it would have every later read refused."""
        blank = make_minimal_project()
        blank.FullName = "Project1"
        app = FakeMSProjectApp(file_open_should_raise=FakeComError(-2147352567, "no"))
        app.ActiveProject = blank
        with _parser_with(app) as parser, pytest.raises(MPOpenError):
            parser.parse("x.mpp")
        assert app.quit_called is True

    @pytest.mark.parametrize("how", ["raises", "ignores"])
    def test_nothing_is_opened_unless_macros_are_off(self, how: str) -> None:
        """Project then falls back to the Trust Center, which may allow all.

        A ``Project_Open`` handler runs on open, so "read it anyway" is
        running code from whoever sent the file.
        """

        class Refuses(FakeMSProjectApp):
            def __setattr__(self, name: str, value: object) -> None:
                if name == "AutomationSecurity" and value == 3:
                    if how == "raises":
                        raise OSError("denied")
                    return
                super().__setattr__(name, value)

        app = Refuses(make_minimal_project())
        with _parser_with(app) as parser, pytest.raises(
            MacroSecurityError, match="could not turn macros off"
        ):
            parser.parse("x.mpp")
        assert not [entry for entry in app.call_log if entry.startswith("FileOpen")]
        assert app.quit_called is True

    def test_a_project_that_keeps_its_window_is_not_blamed_on_the_file(self) -> None:
        """It was "opened, but its contents could not be read". It had not."""

        class ShowsItself(FakeMSProjectApp):
            def __setattr__(self, name: str, value: object) -> None:
                if name == "Visible" and value is False:
                    raise FakeComError(-2147467259, "Unspecified error")
                super().__setattr__(name, value)

        app = ShowsItself(make_minimal_project())
        with _parser_with(app) as parser, pytest.raises(COMUnavailableError) as exc:
            parser.parse("x.mpp")
        assert "this tool's settings (FakeComError 0x80004005)" in exc.value.reason
        assert not [entry for entry in app.call_log if entry.startswith("FileOpen")]

    def test_nothing_is_closed_when_nothing_opened(self) -> None:
        """``FileClose`` would then close whatever else is active."""
        app = FakeMSProjectApp(file_open_should_raise=OSError("locked"))
        with _parser_with(app) as parser, pytest.raises(MPOpenError):
            parser.parse("x.mpp")
        assert app.closed is False

    def test_an_open_that_reports_false_is_not_read_past(self, tmp_path) -> None:
        """The active project would then be some other schedule."""
        mpp = tmp_path / "x.mpp"
        mpp.write_bytes(b"")
        app = FakeMSProjectApp()
        app.ActiveProject = make_minimal_project()
        app.FileOpenEx = lambda path, *_: False  # type: ignore[method-assign]
        with _parser_with(app) as parser, pytest.raises(MPOpenError):
            parser.parse(mpp)

    def test_an_instance_the_analyst_took_over_is_not_quit(self) -> None:
        app = FakeMSProjectApp(make_minimal_project(), user_control=True)
        with _parser_with(app) as parser:
            _parse_with(parser, app._project)
        assert app.quit_called is False

    def test_an_owner_that_cannot_be_read_is_not_quit_either(self) -> None:
        app = FakeMSProjectApp(make_minimal_project())
        del app.UserControl
        with _parser_with(app) as parser:
            _parse_with(parser, app._project)
        assert app.quit_called is False
        assert app.closed is False

    def test_an_owner_that_is_slow_to_answer_is_asked_again(self, monkeypatch) -> None:
        monkeypatch.setattr(com_parser, "_OWNER_SECONDS", 5.0)
        monkeypatch.setattr(com_parser.time, "sleep", lambda _seconds: None)

        class Slow(FakeMSProjectApp):
            asked = 0

            def __getattribute__(self, name: str) -> Any:
                if name == "UserControl":
                    Slow.asked += 1
                    if Slow.asked % 3:
                        raise AttributeError("without type information, a refusal has no number")
                return super().__getattribute__(name)

        app = Slow(make_minimal_project())
        with _parser_with(app) as parser:
            _parse_with(parser, app._project)
        assert app.closed and app.quit_called

    def test_a_file_the_analyst_opens_during_the_read_is_not_closed(self, tmp_path) -> None:
        """``FileClose`` closes the *active* project and discards changes."""
        mpp = tmp_path / "ours.mpp"
        mpp.write_bytes(b"")
        theirs = make_minimal_project()
        theirs.FullName = r"C:\Work\Theirs.mpp"
        ours = make_minimal_project()
        ours.FullName = str(mpp)
        app = FakeMSProjectApp(ours)

        class Interrupted:
            Count = 1

            def Item(self, _i: int) -> FakeTask:
                app.ActiveProject = theirs
                return FakeTask(unique_id=1, task_id=1)

        ours.Tasks = Interrupted()
        with _parser_with(app) as parser:
            parser.parse(mpp)
        assert app.closed is False
        assert app.quit_called is False

    def test_another_file_being_active_is_not_read_as_this_one(self, tmp_path) -> None:
        mpp = tmp_path / "ours.mpp"
        mpp.write_bytes(b"")
        theirs = make_minimal_project()
        theirs.FullName = r"C:\Work\Theirs.mpp"
        with _parser_with(FakeMSProjectApp(theirs)) as parser, pytest.raises(MPOpenError):
            parser.parse(mpp)

    @pytest.mark.parametrize("full_name", ["{dir}/ours.mpp", "ours", r"C:\SHORT~1\OURS.MPP"])
    def test_the_same_file_under_another_spelling_is_ours(self, tmp_path, full_name) -> None:
        mpp = tmp_path / "ours.mpp"
        mpp.write_bytes(b"")
        project = make_minimal_project()
        project.FullName = full_name.format(dir=tmp_path)
        app = FakeMSProjectApp(project)
        with _parser_with(app) as parser:
            parser.parse(mpp)
        assert app.closed is True
        assert app.quit_called is True
