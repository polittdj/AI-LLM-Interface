"""A copy made for reading does not outlive the read, however that ends.

Stopping the tool while a file was being read left the copy of that schedule on
disk, and nothing cleared it at the next start (``docs/STATE/designs/
SILENCE-LIMIT.md`` section 10). The uploads folder also holds what the legacy
dashboard stored, which is the analyst's and is not to be touched.

Processes are real here: a lock that is let go of when a process is killed can
only be shown by killing one.
"""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

from app import create_app, main
from app.config import Config
from app.documents import leftovers, scratch
from app.documents.scratch import BEING_READ, Cleared, clear_abandoned, new_copy
from app.projects.store import ProjectStore
from app.storage.file_store import FileStore

XER = "%T\tTASK\n%F\ttask_code\ttask_name\n%R\tA1000\tExcavate\n%E"


@pytest.fixture()
def uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "uploads"
    root.mkdir()
    monkeypatch.setattr(Config, "UPLOAD_ROOT", root)
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "projects"))
    temporary = tmp_path / "temp"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    return root


_READS = """
import sys, time
from pathlib import Path
from app.documents.scratch import new_copy
copy = new_copy(".mpp", Path(sys.argv[1]))
copy.write_bytes(b"a schedule")
print(copy, flush=True)
time.sleep(60)
"""


@pytest.fixture()
def reader(uploads: Path):
    """Another process in the middle of a read."""
    process = subprocess.Popen(
        [sys.executable, "-c", _READS, str(uploads)], stdout=subprocess.PIPE, text=True
    )
    copy = Path(process.stdout.readline().strip())
    assert copy.read_bytes() == b"a schedule"
    yield process, copy
    process.kill()
    process.wait()
    process.stdout.close()


