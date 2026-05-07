"""Frozen-contract tests for :class:`app.contracts.uploaded_file.UploadedFile`.

Authority: BUILD-PLAN §5 Milestone 13 (Block 1). The contract is the
public surface between the storage layer and the route layer; every
field is server-controlled except ``original_filename`` which is
sanitised on construction.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.contracts.uploaded_file import UploadedFile

_VALID_FILE_ID = "0123456789abcdef0123456789abcdef"
_VALID_STORED = f"{_VALID_FILE_ID}.mpp"
_VALID_SHA = "a" * 64
_VALID_TS = datetime(2026, 5, 7, 12, 0, tzinfo=UTC)


def _make(**overrides: object) -> UploadedFile:
    payload: dict[str, object] = {
        "file_id": _VALID_FILE_ID,
        "original_filename": "Schedule v3.mpp",
        "stored_filename": _VALID_STORED,
        "size_bytes": 1024,
        "upload_timestamp": _VALID_TS,
        "content_sha256": _VALID_SHA,
        "session_id": "deadbeefdeadbeefdeadbeefdeadbeef",
    }
    payload.update(overrides)
    return UploadedFile(**payload)  # type: ignore[arg-type]


def test_valid_minimal_construction() -> None:
    record = _make()
    assert record.file_id == _VALID_FILE_ID
    assert record.original_filename == "Schedule v3.mpp"
    assert record.stored_filename == _VALID_STORED
    assert record.size_bytes == 1024
    assert record.upload_timestamp == _VALID_TS
    assert record.content_sha256 == _VALID_SHA
    assert record.session_id == "deadbeefdeadbeefdeadbeefdeadbeef"


def test_frozen_cannot_mutate() -> None:
    record = _make()
    with pytest.raises(ValidationError):
        record.size_bytes = 2048  # type: ignore[misc]


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        _make(unexpected="field")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad_file_id",
    [
        "",
        "not-hex-not-hex-not-hex-not-hex-",
        "ABC0123456789ABCDEF0123456789ABCD",
        "0123456789abcdef0123456789abcde",
        "0123456789abcdef0123456789abcdef0",
    ],
)
def test_file_id_must_be_uuid_hex(bad_file_id: str) -> None:
    with pytest.raises(ValidationError):
        _make(file_id=bad_file_id)


@pytest.mark.parametrize("bad_filename", ["a/b.mpp", "a\\b.mpp", "../etc.mpp"])
def test_original_filename_rejects_path_separators(bad_filename: str) -> None:
    with pytest.raises(ValidationError):
        _make(original_filename=bad_filename)


@pytest.mark.parametrize(
    "bad_stored",
    [
        "",
        "schedule.mpp",
        f"{_VALID_FILE_ID}.MPP",
        f"{_VALID_FILE_ID}.xer",
        f"{_VALID_FILE_ID[:-1]}.mpp",
    ],
)
def test_stored_filename_must_match_uuid_mpp_pattern(bad_stored: str) -> None:
    with pytest.raises(ValidationError):
        _make(stored_filename=bad_stored)


@pytest.mark.parametrize("bad_size", [0, -1, -1024])
def test_size_bytes_must_be_positive(bad_size: int) -> None:
    with pytest.raises(ValidationError):
        _make(size_bytes=bad_size)


def test_upload_timestamp_must_be_tz_aware() -> None:
    with pytest.raises(ValidationError):
        _make(upload_timestamp=datetime(2026, 5, 7, 12, 0))


@pytest.mark.parametrize(
    "bad_sha",
    [
        "",
        "x" * 64,
        "A" * 64,
        "a" * 63,
        "a" * 65,
    ],
)
def test_content_sha256_must_be_64_hex_lowercase(bad_sha: str) -> None:
    with pytest.raises(ValidationError):
        _make(content_sha256=bad_sha)


def test_session_id_non_empty() -> None:
    with pytest.raises(ValidationError):
        _make(session_id="")


def test_model_dump_json_round_trips_via_model_validate_json() -> None:
    original = _make()
    payload = original.model_dump_json()
    restored = UploadedFile.model_validate_json(payload)
    assert restored == original
