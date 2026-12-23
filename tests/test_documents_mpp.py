"""``.mpp`` through the three upload paths, with the reader substituted.

What is replaced is the *transport*, Microsoft Project, and not the
component under test: :class:`FakeMSProjectApp` sits behind the real
parser, the real session rules, the real extractor and the real routes
(``HANDOFF.md §6.6``). No test here has opened an ``.mpp``.
"""

from __future__ import annotations

import io
import pathlib
import re
import zipfile
from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient

from app import create_app
from app.chat.conversation import ConversationStore
from app.documents import (
    ExtractorUnavailableError,
    MalformedDocumentError,
    MppExtractor,
    ScheduleReader,
    scratch,
)
from app.documents.registry import DocumentRegistry
from app.knowledge.corpus import chunk_plain_text
from app.parsers import com_parser, msproject_session
from app.parsers.exceptions import (
    COMUnavailableError,
    CorruptScheduleError,
    LevelingError,
    MacroSecurityError,
    MPOpenError,
    ProjectBusyError,
    ProjectTimeoutError,
)
from app.parsers.msproject_session import run_exclusively
from app.projects.store import ProjectStore
from app.routes import chat as chat_routes
from tests.fixtures import FakeComError, FakeMSProjectApp, FakeProject, FakeTask
from tests.fixtures.schedules import small_fs_chain

OLE = bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 64
_SCRATCH = re.compile(r"[0-9a-f]{32}|\btmp[a-z0-9_]{6,}")


class _NamesTheFileItOpened(FakeMSProjectApp):
    """``Project.Name`` is the name of the file on disk, as in Project."""

    def FileOpenEx(self, path: str, /, *args: object) -> bool:
        self._project.Name = pathlib.Path(path).name
        return super().FileOpenEx(path, *args)


@pytest.fixture()
def project_app(monkeypatch: pytest.MonkeyPatch) -> _NamesTheFileItOpened:
    app = _NamesTheFileItOpened(
        FakeProject(
            tasks=[
                FakeTask(unique_id=101, task_id=1, name="Mobilise", duration=480),
                FakeTask(
                    unique_id=205,
                    task_id=2,
                    name="Excavate north trench",
                    duration=2400,
                    total_slack=-960,
                    predecessors=r"1FS+1 day,C:\other\master.mpp\12",
                ),
            ]
        )
    )
    monkeypatch.setattr(com_parser, "_default_dispatch", lambda _prog_id: app)
    # On a workstation with Microsoft Project open the real check would,
    # rightly, refuse every one of these.
    monkeypatch.setitem(run_exclusively.__kwdefaults__, "list_pids", frozenset)
    return app


@pytest.fixture()
def client(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FlaskClient]:
    app = create_app()
    app.config["TESTING"] = True
    app.config["UPLOAD_ROOT"] = tmp_path / "uploads"
    store = ConversationStore()
    monkeypatch.setattr(chat_routes, "_store", lambda: store)
    with app.test_client() as test_client:
        test_client.store = store  # type: ignore[attr-defined]
        yield test_client


def _write(tmp_path: pathlib.Path, payload: bytes = OLE) -> pathlib.Path:
    path = tmp_path / "0123456789abcdef0123456789abcdef.mpp"
    path.write_bytes(payload)
    return path


def _failing(error: Exception) -> MppExtractor:
    def read(_path: pathlib.Path):
        raise error

    return MppExtractor(ScheduleReader("failing", read))


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------


def test_a_chat_attachment_reaches_the_prompt(
    client: FlaskClient, project_app: _NamesTheFileItOpened
) -> None:
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(OLE), "Rev B.MPP")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201, response.get_json()
    assert response.get_json()["filename"] == "Rev B.MPP"

    conversation = next(iter(client.store._by_id.values()))  # type: ignore[attr-defined]
    prompt = "\n".join(m["content"] for m in conversation.build_wire_messages())
    assert "Excavate north trench" in prompt
    assert "101FS+1d" in prompt
    assert "Read by: Microsoft Project on this computer" in prompt
    assert "Status date: NOT SET" in prompt
    assert r"master.mpp\12" in prompt, "the link left out is not declared"
    assert not _SCRATCH.search(prompt), "a scratch file name reached the model"
    assert project_app.quit_called
    warnings = " ".join(response.get_json()["warnings"])
    assert "1 predecessor link(s) were not read" in warnings


