"""JSON API for the upload-session feature.

Endpoints
---------

* ``POST /upload`` — upload a single ``.mpp`` file. Multipart form
  field name is ``file``. Persists to disk via
  :class:`app.storage.file_store.FileStore`, registers the file_id in
  the Flask session, returns 201 JSON with the contract record.
* ``GET /session/files`` — return every ``UploadedFile`` for the
  current session.
* ``DELETE /session/files/<file_id>`` — remove one file from the
  session.
* ``DELETE /session`` — wipe every file plus the session keys.

The blueprint emits JSON exclusively. No HTML responses. The M13
Block 1 surface is backend-only; templates / JS arrive in Block 2.

CUI posture: per ``cui-compliance-constraints §2c``, every uploaded
file lives only for the active session. ``DELETE /session`` is the
analyst-controlled lifecycle endpoint that satisfies the "zero
persistence beyond active session" rule.
"""

from __future__ import annotations

import re

from flask import Blueprint, current_app, jsonify, request
from flask.wrappers import Response

from app.metrics.dashboard.provider import forget_uploads
from app.sessions.upload_session import (
    add_uploaded_file_id,
    clear_session,
    get_session_id,
    get_uploaded_file_ids,
    remove_uploaded_file_id,
)
from app.storage.file_store import FileStore

upload_bp = Blueprint("upload", __name__)

_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_PATH_SEPARATORS: tuple[str, ...] = ("/", "\\", "..")


def _file_store() -> FileStore:
    return FileStore(current_app.config["UPLOAD_ROOT"])


def _max_upload_bytes() -> int:
    return int(current_app.config["MAX_UPLOAD_BYTES"])


def _bad_request(message: str) -> tuple[Response, int]:
    return jsonify({"error": message}), 400


def _payload_too_large() -> tuple[Response, int]:
    return jsonify({"error": "file exceeds maximum allowed size"}), 413


@upload_bp.post("/upload")
def post_upload() -> tuple[Response, int]:
    max_bytes = _max_upload_bytes()

    advertised = request.content_length
    if advertised is not None and advertised > max_bytes:
        return _payload_too_large()

    if "file" not in request.files:
        return _bad_request("file part missing")

    upload = request.files["file"]
    filename = upload.filename or ""
    if not filename:
        return _bad_request("filename empty")
    for sep in _PATH_SEPARATORS:
        if sep in filename:
            return _bad_request("filename must not contain path separators")
    if not filename.lower().endswith(".mpp"):
        return _bad_request("only .mpp files are accepted")

    file_bytes = upload.read()
    if len(file_bytes) > max_bytes:
        return _payload_too_large()
    if len(file_bytes) == 0:
        return _bad_request("file is empty")

    session_id = get_session_id()
    record = _file_store().save(
        session_id=session_id,
        original_filename=filename,
        file_bytes=file_bytes,
    )
    add_uploaded_file_id(record.file_id)

    return (
        jsonify(
            {
                "file_id": record.file_id,
                "original_filename": record.original_filename,
                "size_bytes": record.size_bytes,
                "upload_timestamp": record.upload_timestamp.isoformat(),
            }
        ),
        201,
    )


@upload_bp.get("/session/files")
def get_session_files() -> tuple[Response, int]:
    session_id = get_session_id()
    records = _file_store().list_for_session(session_id)
    return (
        jsonify({"files": [record.model_dump(mode="json") for record in records]}),
        200,
    )


@upload_bp.delete("/session/files/<file_id>")
def delete_session_file(file_id: str) -> Response | tuple[Response, int]:
    if not _FILE_ID_RE.match(file_id):
        return _bad_request("invalid file_id")
    session_id = get_session_id()
    if file_id not in get_uploaded_file_ids():
        return jsonify({"error": "file not found in session"}), 404
    try:
        removed = _file_store().delete_one(session_id=session_id, file_id=file_id)
    finally:
        forget_uploads([file_id])
    if not removed:
        # Disk and session are out of sync — drop the orphan file_id so
        # subsequent calls don't keep returning a phantom record.
        remove_uploaded_file_id(file_id)
        return jsonify({"error": "file not found in session"}), 404
    remove_uploaded_file_id(file_id)
    return Response(status=204)


@upload_bp.delete("/session")
def delete_session() -> tuple[Response, int]:
    session_id = get_session_id()
    store = _file_store()
    file_ids = store.stored_file_ids(session_id)
    try:
        deleted = store.delete_session(session_id)
    finally:
        forget_uploads(file_ids)
    clear_session()
    return jsonify({"deleted_files": deleted}), 200


__all__ = ["upload_bp"]