def _everything_in(folder: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_the_copy_of_a_read_that_was_killed_goes_at_the_next_start(uploads, reader):
    process, copy = reader
    process.kill()
    process.wait()
    assert copy.exists()
    assert clear_abandoned() == Cleared(copies=1, size=10)
    assert list((uploads / BEING_READ).iterdir()) == []
    assert clear_abandoned() == Cleared()


def test_the_copy_of_a_read_that_is_going_on_stays(uploads, reader):
    """Two of the tool can run, on two ports."""
    _, copy = reader
    own = new_copy(".mpp")
    own.write_bytes(b"mine")
    assert clear_abandoned() == Cleared()
    assert copy.read_bytes() == b"a schedule"
    assert own.read_bytes() == b"mine"


def test_nothing_the_legacy_dashboard_stored_is_deleted(uploads, reader):
    process, _ = reader
    stored = FileStore(uploads)
    for session in ("a" * 32, "b" * 32):
        stored.save(session_id=session, original_filename="Rev.mpp", file_bytes=b"kept")
    (uploads / "a file of somebody's.txt").write_text("kept")
    before = _everything_in(uploads)
    process.kill()
    process.wait()
    assert clear_abandoned().copies == 1
    after = _everything_in(uploads)
    assert {k: v for k, v in before.items() if BEING_READ not in k} == after


def test_a_copy_that_is_still_held_is_counted_and_tried_again(uploads, reader, monkeypatch):
    process, copy = reader
    process.kill()
    process.wait()
    unlink = Path.unlink

    def held(path: Path, missing_ok: bool = False) -> None:
        if path == copy:
            raise PermissionError
        unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as while_held:
        while_held.setattr(Path, "unlink", held)
        assert clear_abandoned() == Cleared(kept=1)
    assert clear_abandoned() == Cleared(copies=1, size=10)


def test_a_disk_that_refuses_every_lock_stops_neither_a_read_nor_the_tool(
    uploads, monkeypatch
):
    """It made one directory after another, for ever, and held every read up."""
    monkeypatch.setattr(scratch, "_locked", lambda handle: False)
    copy = new_copy(".mpp")
    copy.write_bytes(b"mine")
    assert new_copy(".mpp").parent == copy.parent
    assert clear_abandoned() == Cleared()
    assert copy.exists()
    assert len(list((uploads / BEING_READ).iterdir())) == 5


def test_a_directory_taken_for_abandoned_while_it_is_made_is_not_used(uploads, monkeypatch):
    answers = iter([False, True])
    locked = scratch._locked
    monkeypatch.setattr(scratch, "_locked", lambda handle: next(answers) and locked(handle))
    assert new_copy(".MPP").suffix == ".mpp"
    assert len(list((uploads / BEING_READ).iterdir())) == 2


def test_an_error_while_clearing_does_not_keep_the_tool_from_starting(
    uploads, reader, monkeypatch, capsys
):
    process, copy = reader
    process.kill()
    process.wait()
    iterdir = Path.iterdir

    def refused(path: Path):
        if path == copy.parent:
            raise PermissionError(str(path))
        return iterdir(path)

    started: list[bool] = []
    monkeypatch.setattr("flask.Flask.run", lambda self, **how: started.append(True))
    monkeypatch.setattr(Path, "iterdir", refused)
    main.main()
    assert started == [True]
    assert str(uploads) not in capsys.readouterr().out


def test_only_what_the_tool_can_have_made_is_deleted(uploads, reader, tmp_path):
    process, copy = reader
    (copy.parent / "Contract.docx").write_text("kept")
    outside = tmp_path / "elsewhere"
    named = uploads / BEING_READ / "My notes"
    for folder in (outside, named):
        folder.mkdir()
        (folder / "owner.lock").touch()
        (folder / f"{'5' * 32}.mpp").write_text("kept")
    (uploads / BEING_READ / ("f" * 32)).symlink_to(outside)
    process.kill()
    process.wait()
    assert clear_abandoned() == Cleared(copies=1, size=10)
    assert (copy.parent / "Contract.docx").exists()
    assert (outside / f"{'5' * 32}.mpp").exists()
    assert (named / f"{'5' * 32}.mpp").exists()


@pytest.fixture()
def sessions(uploads: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The user's ``Temp``, in remote desktop session 3."""
    shared = tmp_path / "Temp"
    for folder in (shared / "3", shared / "1", shared / "notes"):
        folder.mkdir(parents=True)
    monkeypatch.setattr(tempfile, "tempdir", str(shared / "3"))
    monkeypatch.setattr(Config, "UPLOAD_ROOT", shared / "3" / "asas_uploads")
    return shared


@pytest.mark.parametrize("where", ["1", "3", "."])
def test_a_copy_left_in_another_windows_session_goes_too(sessions, where):
    """The folder has the number of the session, and the next one has another."""
    uploads = sessions / where / "asas_uploads"
    process = subprocess.Popen(
        [sys.executable, "-c", _READS, str(uploads)], stdout=subprocess.PIPE, text=True
    )
    with process:
        copy = Path(process.stdout.readline().strip())
        assert clear_abandoned() == Cleared()
        assert copy.exists()
        process.kill()
    assert clear_abandoned() == Cleared(copies=1, size=10)
    assert not copy.exists()


def test_the_list_covers_the_other_sessions_and_no_other_folder(sessions, monkeypatch, capsys):
    names = ("1", ".", "notes")
    for name in names:
        folder = sessions / name / "asas_uploads" / ("a" * 32)
        folder.mkdir(parents=True)
        (folder / f"{'1' * 32}.mpp").touch()
        (sessions / name / "tmpab12_xyz.xer").touch()
    _answers(monkeypatch, "DELETE ALL", "DELETE ALL")
    leftovers.main()
    assert "notes" not in capsys.readouterr().out
    assert [(sessions / name / "tmpab12_xyz.xer").exists() for name in names] == [
        False,
        False,
        True,
    ]
    assert len(list(sessions.rglob("*.mpp"))) == 1


@pytest.mark.parametrize("chosen", [True, False])
def test_a_chosen_uploads_folder_is_the_only_one(sessions, tmp_path, monkeypatch, chosen):
    if chosen:
        monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "chosen")
        assert scratch.uploads_folders() == [tmp_path / "chosen"]
    else:
        assert scratch.uploads_folders() == [
            sessions / "3" / "asas_uploads",
            sessions / "asas_uploads",
            sessions / "1" / "asas_uploads",
        ]


def test_a_temporary_folder_of_another_name_stands_alone(tmp_path, monkeypatch):
    for own in (tmp_path / "work" / "7", tmp_path / "work"):
        own.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(tempfile, "tempdir", str(own))
        assert scratch.temporary_folders() == [own]


def test_a_folder_that_is_being_made_is_left_alone(uploads):
    made = uploads / BEING_READ / ("c" * 32)
    made.mkdir(parents=True)
    assert clear_abandoned() == Cleared()
    assert made.is_dir()


def test_a_process_that_ends_by_itself_leaves_nothing(uploads):
    script = _READS.replace("time.sleep(60)", "copy.unlink()")
    subprocess.run([sys.executable, "-c", script, str(uploads)], check=True, capture_output=True)
    assert list((uploads / BEING_READ).iterdir()) == []


@pytest.mark.parametrize("way", ["chat", "project", "zip"])
def test_every_way_in_makes_its_copy_there_and_deletes_it(uploads, monkeypatch, way):
    seen: list[Path] = []
    write = Path.write_bytes

    def note(path: Path, data: bytes) -> int:
        seen.append(path)
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", note)
    name, payload = "Rev B.xer", XER.encode()
    if way == "zip":
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(name, payload)
        name, payload = "two.zip", buffer.getvalue()
    if way == "project":
        store = ProjectStore()
        store.add_document(store.create("Claim").project_id, name, payload)
    else:
        client = create_app().test_client()
        cid = client.post("/chat/conversations").get_json()["conversation_id"]
        sent = client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(payload), name)},
        )
        assert sent.status_code == 201
    copies = [path for path in seen if path.suffix in (".xer", ".zip")]
    assert len(copies) == (2 if way == "zip" else 1)
    for path in copies:
        assert path.parent.parent == uploads / BEING_READ
        assert not path.exists()
    assert list(Path(tempfile.gettempdir()).iterdir()) == []