def test_the_line_under_the_file_says_whether_it_was_read_in_full(
    tmp_path: pathlib.Path, project_app: _NamesTheFileItOpened
) -> None:
    path = _write(tmp_path)

    def under_the_file() -> list[str]:
        warnings = MppExtractor().extract(path).warnings
        return [line for line in warnings if "read in full" in line]

    # The fixture's file has a link to another project's file.
    assert under_the_file() == [
        f"{path.name}: tasks, resources and resource assignments were read in full: 2 "
        f"tasks, 0 resources and 0 resource assignments, held against Microsoft Project's "
        f"own counts. 1 calendar(s) were read, with 0 entries for holidays and other "
        f"exceptions to the usual week. 1 link(s) are written in a form this tool does not "
        f"follow; they are quoted in the text and not followed."
    ]
    project_app._project.Tasks.Item(2).Predecessors = "1"
    assert under_the_file() == [
        f"{path.name}: read in full: 2 tasks, 0 resources and 0 resource assignments, held "
        f"against Microsoft Project's own counts. 1 calendar(s) were read, with 0 entries "
        f"for holidays and other exceptions to the usual week."
    ]


def test_a_reader_with_nothing_to_be_held_to_says_nothing_of_the_kind(
    tmp_path: pathlib.Path,
) -> None:
    schedule = small_fs_chain()
    assert schedule.read_check is None
    document = MppExtractor(ScheduleReader("A Reader", lambda _path: schedule)).extract(
        _write(tmp_path)
    )
    assert "read in full" not in " ".join(document.warnings)


def test_a_file_that_is_not_read_whole_is_refused_with_both_figures(
    client: FlaskClient, project_app: _NamesTheFileItOpened
) -> None:
    project_app._project.Tasks = [None, *(project_app._project.Tasks.Item(i) for i in (1, 2))]
    project_app._project.NumberOfTasks = 3
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(OLE), "Rev B.mpp")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 422
    assert response.get_json()["message"] == (
        "Rev B.mpp was not read. Microsoft Project opened it, but its contents could not be "
        "read completely: Microsoft Project counts 3 tasks and 2 were read; 1 row(s) were "
        "blank and 0 would not answer (IncompleteReadError), so nothing from it is shown."
    )
    conversation = next(iter(client.store._by_id.values()))  # type: ignore[attr-defined]
    assert "Excavate" not in str(conversation.build_wire_messages())


def test_a_workspace_document_is_stored_with_its_units_and_no_scratch_name(
    tmp_path: pathlib.Path, project_app: _NamesTheFileItOpened
) -> None:
    store = ProjectStore(root=tmp_path / "projects")
    project = store.create("Claim")
    document = store.add_document(project.project_id, "Rev B.mpp", OLE)
    assert "working days of 8 hours" in document.text
    assert "Excavate north trench" in document.text
    everything = document.text + " ".join(document.warnings) + str(document.metadata)
    assert not _SCRATCH.search(everything)
    assert any("Rev B.mpp has no status date" in w for w in document.warnings)


def test_two_revisions_in_one_archive_stay_apart_in_a_workspace(
    tmp_path: pathlib.Path, project_app: _NamesTheFileItOpened
) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("old/Rev A.mpp", OLE)
        archive.writestr("new/Rev B.mpp", OLE)
    store = ProjectStore(root=tmp_path / "projects")
    project = store.create("Claim")
    document = store.add_document(project.project_id, "submission.zip", buffer.getvalue())
    assert document.metadata["extracted"] == "2"
    assert "[old/Rev A.mpp › Tasks]" in document.text
    assert "[new/Rev B.mpp › Tasks]" in document.text


