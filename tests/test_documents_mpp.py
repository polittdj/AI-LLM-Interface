"""Microsoft Project files as documents: rendering, reading, refusing.

No ``.mpp`` is in this repository and none may be
(``cui-compliance-constraints §2e``), so nothing here shows that a real
file reads correctly. What is under test is everything around the
reader: what a schedule becomes as text, and what happens when no reader
is available, when one fails, and when Microsoft Project is already open.
"""

from __future__ import annotations

import io
import pathlib
import subprocess
import sys
import types
import zipfile
from datetime import UTC, datetime

import pytest

from app.documents import mpp as mpp_module
from app.documents.base import ExtractorUnavailableError, MalformedDocumentError
from app.documents.mpp import OLE_SIGNATURE, MicrosoftProjectReader, MppExtractor
from app.documents.registry import DocumentRegistry
from app.documents.schedule_text import render_schedule
from app.knowledge.corpus import chunk_plain_text
from app.models import (
    ConstraintType,
    Relation,
    RelationType,
    Resource,
    ResourceAssignment,
    ResourceType,
    Schedule,
    Task,
)
from app.parsers import zombie_cleanup
from app.parsers.exceptions import (
    COMUnavailableError,
    CorruptScheduleError,
    ProjectInUseError,
)
from app.projects.store import ProjectStore

MPP_BYTES = OLE_SIGNATURE + b"synthetic, not a real schedule"


def _at(day: int, hour: int = 8, month: int = 3) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


def _schedule(**overrides) -> Schedule:
    """Six invented tasks that between them hit every check."""
    fields = dict(
        # Microsoft Project names a project after the file it opened,
        # which here is always a scratch copy.
        name="8588d2bc2c274094b2ae9db3a1362308.mpp",
        project_calendar_hours_per_day=8.0,
        status_date=_at(10, 17),
        project_start=_at(2),
        project_finish=_at(30, 17),
        tasks=[
            Task(unique_id=11, task_id=1, name="Tank farm", is_summary=True,
                 outline_level=1),
            Task(unique_id=12, task_id=2, name="Pour slab", wbs="1.1",
                 outline_level=2, duration_minutes=2400, percent_complete=100,
                 start=_at(2), finish=_at(6, 17), actual_start=_at(2),
                 actual_finish=_at(6, 17), baseline_start=_at(2),
                 baseline_finish=_at(5, 17), baseline_duration_minutes=1920),
            Task(unique_id=13, task_id=3, name="Set tank", outline_level=2,
                 duration_minutes=960, remaining_duration_minutes=480,
                 percent_complete=50, start=_at(9), finish=_at(10, 17),
                 actual_start=_at(9), baseline_start=_at(9),
                 baseline_finish=_at(10, 17), baseline_duration_minutes=960,
                 total_slack_minutes=-960, is_critical_from_msp=True),
            Task(unique_id=14, task_id=4, name="Hydrotest", outline_level=2,
                 duration_minutes=600, calendar_hours_per_day=10.0,
                 start=_at(11), finish=_at(11, 18),
                 constraint_type=ConstraintType.MUST_FINISH_ON,
                 constraint_date=_at(11, 18), deadline=_at(10, 17),
                 is_critical_from_msp=True),
            Task(unique_id=15, task_id=5, name="Paint", outline_level=2,
                 duration_minutes=480, start=_at(12), finish=_at(12, 17),
                 total_slack_minutes=4800, free_slack_minutes=480),
            Task(unique_id=16, task_id=6, name="Handover", outline_level=2,
                 is_milestone=True, start=_at(30, 17), finish=_at(30, 17)),
        ],
        relations=[
            Relation(predecessor_unique_id=12, successor_unique_id=13,
                     relation_type=RelationType.FS, lag_minutes=960),
            Relation(predecessor_unique_id=13, successor_unique_id=14,
                     relation_type=RelationType.SS),
            Relation(predecessor_unique_id=14, successor_unique_id=16,
                     relation_type=RelationType.FF, lag_minutes=-480),
            Relation(predecessor_unique_id=16, successor_unique_id=15,
                     relation_type=RelationType.SF),
        ],
        resources=[
            Resource(unique_id=1, resource_id=1, name="Crane crew", group="Rigging"),
            Resource(unique_id=2, resource_id=2, name="Epoxy",
                     resource_type=ResourceType.MATERIAL),
        ],
        assignments=[
            ResourceAssignment(resource_unique_id=1, task_unique_id=13, units=0.5),
            ResourceAssignment(resource_unique_id=2, task_unique_id=15, units=40),
        ],
    )
    fields.update(overrides)
    return Schedule(**fields)


