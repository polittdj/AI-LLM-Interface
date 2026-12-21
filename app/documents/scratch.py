"""Deleting the scratch copy of an upload, including when it will not go.

Every upload path writes the bytes to disk because extractors read from a
path, and deletes them in the same request (``cui-compliance-constraints
§2c``). Until ``.mpp`` that delete could not fail for an ordinary reason:
each extractor closed its own handle. Microsoft Project is another
process, and Windows refuses to delete a file it still holds. A
``PermissionError`` raised inside the ``finally`` then replaced the
sentence explaining the failure with a bare 500, and the copy stayed.
"""

from __future__ import annotations

import atexit
import threading
import time
from dataclasses import replace
from pathlib import Path

from app.documents.base import ExtractedDocument

_ATTEMPTS = 5
_PAUSE_SECONDS = 0.2

_LEFT_BEHIND: set[Path] = set()
_LOCK = threading.Lock()


def discard(path: Path | str) -> bool:
    """Delete ``path``. False when another program still holds it.

    Never raises for that reason, so it is safe in a ``finally``. A copy
    that would not go is tried again on the next call and at exit.
    """
    retry_left_behind()
    target = Path(path)
    for attempt in range(_ATTEMPTS):
        try:
            target.unlink(missing_ok=True)
            return True
        except OSError:
            if attempt < _ATTEMPTS - 1:
                time.sleep(_PAUSE_SECONDS)
    with _LOCK:
        _LEFT_BEHIND.add(target)
    return False


@atexit.register
def retry_left_behind() -> None:
    """Try again for every copy an earlier call could not delete."""
    with _LOCK:
        for target in list(_LEFT_BEHIND):
            try:
                target.unlink(missing_ok=True)
            except OSError:
                continue
            _LEFT_BEHIND.discard(target)


def with_copy_warning(document: ExtractedDocument, name: str) -> ExtractedDocument:
    """``document`` plus a warning that a copy of ``name`` is still on disk."""
    warning = (
        f"{name}: the temporary copy made for reading could not be deleted, "
        f"because another program still has it open. This tool tries again "
        f"when the next file is added and when it stops. Closing Microsoft "
        f"Project releases it."
    )
    return replace(document, warnings=(*document.warnings, warning))


__all__ = ["discard", "retry_left_behind", "with_copy_warning"]