def test_every_passage_of_an_archived_schedule_names_its_file(
    tmp_path: pathlib.Path, project_app: _NamesTheFileItOpened
) -> None:
    """The label on the joined text proves nothing: retrieval hands out parts."""
    project_app._project.Tasks = [
        FakeTask(
            unique_id=i,
            task_id=i,
            name=f"Install unit number {i} of the row",
            # A long run of short paragraphs, one note per link.
            predecessors=r"C:\other\master.mpp\7" if i < 200 else "",
        )
        for i in range(1, 600)
    ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Rev A.mpp", OLE)
        archive.writestr("Rev B.mpp", OLE)
    store = ProjectStore(root=tmp_path / "projects")
    project = store.create("Claim")
    document = store.add_document(project.project_id, "two.zip", buffer.getvalue())
    chunks = chunk_plain_text(document.text, source_id="two.zip")
    assert len(chunks) > 10
    for chunk in chunks:
        assert re.search(r"\[Rev [AB]\.mpp › ", chunk.text), chunk.text[:200]


@pytest.mark.parametrize("upload", ["chat", "zip", "workspace"])
@pytest.mark.parametrize("readable", [True, False])
def test_a_scratch_copy_that_will_not_delete_changes_no_answer(
    client: FlaskClient,
    tmp_path: pathlib.Path,
    project_app: _NamesTheFileItOpened,
    monkeypatch: pytest.MonkeyPatch,
    upload: str,
    readable: bool,
) -> None:
    """Windows refuses while Project holds the file. Simulated here."""
    real_unlink = pathlib.Path.unlink
    held: list[pathlib.Path] = []

    def unlink(self: pathlib.Path, missing_ok: bool = False) -> None:
        if self.suffix == ".mpp":
            held.append(self)
            raise PermissionError(32, "in use")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(scratch, "_PAUSE_SECONDS", 0)
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)
    if not readable:
        project_app._file_open_should_raise = OSError("no")

    if upload == "workspace":
        store = ProjectStore(root=tmp_path / "projects")
        project = store.create("Claim")
        if readable:
            document = store.add_document(project.project_id, "Rev B.mpp", OLE)
            assert any("could not be deleted" in w for w in document.warnings)
        else:
            with pytest.raises(MalformedDocumentError, match="would not open it") as excinfo:
                store.add_document(project.project_id, "Rev B.mpp", OLE)
            assert "could not be deleted" in str(excinfo.value)
            assert isinstance(excinfo.value.__cause__, MPOpenError)
    else:
        name, payload = "Rev B.mpp", OLE
        if upload == "zip":
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr("Rev B.mpp", OLE)
            name, payload = "two.zip", buffer.getvalue()
        cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]
        response = client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(payload), name)},
            content_type="multipart/form-data",
        )
        body = str(response.get_json())
        assert response.status_code == (201 if readable or upload == "zip" else 422), body
        assert "could not be deleted" in body
        assert readable or "would not open it" in body

    assert held
    monkeypatch.setattr(pathlib.Path, "unlink", real_unlink)
    scratch.retry_left_behind()
    assert not any(path.exists() for path in held)
    assert not scratch._LEFT_BEHIND


@pytest.mark.parametrize("deletable", [True, False])
@pytest.mark.parametrize("error", [RuntimeError("boom"), MalformedDocumentError("bad file")])
def test_a_failed_read_keeps_its_type_and_mentions_only_a_copy_that_remains(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    deletable: bool,
) -> None:
    discarded: list[object] = []

    def discard(path: object) -> bool:
        discarded.append(path)
        return deletable

    monkeypatch.setattr(scratch, "discard", discard)

    def read():
        raise error

    with pytest.raises(type(error)) as excinfo:
        scratch.read_and_discard(tmp_path / "x", "Rev B.mpp", read)
    assert discarded == [tmp_path / "x"], "the copy was not deleted exactly once"
    noted = "could not be deleted" in str(excinfo.value)
    assert noted is (isinstance(error, MalformedDocumentError) and not deletable)


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("payload", [b"", b"D0CF", b"UniqueID,Name\n1,Task", b"<Project/>"])
def test_something_else_named_mpp_never_starts_microsoft_project(
    tmp_path: pathlib.Path, payload: bytes
) -> None:
    calls: list[pathlib.Path] = []
    extractor = MppExtractor(ScheduleReader("r", lambda p: calls.append(p)))  # type: ignore[arg-type, return-value]
    with pytest.raises(MalformedDocumentError, match="not a Microsoft Project file"):
        extractor.extract(_write(tmp_path, payload))
    assert calls == []


SECRET = r"C:\Users\jdoe\AppData\Local\Temp\x.mpp task 'Classified widget' failed"


class _HasAReasonOfItsOwn(Exception):
    """As ``UnicodeError`` and ``URLError`` do. Nothing vouches for it."""

    reason = SECRET


@pytest.mark.parametrize(
    ("error", "expected", "says"),
    [
        (COMUnavailableError(SECRET), ExtractorUnavailableError, "Save As > XML Format"),
        (MPOpenError(SECRET), MalformedDocumentError, "would not open it. If you"),
        (CorruptScheduleError(SECRET), MalformedDocumentError, "(CorruptScheduleError)"),
        (RuntimeError(SECRET), MalformedDocumentError, "(RuntimeError)"),
        (
            COMUnavailableError(SECRET, reason="step 1"),
            ExtractorUnavailableError,
            "could not start it on this computer: step 1.",
        ),
        (MPOpenError(SECRET, reason="step 2"), MalformedDocumentError, "open it: step 2."),
        (
            CorruptScheduleError(SECRET, reason="step 3"),
            MalformedDocumentError,
            "completely: step 3 (CorruptScheduleError)",
        ),
        (_HasAReasonOfItsOwn(SECRET), MalformedDocumentError, "completely (_HasAReason"),
    ],
)
def test_a_failure_is_plain_words_without_the_path_or_the_content(
    tmp_path: pathlib.Path, error: Exception, expected: type[Exception], says: str
) -> None:
    registry = DocumentRegistry([_failing(error)])
    with pytest.raises(expected) as excinfo:
        registry.extract(_write(tmp_path), display_name="Rev B.mpp")
    message = str(excinfo.value)
    assert message.startswith("Rev B.mpp was not read.")
    assert says in message
    assert "jdoe" not in message
    assert "Classified" not in message
    assert "damaged" not in message and "password" not in message, "a cause nobody checked"