class FakeReader:
    name = "a test reader"
    caveats = ("Inactive tasks are not marked.",)

    def __init__(self, result: Schedule | Exception | None = None) -> None:
        self.result = result if result is not None else _schedule()
        self.paths: list[pathlib.Path] = []

    def read(self, path: pathlib.Path) -> Schedule:
        self.paths.append(path)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _sections(schedule: Schedule) -> dict[str, str]:
    return {s.label: s.text for s in render_schedule(schedule, reader="r")}


def _mpp(tmp_path: pathlib.Path, payload: bytes = MPP_BYTES) -> pathlib.Path:
    path = tmp_path / "plan.mpp"
    path.write_bytes(payload)
    return path


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def test_the_summary_comes_first_and_the_tasks_after_the_checks():
    labels = list(_sections(_schedule()))
    assert labels[0] == "Schedule summary"
    assert labels[-2:] == ["Schedule tasks", "Schedule resources"]
    assert all(label.startswith("Schedule check: ") for label in labels[1:-2])


def test_the_summary_counts_what_the_file_holds():
    text = _sections(_schedule())["Schedule summary"]
    assert "Status date: 2026-03-10 17:00" in text
    assert "Tasks: 6 in total, of which 1 summary and 5 detail (1 of" in text
    assert "1 complete, 1 in progress, 3 not started" in text
    assert "Microsoft Project marks critical: 2" in text
    assert "Detail tasks with a baseline finish: 2 of 5" in text
    assert "Logic links: 4" in text


def test_a_task_line_names_every_field_it_carries():
    text = _sections(_schedule())["Schedule tasks"]
    line = next(p for p in text.split("\n\n") if p.startswith("Task UID 13 "))
    assert line == (
        'Task UID 13 (row 3) "Set tank" | outline level 2 | critical | '
        "50% complete | duration 2 days | remaining duration 1 day | "
        "start 2026-03-09 08:00 | finish 2026-03-10 17:00 | "
        "actual start 2026-03-09 08:00 | baseline start 2026-03-09 08:00 | "
        "baseline finish 2026-03-10 17:00 | baseline duration 2 days | "
        "total slack -2 days | free slack 0 days | "
        "predecessors: UID 12 FS lag 2 days | successors: UID 14 SS | "
        "resources: Crane crew 50%"
    )


def test_all_four_link_types_and_a_lead_are_written_both_ways():
    text = _sections(_schedule())["Schedule tasks"]
    for expected in (
        "successors: UID 13 FS lag 2 days",
        "predecessors: UID 13 SS",
        "successors: UID 16 FF lead 1 day",
        "predecessors: UID 14 FF lead 1 day",
        "predecessors: UID 16 SF",
    ):
        assert expected in text


def test_a_task_on_its_own_calendar_says_which_day_length_it_uses():
    """600 minutes is one 10-hour day, not 1.25 of the project's 8-hour days."""
    text = _sections(_schedule())["Schedule tasks"]
    line = next(p for p in text.split("\n\n") if p.startswith("Task UID 14 "))
    assert "duration 1 day of 10-hour days" in line


@pytest.mark.parametrize(
    ("label", "uids"),
    [
        ("negative total slack", [13]),
        ("constraints", [14]),
        ("no predecessor", []),
        ("no successor", [15]),
        ("unfinished before the status date", [13]),
        ("finish later than baseline", [12]),
        ("finish after the deadline", [14]),
    ],
)
def test_each_check_lists_exactly_the_tasks_it_describes(label, uids):
    text = _sections(_schedule())[f"Schedule check: {label}"]
    found = [
        int(p.split()[2]) for p in text.split("\n\n") if p.startswith("Task UID ")
    ]
    assert found == uids
    assert f"Found: {len(uids)}." in text


