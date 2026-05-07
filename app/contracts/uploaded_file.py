"""Frozen Pydantic contract for an uploaded schedule file.

Authority: BUILD-PLAN §5 Milestone 13 (Flask UI). The
:class:`UploadedFile` contract is the public surface between the M13
upload-session backend (storage / route layers) and downstream
consumers (the M13 UI in subsequent blocks; M3 parser invocation
once a user selects a file for analysis).

Phase 1 convention — types only. Helpers, builders, and storage
mechanics live in ``app/storage/`` and ``app/sessions/``; this
module carries the immutable shape only.

CUI posture: per ``cui-compliance-constraints §2a`` every uploaded
schedule file is treated as CUI by default. The contract carries no
schedule content — only the bytes' SHA-256 digest, the byte count,
the upload timestamp, and the on-disk filename — so this contract
itself is non-CUI. The bytes themselves never appear here.
"""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_STORED_FILENAME_RE = re.compile(r"^[0-9a-f]{32}\.mpp$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PATH_SEPARATORS: tuple[str, ...] = ("/", "\\", "..")

# Module-level fallback used when validating ``size_bytes`` in isolation
# from Flask app config. The route layer enforces the live, possibly
# environment-overridden ``Config.MAX_UPLOAD_BYTES`` before construction;
# this constant exists so the contract stays importable without any
# Flask / app.config cycle. 100 MB matches Config's default.
_DEFAULT_MAX_UPLOAD_BYTES: int = 100 * 1024 * 1024


class UploadedFile(BaseModel):
    """Immutable record describing one uploaded ``.mpp`` file.

    Persisted to disk via :class:`app.storage.file_store.FileStore` as
    a sidecar JSON document next to the raw bytes. Every field is
    server-controlled except ``original_filename`` (display only —
    never used to compose a disk path).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    file_id: str
    """UUID4 hex (32 lowercase hex chars). Generated server-side. The
    on-disk filename is derived from this — never from the user-
    supplied original_filename."""

    original_filename: str
    """Filename as supplied by the upload client. For display only.
    Path separators are rejected at construction time."""

    stored_filename: str
    """Sanitised on-disk filename of the form ``<file_id>.mpp``.
    Server-controlled."""

    size_bytes: int = Field(gt=0, le=_DEFAULT_MAX_UPLOAD_BYTES)
    """Byte length of the uploaded file. The contract enforces an
    upper bound at the module-level fallback (100 MB); the route
    layer enforces the live ``Config.MAX_UPLOAD_BYTES`` value (which
    may differ via env override) before construction."""

    upload_timestamp: datetime
    """Timezone-aware UTC datetime. tzinfo MUST NOT be None."""

    content_sha256: str
    """64-char lowercase hex SHA-256 of the file bytes."""

    session_id: str
    """Owning Flask session id. Hex-only at construction time —
    enforced by the storage layer, which generates these via
    ``uuid4().hex``."""

    @field_validator("file_id")
    @classmethod
    def _validate_file_id(cls, value: str) -> str:
        if not _FILE_ID_RE.match(value):
            raise ValueError(
                "file_id must be a 32-character lowercase hex string "
                "(uuid4().hex)."
            )
        return value

    @field_validator("original_filename")
    @classmethod
    def _validate_original_filename(cls, value: str) -> str:
        if not value:
            raise ValueError("original_filename must be non-empty.")
        for sep in _PATH_SEPARATORS:
            if sep in value:
                raise ValueError(
                    "original_filename must not contain path separators "
                    "('/', '\\\\', '..')."
                )
        return value

    @field_validator("stored_filename")
    @classmethod
    def _validate_stored_filename(cls, value: str) -> str:
        if not _STORED_FILENAME_RE.match(value):
            raise ValueError(
                "stored_filename must match '<file_id>.mpp' where "
                "file_id is a 32-character lowercase hex string."
            )
        return value

    @field_validator("upload_timestamp")
    @classmethod
    def _validate_upload_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("upload_timestamp must be timezone-aware.")
        return value

    @field_validator("content_sha256")
    @classmethod
    def _validate_content_sha256(cls, value: str) -> str:
        if not _SHA256_RE.match(value):
            raise ValueError(
                "content_sha256 must be a 64-character lowercase hex "
                "string."
            )
        return value

    @field_validator("session_id")
    @classmethod
    def _validate_session_id(cls, value: str) -> str:
        if not value:
            raise ValueError("session_id must be non-empty.")
        return value


__all__ = ["UploadedFile"]