@pytest.mark.parametrize(
    "kind", [ProjectBusyError, ProjectTimeoutError, MacroSecurityError, LevelingError]
)
def test_what_the_analyst_must_do_reaches_the_analyst(
    tmp_path: pathlib.Path, kind: type[Exception]
) -> None:
    with pytest.raises(ExtractorUnavailableError, match="Close it first"):
        _failing(kind("Close it first.")).extract(_write(tmp_path))


@pytest.mark.parametrize(
    ("number", "says", "does_not_say"),
    [
        (-2146959355, "Windows could not start Microsoft Project", "is installed"),
        (-2147221005, "where Microsoft Project is installed", "Open Microsoft Project yourself"),
        (-2147221164, "where Microsoft Project is installed", "Open Microsoft Project yourself"),
    ],
    ids=["0x80080005", "0x800401F3", "0x80040154"],
)
def test_would_not_start_and_not_installed_are_told_apart(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    number: int,
    says: str,
    does_not_say: str,
) -> None:
    def fails(_prog_id: str):
        raise FakeComError(number, "text that may name a file")

    monkeypatch.setattr(com_parser, "_default_dispatch", fails)
    monkeypatch.setattr(msproject_session, "_silent_until", 0.0)
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]
    with caplog.at_level("WARNING", logger="app.parsers.com_parser"):
        response = client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(OLE), "Rev B.mpp")},
            content_type="multipart/form-data",
        )
    monkeypatch.setattr(msproject_session, "_silent_until", 0.0)
    message = response.get_json()["message"]
    assert response.status_code == 422
    assert message.startswith("Rev B.mpp was not read.")
    assert says in message and does_not_say not in message
    code = f"0x{number & 0xFFFFFFFF:08X}"
    assert code in message
    assert code in caplog.text, "the launcher's window is where the number is looked for"


def test_a_machine_without_microsoft_project_says_so(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def absent(_prog_id: str):
        raise COMUnavailableError("win32com is not available")

    monkeypatch.setattr(com_parser, "_default_dispatch", absent)
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(OLE), "Rev B.mpp")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 422
    assert "where Microsoft Project is installed" in response.get_json()["message"]


def test_the_reader_named_in_the_text_is_the_reader_used(tmp_path: pathlib.Path) -> None:
    extractor = MppExtractor(ScheduleReader("Some Other Reader", lambda _p: small_fs_chain()))
    document = extractor.extract(_write(tmp_path))
    assert "Read by: Some Other Reader" in document.sections[0].text
    assert document.metadata["reader"] == "Some Other Reader"


def test_a_link_the_dashboard_would_refuse_still_refuses_there(
    tmp_path: pathlib.Path, project_app: _NamesTheFileItOpened
) -> None:
    """Tolerance is for text. A critical path with a link missing is wrong."""
    from app.parsers import parse_mpp

    with pytest.raises(CorruptScheduleError):
        parse_mpp(_write(tmp_path))


@pytest.mark.legacy_dashboard
def test_the_dashboard_tells_the_analyst_to_close_project(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Having Project open is ordinary, and was a bare 500 there."""
    from app.metrics.dashboard import parser_backed_provider as provider
    from app.web import dashboard_view

    def busy(_path: str):
        raise ProjectBusyError("Save your work, close Microsoft Project.")

    assert provider.failure_message(ProjectBusyError("Close it.")) == "Close it."
    assert SECRET not in provider.failure_message(CorruptScheduleError(SECRET))
    monkeypatch.setattr(
        dashboard_view,
        "get_active_provider",
        lambda: provider.ParserBackedMetricsProvider(parse_fn=busy),
    )
    uploaded = client.post(
        "/upload",
        data={"file": (io.BytesIO(OLE), "a.mpp")},
        content_type="multipart/form-data",
    ).get_json()
    response = client.get(f"/dashboard/{uploaded['file_id']}")
    assert response.status_code == 503
    assert "Save your work" in response.get_data(as_text=True)


def test_no_module_needs_a_newer_python_than_the_launcher_accepts() -> None:
    """The launcher starts on 3.11. ``def f[T]()`` is a SyntaxError there."""
    import ast

    root = pathlib.Path(__file__).resolve().parent.parent
    launcher = (root / "scripts" / "Start-AnalystAI.ps1").read_text(encoding="utf-8")
    assert "[int]$Matches[2] -ge 11" in launcher
    for path in sorted((root / "app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            assert not getattr(node, "type_params", None), f"{path}:{node.lineno}"
            assert type(node).__name__ != "TypeAlias", f"{path}:{node.lineno}"
