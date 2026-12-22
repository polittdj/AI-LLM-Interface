"""On-disk storage for uploaded ``.mpp`` schedule files.

Pure-Python — no Flask imports — so the store is testable in
isolation against ``tmp_path``. The Flask session layer
(``app.sessions.upload_session``) and the route layer
(``app.web.upload_routes``) are the only callers in production code.

Disk layout::

    <upload_root>/
        <session_id>/
            <file_id>.mpp                 # raw bytes
            <file_id>.mpp.meta.json       # UploadedFile sidecar JSON

State lives entirely on disk: instantiating a new :class:`FileStore`
against the same ``upload_root`` yields the same observable contents.

CUI posture: per ``cui-compliance-constraints §2a`` every file
written here is treated as CUI by default. The store does not log
file content. Callers MUST invoke :meth:`FileStore.delete_session`
on session end to satisfy the "zero persistence beyond active
session" rule (`cui-compliance-constraints §2c`).
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import re
import tempfile
import uuid
from datetime import UTC, datetime

from app.contracts.uploaded_file import UploadedFile

_HEX_32_RE = re.compile(r"^[0-9a-f]{32}$")
_SIDECAR_SUFFIX = ".meta.json"
_FORBIDDEN_PATH_TOKENS: tuple[str, ...] = ("/", "\\", "..")


def _validate_hex_id(value: str, *, label: str) -> None:
    """Refuse anything that isn't a 32-char lowercase hex string.

    Defensive: callers (Flask session, FileStore.save itself) already
    generate UUID4 hex, but we re-validate so an attacker-controlled
    input can never traverse the disk hierarchy.
    """
    if not isinstance(value, str) or not _HEX_32_RE.match(value):
        raise ValueError(
            f"{label} must be a 32-character lowercase hex string; "
            f"got {value!r}."
        )
    for token in _FORBIDDEN_PATH_TOKENS:
        if token in value:
            raise ValueError(
                f"{label} must not contain path separators or '..'."
            )


def _validate_original_filename(value: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError("original_filename must be a non-empty string.")
    for token in _FORBIDDEN_PATH_TOKENS:
        if token in value:
            raise ValueError(
                "original_filename must not contain path separators "
                "('/', '\\\\', '..')."
            )


class FileStore:
    """Disk-backed storage for uploaded files.

    A single instance owns one ``upload_root`` directory; multiple
    instances against the same root share state because state lives
    on disk, not in-memory.
    """

    def __init__(self, upload_root: pathlib.Path) -> None:
        self._upload_root = pathlib.Path(upload_root)

    @property
    def upload_root(self) -> pathlib.Path:
        return self._upload_root

    def save(
        self,
        *,
        session_id: str,
        original_filename: str,
        file_bytes: bytes,
    ) -> UploadedFile:
        """Persist ``file_bytes`` to disk and return the contract record.

        Atomicity: file and sidecar are each written to a temp file in
        the session directory, then ``os.replace``-d into final
        position. A mid-write crash leaves no half-written file at the
        final path.
        """
        _validate_hex_id(session_id, label="session_id")
        _validate_original_filename(original_filename)
        if not isinstance(file_bytes, (bytes, bytearray)):
            raise ValueError("file_bytes must be a bytes-like object.")

        session_dir = self._session_dir(session_id)
        session_dir.mkdir(parents=True, exist_ok=True)

        file_id = uuid.uuid4().hex
        stored_filename = f"{file_id}.mpp"
        final_path = session_dir / stored_filename
        if final_path.exists():
            raise FileExistsError(
                f"UUID4 collision while persisting upload: {final_path}"
            )

        digest = hashlib.sha256(file_bytes).hexdigest()
        upload_timestamp = datetime.now(tz=UTC)
        size_bytes = len(file_bytes)

        record = UploadedFile(
            file_id=file_id,
            original_filename=original_filename,
            stored_filename=stored_filename,
            size_bytes=size_bytes,
            upload_timestamp=upload_timestamp,
            content_sha256=digest,
            session_id=session_id,
        )

        self._atomic_write_bytes(final_path, bytes(file_bytes))
        sidecar_path = self._sidecar_path(final_path)
        self._atomic_write_text(sidecar_path, record.model_dump_json())
        return record

    def list_for_session(self, session_id: str) -> list[UploadedFile]:
        """Reconstruct ``UploadedFile`` records from sidecar JSON.

        Empty list when the session directory does not exist. Sorted
        by ``upload_timestamp`` ascending — deterministic output for
        the route layer's ``GET /session/files``.
        """
        _validate_hex_id(session_id, label="session_id")
        session_dir = self._session_dir(session_id)
        if not session_dir.is_dir():
            return []

        records: list[UploadedFile] = []
        for sidecar in session_dir.iterdir():
            if not sidecar.is_file() or not sidecar.name.endswith(_SIDECAR_SUFFIX):
                continue
            with sidecar.open("r", encoding="utf-8") as fh:
                records.append(UploadedFile.model_validate_json(fh.read()))
        records.sort(key=lambda r: r.upload_timestamp)
        return records

    def stored_file_ids(self, session_id: str) -> list[str]:
        """The ids of the stored files, from their names alone.

        For the wipe paths. :meth:`list_for_session` reads every sidecar and
        raises on a damaged one, and a damaged record must not be what keeps
        a CUI file on disk.
        """
        _validate_hex_id(session_id, label="session_id")
        return sorted(p.stem for p in self._session_dir(session_id).glob("*.mpp"))

    def delete_one(self, *, session_id: str, file_id: str) -> bool:
        """Delete one file + its sidecar. Return True on success."""
        _validate_hex_id(session_id, label="session_id")
        _validate_hex_id(file_id, label="file_id")
        session_dir = self._session_dir(session_id)
        final_path = session_dir / f"{file_id}.mpp"
        sidecar_path = self._sidecar_path(final_path)
        if not final_path.exists() and not sidecar_path.exists():
            return False
        deleted = False
        if final_path.exists():
            final_path.unlink()
            deleted = True
        if sidecar_path.exists():
            sidecar_path.unlink()
            deleted = True
        return deleted

    def delete_session(self, session_id: str) -> int:
        """Delete every file in ``session_id``'s dir, then the dir itself.

        Returns the count of ``.mpp`` files removed (sidecars and the
        directory itself are not counted). No-op + returns 0 when the
        directory is absent.
        """
        _validate_hex_id(session_id, label="session_id")
        session_dir = self._session_dir(session_id)
        if not session_dir.is_dir():
            return 0
        deleted_count = 0
        for entry in session_dir.iterdir():
            if entry.is_file():
                if entry.suffix == ".mpp":
                    deleted_count += 1
                entry.unlink()
        session_dir.rmdir()
        return deleted_count

    # ----- internals ------------------------------------------------

    def _session_dir(self, session_id: str) -> pathlib.Path:
        return self._upload_root / session_id

    @staticmethod
    def _sidecar_path(final_path: pathlib.Path) -> pathlib.Path:
        return final_path.with_name(final_path.name + _SIDECAR_SUFFIX)

    @staticmethod
    def _atomic_write_bytes(final_path: pathlib.Path, data: bytes) -> None:
        directory = final_path.parent
        fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp-", suffix=final_path.suffix, dir=directory
        )
        tmp_path = pathlib.Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, final_path)
        except BaseException:
            if tmp_path.exists():
                tmp_path.unlink()
            raise

    @staticmethod
    def _atomic_write_text(final_path: pathlib.Path, data: str) -> None:
        directory = final_path.parent
        fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp-", suffix=final_path.suffix, dir=directory
        )
        tmp_path = pathlib.Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, final_path)
        except BaseException:
            if tmp_path.exists():
                tmp_path.unlink()
            raise


__all__ = ["FileStore"]
