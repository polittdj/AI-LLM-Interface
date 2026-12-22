"""Server-rendered UI surface for the upload-session feature.

Companion to :mod:`app.web.upload_routes`. The route module provides
the JSON API; this module renders the HTML landing page that consumes
that API via vanilla JS, and provides a single no-JS-friendly form
endpoint for the "End Session" workflow per BUILD-PLAN P21
(progressive enhancement / no-JS fallback).

Legacy since the operator ruling of 2026-12-22 ("i don't want the legacy
dashboard."): :func:`app.create_app` registers this blueprint only when
``LEGACY_DASHBOARD_ENABLED`` is on. Otherwise neither route below exists
and ``/`` redirects to ``/chat``. ``/static`` used to be served by this
blueprint and is now the application's own, so the chat page keeps its
stylesheet and script whether or not this is registered.

Routes
------

* ``GET /`` — render the upload landing page. The file list is
  server-rendered from ``FileStore.list_for_session`` so the page is
  fully populated even with JavaScript disabled.
* ``POST /end-session-form`` — form-encoded fallback for the
  end-session workflow. Wipes every session file and redirects (303)
  back to ``/``. JS-enabled clients use the existing
  ``DELETE /session`` JSON endpoint instead.

This blueprint does NOT duplicate any logic from
:mod:`app.web.upload_routes`. It re-uses
:class:`app.storage.file_store.FileStore` and the helpers in
:mod:`app.sessions.upload_session` directly.
"""

from __future__ import annotations

from flask import (
    Blueprint,
    Response,
    current_app,
    redirect,
    render_template,
    url_for,
)

from app.metrics.dashboard.provider import forget_uploads
from app.sessions.upload_session import clear_session, get_session_id
from app.storage.file_store import FileStore

PRIVACY_NOTICE_TEXT: str = (
    "Files you upload stay on this workstation only. They are not "
    "sent to any cloud service. Click 'End Session' below to delete "
    "every file immediately."
)

upload_view_bp = Blueprint(
    "upload_view",
    __name__,
    template_folder="templates",
)


def _file_store() -> FileStore:
    return FileStore(current_app.config["UPLOAD_ROOT"])


def _max_upload_mb() -> int:
    max_bytes = int(current_app.config["MAX_UPLOAD_BYTES"])
    return max_bytes // (1024 * 1024)


@upload_view_bp.get("/")
def index() -> str:
    """Render the upload landing page with the server-side file list."""
    session_id = get_session_id()
    records = _file_store().list_for_session(session_id)
    files = [record.model_dump(mode="json") for record in records]
    return render_template(
        "upload.html",
        files=files,
        max_upload_mb=_max_upload_mb(),
        privacy_text=PRIVACY_NOTICE_TEXT,
    )


@upload_view_bp.post("/end-session-form")
def end_session_form() -> Response:
    """No-JS-friendly end-session endpoint.

    Receives a form-encoded POST, wipes every file in the session
    directory, clears session keys, and redirects (303 See Other)
    back to ``/`` so the browser issues a GET.
    """
    session_id = get_session_id()
    store = _file_store()
    file_ids = store.stored_file_ids(session_id)
    try:
        store.delete_session(session_id)
    finally:
        forget_uploads(file_ids)
    clear_session()
    return redirect(url_for("upload_view.index"), code=303)


__all__ = ["PRIVACY_NOTICE_TEXT", "upload_view_bp"]
