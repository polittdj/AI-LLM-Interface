"""HTTP surface for project workspaces.

**Projects are deliberately not session-scoped**, and that is the one
place this blueprint departs from ``app/routes/chat.py``. A conversation
is memory-only and belongs to one browser session because a persisted
transcript is a CUI file that outlives the operation. A project exists
*to* outlive the session — loading a claim's material once and reusing
it is the whole feature — so scoping it to a session would defeat it.

The trade is deliberate and bounded: this tool runs on one analyst's
workstation, bound to ``127.0.0.1``, and the workspace root is a
directory that analyst chose. There is no second user to isolate from.
Were this ever served to more than one person, ownership would have to
be added here first, and nothing below should be read as a claim that
it already is.

Uploaded bytes are handed to the store, which extracts text and deletes
them. No route writes an original file anywhere.
"""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request

from app.config import Config
from app.documents.base import DocumentError, UnsupportedDocumentError
from app.projects.store import ProjectStore

projects_bp = Blueprint("projects", __name__)

_MAX_BYTES = getattr(Config, "MAX_UPLOAD_BYTES", 32 * 1024 * 1024)


def _store() -> ProjectStore:
    """Resolved per request so ``PROJECT_ROOT`` is honoured if it moves."""
    return ProjectStore()


def _error(code: str, message: str, status: int) -> tuple[Response, int]:
    return jsonify({"error": code, "message": message}), status


def _not_found(what: str = "project") -> tuple[Response, int]:
    return _error("not_found", f"No such {what}.", 404)


@projects_bp.post("/projects")
def create_project() -> tuple[Response, int]:
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return _error("bad_request", "Expected a JSON object.", 400)
    try:
        project = _store().create(
            name=body.get("name", ""),
            classification=body.get("classification", "cui"),
        )
    except ValueError as exc:
        return _error("bad_request", str(exc), 400)
    return jsonify(project.summary()), 201


@projects_bp.get("/projects")
def list_projects() -> tuple[Response, int]:
    projects = _store().list()
    return jsonify({"projects": [p.summary() for p in projects]}), 200


@projects_bp.get("/projects/<project_id>")
def read_project(project_id: str) -> tuple[Response, int]:
    store = _store()
    try:
        project = store.get(project_id)
    except ValueError:
        return _not_found()
    if project is None:
        return _not_found()
    documents = [d.summary() for d in store.list_documents(project_id)]
    payload = project.summary()
    payload["documents"] = documents
    return jsonify(payload), 200


@projects_bp.patch("/projects/<project_id>")
def rename_project(project_id: str) -> tuple[Response, int]:
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or "name" not in body:
        return _error("bad_request", "Expected {\"name\": ...}.", 400)
    try:
        project = _store().rename(project_id, body["name"])
    except ValueError as exc:
        return _error("bad_request", str(exc), 400)
    if project is None:
        return _not_found()
    return jsonify(project.summary()), 200


@projects_bp.delete("/projects/<project_id>")
def delete_project(project_id: str) -> tuple[Response, int]:
    try:
        removed = _store().delete(project_id)
    except ValueError:
        return _not_found()
    if not removed:
        return _not_found()
    return jsonify({}), 204


@projects_bp.post("/projects/<project_id>/documents")
def add_document(project_id: str) -> tuple[Response, int]:
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _error("bad_request", "Expected a file part named 'file'.", 400)

    payload = upload.read()
    if not payload:
        return _error("bad_request", "The uploaded file was empty.", 400)
    if len(payload) > _MAX_BYTES:
        return _error(
            "too_large",
            f"File exceeds the {_MAX_BYTES // (1024 * 1024)} MB limit.",
            413,
        )

    try:
        document = _store().add_document(project_id, upload.filename, payload)
    except KeyError:
        return _not_found()
    except UnsupportedDocumentError as exc:
        # An unsupported extension is the analyst's mistake, not a fault.
        # The extractor's own message already names every format that
        # does read; UnsupportedDocumentError is NOT a ValueError, so
        # catching only ValueError here turned that good message into a
        # 500 and told the analyst nothing.
        return _error("unsupported", str(exc), 400)
    except DocumentError as exc:
        # A supported format that will not read — a corrupt PDF, a
        # workbook that is not one. The same gap as the clause above, one
        # class over: MalformedDocumentError is not a ValueError either,
        # so this fell through to a bare 500 and the extractor's message,
        # naming the file, never reached the analyst. Found by review,
        # 2026-09-23; 422 matches routes/chat.py.
        return _error("extraction_failed", str(exc), 422)
    except ValueError as exc:
        return _error("bad_request", str(exc), 400)
    return jsonify(document.summary()), 201


@projects_bp.get("/projects/<project_id>/documents/<document_id>")
def read_document(project_id: str, document_id: str) -> tuple[Response, int]:
    try:
        document = _store().get_document(project_id, document_id)
    except ValueError:
        return _not_found("document")
    if document is None:
        return _not_found("document")
    payload = document.summary()
    payload["text"] = document.text
    return jsonify(payload), 200


@projects_bp.delete("/projects/<project_id>/documents/<document_id>")
def delete_document(project_id: str, document_id: str) -> tuple[Response, int]:
    try:
        removed = _store().delete_document(project_id, document_id)
    except ValueError:
        return _not_found("document")
    if not removed:
        return _not_found("document")
    return jsonify({}), 204
