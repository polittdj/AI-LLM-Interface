"""Disk-storage tests for :class:`app.storage.file_store.FileStore`.

Real disk via ``tmp_path`` per spec — nothing here is mocked. The
store has no Flask coupling, so this module imports it in isolation.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import time

import pytest

from app.contracts.uploaded_file import UploadedFile
from app.storage.file_store import FileStore

_SESSION_ID = "11111111111111111111111111111111"
_SESSION_ID_2 = "22222222222222222222222222222222"


def _store(tmp_path: pathlib.Path) -> FileStore:
    return FileStore(upload_root=tmp_path / "uploads")


def test_save_creates_file_and_sidecar(tmp_path: pathlib.Path) -> None:
    store = _store(tmp_path)
    record = store.save(
        session_id=_SESSION_ID,
        original_filename="schedule.mpp",
        file_bytes=b"hello",
    )
    session_dir = store.upload_root / _SESSION_ID
    assert (session_dir / record.stored_filename).is_file()
    assert (session_dir / f"{record.stored_filename}.meta.json").is_file()


def test_save_returns_populated_contract(tmp_path: pathlib.Path) -> None:
    store = _store(tmp_path)
    record = store.save(
        session_id=_SESSION_ID,
        original_filename="schedule.mpp",
        file_bytes=b"hello world",
    )
    assert record.session_id == _SESSION_ID
    assert record.original_filename == "schedule.mpp"
    assert record.stored_filename.endswith(".mpp")
    assert record.size_bytes == len(b"hello world")
    assert record.upload_timestamp.tzinfo is not None
    assert len(record.content_sha256) == 64
    assert record.file_id == record.stored_filename[: -len(".mpp")]


@pytest.mark.parametrize("bad_name", ["a/b.mpp", "a\\b.mpp", "../etc.mpp"])
def test_save_rejects_path_separators_in_filename(
    tmp_path: pathlib.Path, bad_name: str
) -> None:
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.save(
            session_id=_SESSION_ID,
            original_filename=bad_name,
            file_bytes=b"x",
        )


def test_save_rejects_empty_filename(tmp_path: pathlib.Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.save(
            session_id=_SESSION_ID,
            original_filename="",
            file_bytes=b"x",
        )


def test_save_computes_correct_sha256(tmp_path: pathlib.Path) -> None:
    store = _store(tmp_path)
    payload = b"the quick brown fox jumps over the lazy dog"
    expected = hashlib.sha256(payload).hexdigest()
    record = store.save(
        session_id=_SESSION_ID,
        original_filename="fox.mpp",
        file_bytes=payload,
    )
    assert record.content_sha256 == expected


def test_list_for_session_empty_when_no_dir(tmp_path: pathlib.Path) -> None:
    store = _store(tmp_path)
    assert store.list_for_session(_SESSION_ID) == []


def test_list_for_session_returns_all_files_sorted_by_timestamp(
    tmp_path: pathlib.Path,
) -> None:
    store = _store(tmp_path)
    first = store.save(
        session_id=_SESSION_ID,
        original_filename="a.mpp",
        file_bytes=b"a",
    )
    time.sleep(0.01)
    second = store.save(
        session_id=_SESSION_ID,
        original_filename="b.mpp",
        file_bytes=b"b",
    )
    listing = store.list_for_session(_SESSION_ID)
    assert [r.file_id for r in listing] == [first.file_id, second.file_id]
    assert listing[0].upload_timestamp <= listing[1].upload_timestamp


def test_delete_one_returns_true_on_success_false_on_missing(
    tmp_path: pathlib.Path,
) -> None:
    store = _store(tmp_path)
    record = store.save(
        session_id=_SESSION_ID,
        original_filename="a.mpp",
        file_bytes=b"a",
    )
    assert store.delete_one(session_id=_SESSION_ID, file_id=record.file_id) is True
    assert (
        store.delete_one(session_id=_SESSION_ID, file_id=record.file_id) is False
    )


def test_delete_one_removes_both_file_and_sidecar(
    tmp_path: pathlib.Path,
) -> None:
    store = _store(tmp_path)
    record = store.save(
        session_id=_SESSION_ID,
        original_filename="a.mpp",
        file_bytes=b"a",
    )
    session_dir = store.upload_root / _SESSION_ID
    final_path = session_dir / record.stored_filename
    sidecar = session_dir / f"{record.stored_filename}.meta.json"
    assert final_path.exists() and sidecar.exists()
    store.delete_one(session_id=_SESSION_ID, file_id=record.file_id)
    assert not final_path.exists()
    assert not sidecar.exists()


def test_delete_session_returns_count_and_removes_directory(
    tmp_path: pathlib.Path,
) -> None:
    store = _store(tmp_path)
    store.save(
        session_id=_SESSION_ID,
        original_filename="a.mpp",
        file_bytes=b"a",
    )
    store.save(
        session_id=_SESSION_ID,
        original_filename="b.mpp",
        file_bytes=b"b",
    )
    count = store.delete_session(_SESSION_ID)
    assert count == 2
    assert not (store.upload_root / _SESSION_ID).exists()


def test_delete_session_no_raise_on_missing_directory(
    tmp_path: pathlib.Path,
) -> None:
    store = _store(tmp_path)
    assert store.delete_session(_SESSION_ID) == 0


def test_save_atomicity_no_partial_file_on_failure(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Inject a failure in os.replace so the final-path target never exists.

    The atomic-write helper writes to a tempfile first, then renames into
    place. If the rename fails, no half-written file should remain at
    the final path.
    """
    store = _store(tmp_path)
    session_dir = store.upload_root / _SESSION_ID
    session_dir.mkdir(parents=True, exist_ok=True)

    real_replace = __import__("os").replace
    call_counter = {"count": 0}

    def boom(src: str, dst: str) -> None:
        call_counter["count"] += 1
        if call_counter["count"] == 1:
            raise OSError("injected rename failure")
        real_replace(src, dst)

    monkeypatch.setattr("app.storage.file_store.os.replace", boom)

    with pytest.raises(OSError, match="injected rename failure"):
        store.save(
            session_id=_SESSION_ID,
            original_filename="a.mpp",
            file_bytes=b"some bytes",
        )

    final_paths = [p for p in session_dir.iterdir() if p.suffix == ".mpp"]
    assert final_paths == [], f"no .mpp files should be at final paths, got {final_paths!r}"
    tmp_paths = [p for p in session_dir.iterdir() if p.name.startswith(".tmp-")]
    assert tmp_paths == [], f"no temp files should remain, got {tmp_paths!r}"