def test_the_start_of_the_tool_clears_and_says_so(uploads, reader, monkeypatch, capsys):
    process, _ = reader
    monkeypatch.setattr("flask.Flask.run", lambda self, **how: None)
    main.main()
    assert "Deleted" not in capsys.readouterr().out
    process.kill()
    process.wait()
    main.main()
    assert "Deleted 1 temporary copies (10 bytes)" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# what earlier versions left: shown first
# ---------------------------------------------------------------------------


@pytest.fixture()
def left(uploads: Path, tmp_path: Path) -> dict[str, Path]:
    temporary = Path(tempfile.gettempdir())
    paths = {
        "chat": uploads / ("a" * 32) / f"{'0' * 32}.xer",
        "schedule": uploads / ("c" * 32) / f"{'1' * 32}.mpp",
        "zip": temporary / "asas_zip_k3j4" / f"{'2' * 32}.xer",
        "project": temporary / "tmpab12_xyz.MPP",
        "of another program": temporary / "tmpzz123456.xlsx",
    }
    kept = {
        "half written": uploads / ("e" * 32) / f"{'3' * 32}.mpp",
        "its other half": uploads / ("e" * 32) / ".tmp-x1.mpp",
        "of a program": temporary / "tmpab12_xyz.log",
        "of a person": temporary / "tmp notes.xlsx",
        "in no folder": uploads / f"{'4' * 32}.mpp",
        "elsewhere": tmp_path / "elsewhere" / f"{'6' * 32}.mpp",
    }
    for path in (paths | kept).values():
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"left")
    (uploads / ("b" * 32)).symlink_to(tmp_path / "elsewhere")
    FileStore(uploads).save(
        session_id="d" * 32, original_filename="Rev.mpp", file_bytes=b"stored"
    )
    return paths


def _answers(monkeypatch: pytest.MonkeyPatch, *answers: str) -> None:
    given = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt: next(given))


def _left(left: dict[str, Path]) -> list[str]:
    return [name for name, path in left.items() if path.exists()]


@pytest.mark.parametrize(
    "said", ["", "y", "delete all", "DELETE", "DELETE 0", "DELETE 9", "DELETE 1 x", "DELETE 2-1"]
)
def test_nothing_goes_before_it_has_been_shown_and_chosen(
    uploads, left, monkeypatch, capsys, tmp_path, said
):
    before = _everything_in(tmp_path)
    _answers(monkeypatch, said, said, said)
    assert leftovers.main() == 0
    assert _everything_in(tmp_path) == before
    shown = capsys.readouterr().out
    for path in left.values():
        assert str(path) in shown
    assert "3 folder(s) hold something" in shown
    for folder in "bde":
        assert folder * 32 not in shown


def test_what_is_chosen_goes_and_nothing_else(uploads, left, monkeypatch, tmp_path):
    before = _everything_in(tmp_path)
    _answers(monkeypatch, "DELETE ALL", "DELETE ALL", "DELETE ALL")
    leftovers.main()
    gone = {str(path.relative_to(tmp_path)) for path in left.values()}
    assert set(before) - set(_everything_in(tmp_path)) == gone
    assert not left["chat"].parent.exists()


def test_files_are_chosen_one_by_one(uploads, left, monkeypatch):
    _answers(monkeypatch, "DELETE 1", "", "DELETE 1, 3")
    leftovers.main()
    assert _left(left) == ["schedule", "project"]


def test_the_numbers():
    assert leftovers.chosen("DELETE 1 3 5-7", 9) == [1, 3, 5, 6, 7]
    assert leftovers.chosen("DELETE ALL", 2) == [1, 2]


def test_a_file_that_has_changed_since_it_was_listed_stays(uploads, left, monkeypatch, capsys):
    def answer(prompt: str) -> str:
        left["schedule"].write_bytes(b"something new")
        return "DELETE ALL"

    monkeypatch.setattr("builtins.input", answer)
    leftovers.main()
    assert _left(left) == ["schedule"]
    assert "it has changed since it was listed" in capsys.readouterr().out


def test_without_leftovers_nothing_is_asked(uploads, monkeypatch):
    _answers(monkeypatch)
    assert leftovers.main() == 0