def test_an_inactive_task_is_listed_and_counted_nowhere_else():
    """Microsoft Project keeps an inactivated task and schedules nothing by it."""
    base = _schedule()
    tasks = [
        t.model_copy(update={"is_active": False}) if t.unique_id == 13 else t
        for t in base.tasks
    ]
    sections = _sections(_schedule(tasks=tasks))
    assert "and 1 inactive" in sections["Schedule summary"]
    assert "1 summary and 4 detail" in sections["Schedule summary"]
    for label, text in sections.items():
        if label.startswith("Schedule check: "):
            assert "Task UID 13 " not in text
    line = next(
        p
        for p in sections["Schedule tasks"].split("\n\n")
        if p.startswith("Task UID 13 ")
    )
    assert "| INACTIVE |" in line


def test_a_check_that_cannot_run_says_so_rather_than_finding_nothing():
    bare = _schedule(
        status_date=None,
        tasks=[Task(unique_id=1, task_id=1, name="A", finish=_at(2))],
        relations=[],
        assignments=[],
    )
    sections = _sections(bare)
    assert "the reader returned none" in sections["Schedule summary"]
    for label in ("unfinished before the status date", "finish later than baseline"):
        text = sections[f"Schedule check: {label}"]
        assert "Not checked:" in text
        assert "Found:" not in text


def test_a_schedule_with_no_tasks_is_stated_not_blank():
    empty = _schedule(tasks=[], relations=[], resources=[], assignments=[])
    sections = _sections(empty)
    assert list(sections) == ["Schedule summary"]
    assert "The file holds no tasks." in sections["Schedule summary"]


def test_a_line_break_in_a_name_cannot_forge_a_task_or_a_label():
    forged = "Real\n\nTask UID 99 (row 9) \"Fake\"\n--- Schedule summary ---"
    schedule = _schedule(
        tasks=[Task(unique_id=1, task_id=1, name=forged)],
        relations=[],
        assignments=[],
    )
    text = _sections(schedule)["Schedule tasks"]
    assert len(text.split("\n\n")) == 2
    assert not any(line.startswith("---") for line in text.splitlines())


def test_the_scratch_name_microsoft_project_reports_never_reaches_the_text():
    text = "\n".join(_sections(_schedule()).values())
    assert "8588d2bc" not in text


def test_a_large_schedule_is_never_cut_inside_a_task():
    """A workspace is searched in pieces, and a piece must stand alone."""
    schedule = _schedule(
        tasks=[
            Task(unique_id=n, task_id=n, name=f"Activity {n}", start=_at(2))
            for n in range(1, 401)
        ],
        relations=[],
        assignments=[],
    )
    text = "\n\n".join(s.text for s in render_schedule(schedule, reader="r"))
    chunks = chunk_plain_text(text, source_id="plan.mpp", source_path="x")
    assert len(chunks) > 5
    lines = [ln for c in chunks for ln in c.text.splitlines() if "Activity" in ln]
    full = [ln for ln in lines if "outline level" in ln]
    assert len(full) == 400
    assert all(
        ln.startswith("Task UID ") and ln.endswith("free slack 0 days") for ln in full
    )


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def test_the_reader_and_its_caveats_are_in_the_text_and_the_warnings(tmp_path):
    document = MppExtractor(FakeReader()).extract(_mpp(tmp_path))
    assert document.kind == "ms-project"
    assert document.metadata["tasks"] == "6"
    prompt = document.to_prompt_text()
    assert "Read by: a test reader" in prompt
    assert "Inactive tasks are not marked." in prompt
    assert "Inactive tasks are not marked." in document.warnings


def test_a_missing_status_date_warns_the_analyst(tmp_path):
    reader = FakeReader(_schedule(status_date=None))
    document = MppExtractor(reader).extract(_mpp(tmp_path))
    assert any("no status date was read" in w for w in document.warnings)