@pytest.mark.parametrize(
    "bad_session", ["../etc", "abc", "/etc", "ABC0123456789ABCDEF0123456789ABCD"]
)
def test_path_traversal_rejected_in_session_id(
    tmp_path: pathlib.Path, bad_session: str
) -> None:
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.save(
            session_id=bad_session,
            original_filename="a.mpp",
            file_bytes=b"a",
        )
    with pytest.raises(ValueError):
        store.list_for_session(bad_session)
    with pytest.raises(ValueError):
        store.delete_session(bad_session)


@pytest.mark.parametrize(
    "bad_file", ["../etc", "abc", "/etc", "0123456789abcdef0123456789abcde"]
)
def test_path_traversal_rejected_in_file_id(
    tmp_path: pathlib.Path, bad_file: str
) -> None:
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.delete_one(session_id=_SESSION_ID, file_id=bad_file)


def test_sidecar_json_is_valid_uploaded_file_contract(
    tmp_path: pathlib.Path,
) -> None:
    """list_for_session reconstructs UploadedFile via model_validate_json."""
    store = _store(tmp_path)
    record = store.save(
        session_id=_SESSION_ID,
        original_filename="x.mpp",
        file_bytes=b"x",
    )
    listing = store.list_for_session(_SESSION_ID)
    assert listing == [record]


def test_two_session_dirs_are_isolated(tmp_path: pathlib.Path) -> None:
    store = _store(tmp_path)
    a = store.save(
        session_id=_SESSION_ID,
        original_filename="a.mpp",
        file_bytes=b"a",
    )
    store.save(
        session_id=_SESSION_ID_2,
        original_filename="b.mpp",
        file_bytes=b"b",
    )
    listing_a = store.list_for_session(_SESSION_ID)
    listing_b = store.list_for_session(_SESSION_ID_2)
    assert {r.file_id for r in listing_a} == {a.file_id}
    assert {r.file_id for r in listing_b} != {a.file_id}


def test_sidecar_json_is_human_readable_contract(tmp_path: pathlib.Path) -> None:
    store = _store(tmp_path)
    record = store.save(
        session_id=_SESSION_ID,
        original_filename="x.mpp",
        file_bytes=b"x",
    )
    sidecar = (
        store.upload_root
        / _SESSION_ID
        / f"{record.stored_filename}.meta.json"
    )
    raw = sidecar.read_text(encoding="utf-8")
    payload = json.loads(raw)
    assert payload["file_id"] == record.file_id
    assert payload["original_filename"] == "x.mpp"
    assert payload["session_id"] == _SESSION_ID
    assert UploadedFile.model_validate_json(raw) == record
