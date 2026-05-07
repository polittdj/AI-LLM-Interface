"""Flask-session helpers for the upload feature.

Two session keys are this module's sole jurisdiction:

* ``session['session_id']``           — UUID4 hex, lazily created.
* ``session['uploaded_file_ids']``   — ``list[str]`` of file_ids,
  insertion-ordered, deduplicated.

The M12 ``classification`` key is intentionally untouched here. Per
BUILD-PLAN §5 Milestone 13, the upload feature does not interact with
classification — every uploaded file is treated as CUI by storage
policy regardless of the analyst's classification toggle.
"""

from __future__ import annotations

import re
import uuid

from flask import session

_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")

_SESSION_ID_KEY = "session_id"
_UPLOADED_FILE_IDS_KEY = "uploaded_file_ids"


def _validate_file_id(file_id: str) -> None:
    if not isinstance(file_id, str) or not _FILE_ID_RE.match(file_id):
        raise ValueError(
            "file_id must be a 32-character lowercase hex string."
        )


def get_session_id() -> str:
    """Return the current session_id, creating one if absent.

    Persists ``uuid4().hex`` under ``session['session_id']`` on first
    access. Subsequent calls within the same session return the
    same value.
    """
    existing = session.get(_SESSION_ID_KEY)
    if isinstance(existing, str) and existing:
        return existing
    new_id = uuid.uuid4().hex
    session[_SESSION_ID_KEY] = new_id
    return new_id


def get_uploaded_file_ids() -> list[str]:
    """Return the list of file_ids associated with this session."""
    raw = session.get(_UPLOADED_FILE_IDS_KEY)
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, str)]


def add_uploaded_file_id(file_id: str) -> None:
    """Append ``file_id`` if not already present, preserving insertion order."""
    _validate_file_id(file_id)
    current = get_uploaded_file_ids()
    if file_id in current:
        return
    current.append(file_id)
    session[_UPLOADED_FILE_IDS_KEY] = current


def remove_uploaded_file_id(file_id: str) -> bool:
    """Remove ``file_id`` from the session list. True iff it was present."""
    _validate_file_id(file_id)
    current = get_uploaded_file_ids()
    if file_id not in current:
        return False
    current.remove(file_id)
    session[_UPLOADED_FILE_IDS_KEY] = current
    return True


def clear_session() -> None:
    """Pop ``session_id`` and ``uploaded_file_ids`` from the Flask session.

    Does NOT touch disk — the caller (typically the route layer)
    is responsible for invoking
    :meth:`app.storage.file_store.FileStore.delete_session` first.
    """
    session.pop(_SESSION_ID_KEY, None)
    session.pop(_UPLOADED_FILE_IDS_KEY, None)


__all__ = [
    "add_uploaded_file_id",
    "clear_session",
    "get_session_id",
    "get_uploaded_file_ids",
    "remove_uploaded_file_id",
]