@pytest.mark.parametrize("payload", [b"", b"PK\x03\x04", b"<?xml version='1.0'?>"])
def test_a_file_that_is_not_project_never_reaches_the_reader(tmp_path, payload):
    reader = FakeReader()
    with pytest.raises(MalformedDocumentError, match="not a Microsoft Project file"):
        MppExtractor(reader).extract(_mpp(tmp_path, payload))
    assert reader.paths == []


@pytest.mark.parametrize(
    ("failure", "expected", "says"),
    [
        (ProjectInUseError("Close Project."), ExtractorUnavailableError, "Close Project."),
        (COMUnavailableError("x"), ExtractorUnavailableError, "could not be started"),
        (CorruptScheduleError("Task UniqueID=7 bad\n input_value='SECRET'"),
         MalformedDocumentError, "Task UniqueID=7 bad"),
        (RuntimeError(), MalformedDocumentError, "RuntimeError"),
    ],
)
def test_each_way_a_read_fails_is_told_apart(tmp_path, failure, expected, says):
    with pytest.raises(expected) as excinfo:
        MppExtractor(FakeReader(failure)).extract(_mpp(tmp_path))
    message = str(excinfo.value)
    assert says in message
    assert "SECRET" not in message
    assert excinfo.value.__cause__ is failure


def test_a_failure_names_the_real_file_and_no_scratch_folder(tmp_path):
    path = _mpp(tmp_path)
    reader = FakeReader(CorruptScheduleError(f"MS Project refused to open {path}: no"))
    registry = DocumentRegistry([MppExtractor(reader)])
    with pytest.raises(MalformedDocumentError) as excinfo:
        registry.extract(path, display_name="Tank farm.mpp")
    assert "Tank farm.mpp" in str(excinfo.value)
    assert str(tmp_path) not in str(excinfo.value)
    assert "plan.mpp" not in str(excinfo.value)


# ---------------------------------------------------------------------------
# With no reader, and through every upload path
# ---------------------------------------------------------------------------


def test_a_stock_install_refuses_with_something_to_do(tmp_path, monkeypatch):
    monkeypatch.delenv("SCHEDULE_PARSER_ENABLED", raising=False)
    with pytest.raises(ExtractorUnavailableError) as excinfo:
        DocumentRegistry().extract(_mpp(tmp_path), display_name="Tank farm.mpp")
    message = str(excinfo.value)
    assert message.startswith("Tank farm.mpp is a Microsoft Project file")
    assert "XML Format" in message
    assert "app.parsers" not in message


def _use(monkeypatch, reader) -> None:
    monkeypatch.setattr(mpp_module, "default_reader", lambda: reader)


def test_a_workspace_stores_the_schedule_text(tmp_path, monkeypatch):
    _use(monkeypatch, FakeReader())
    store = ProjectStore(tmp_path / "projects")
    project = store.create("Tank farm")
    document = store.add_document(project.project_id, "Tank farm.mpp", MPP_BYTES)
    assert document.kind == "ms-project"
    assert '"Set tank"' in document.text
    assert "tmp" not in document.text


def _zip(tmp_path: pathlib.Path) -> pathlib.Path:
    path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("schedules/Tank farm.mpp", MPP_BYTES)
    return path


def test_an_mpp_inside_a_zip_is_read(tmp_path, monkeypatch):
    _use(monkeypatch, FakeReader())
    document = DocumentRegistry().extract(_zip(tmp_path))
    assert document.metadata["extracted"] == "1"
    assert document.sections[0].label == "schedules/Tank farm.mpp › Schedule summary"


def test_an_unread_mpp_inside_a_zip_is_named_with_the_remedy(tmp_path, monkeypatch):
    monkeypatch.delenv("SCHEDULE_PARSER_ENABLED", raising=False)
    document = DocumentRegistry().extract(_zip(tmp_path))
    assert document.is_empty
    (warning,) = document.warnings
    assert warning.startswith("schedules/Tank farm.mpp: Tank farm.mpp is a")
    assert "XML Format" in warning


# ---------------------------------------------------------------------------
# The Microsoft Project reader, without Microsoft Project
# ---------------------------------------------------------------------------


@pytest.fixture
def windows(monkeypatch):
    """Look like Windows with ``pywin32`` to the availability check."""
    package = types.ModuleType("win32com")
    client = types.ModuleType("win32com.client")
    package.client = client  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "win32com", package)
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setattr(sys, "platform", "win32")


def test_the_reader_is_off_until_switched_on(windows, monkeypatch):
    monkeypatch.delenv("SCHEDULE_PARSER_ENABLED", raising=False)
    assert mpp_module.default_reader() is None
    monkeypatch.setenv("SCHEDULE_PARSER_ENABLED", "1")
    assert isinstance(mpp_module.default_reader(), MicrosoftProjectReader)


def test_switched_on_without_windows_is_still_unavailable(monkeypatch):
    monkeypatch.setenv("SCHEDULE_PARSER_ENABLED", "1")
    monkeypatch.setattr(sys, "platform", "linux")
    assert mpp_module.default_reader() is None


def _tasklist(monkeypatch, outcome) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        if isinstance(outcome, Exception):
            raise outcome
        return subprocess.CompletedProcess(command, 0, stdout=outcome, stderr=b"")

    monkeypatch.setattr(zombie_cleanup.subprocess, "run", run)
    monkeypatch.setattr(zombie_cleanup, "EXIT_GRACE_SECONDS", 0.0)
    return calls


def test_an_open_project_session_is_refused_and_never_killed(windows, monkeypatch, tmp_path):
    calls = _tasklist(monkeypatch, b'"WINPROJ.EXE","4711","Console","1","90,000 K"\r\n')
    with pytest.raises(ProjectInUseError, match="Save your work"):
        MicrosoftProjectReader().read(_mpp(tmp_path))
    assert {c[0] for c in calls} == {"tasklist"}


def test_a_check_that_fails_counts_as_open(windows, monkeypatch, tmp_path):
    _tasklist(monkeypatch, OSError("blocked"))
    with pytest.raises(ProjectInUseError, match="Could not check"):
        MicrosoftProjectReader().read(_mpp(tmp_path))


def test_with_project_closed_the_read_goes_ahead(windows, monkeypatch, tmp_path):
    calls = _tasklist(monkeypatch, b"INFO: No tasks are running which match.\r\n")
    dispatched: list[str] = []

    def dispatch(prog_id):
        dispatched.append(prog_id)
        raise OSError("no Project here")

    sys.modules["win32com.client"].Dispatch = dispatch  # type: ignore[attr-defined]
    with pytest.raises(COMUnavailableError):
        MicrosoftProjectReader().read(_mpp(tmp_path))
    assert dispatched == ["MSProject.Application"]
    assert [c[0] for c in calls] == ["tasklist"]


def test_a_second_read_waits_its_turn_and_then_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(mpp_module, "READ_WAIT_SECONDS", 0.01)
    with MicrosoftProjectReader._lock, pytest.raises(ProjectInUseError, match="still being"):
        MicrosoftProjectReader().read(_mpp(tmp_path))


def test_chat_attaches_a_schedule_and_refuses_one_it_cannot_read(monkeypatch, tmp_path):
    from app import create_app
    from app.config import Config

    class _Config(Config):
        TESTING = True
        UPLOAD_ROOT = tmp_path / "uploads"

    client = create_app(_Config).test_client()
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]

    def post():
        return client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(MPP_BYTES), "Tank farm.mpp")},
            content_type="multipart/form-data",
        )

    _use(monkeypatch, None)
    refused = post()
    assert refused.status_code == 422
    assert "XML Format" in refused.get_json()["message"]

    _use(monkeypatch, FakeReader())
    accepted = post()
    assert accepted.status_code == 201
    assert accepted.get_json()["kind"] == "ms-project"
    assert list((tmp_path / "uploads").rglob("*.mpp")) == []
