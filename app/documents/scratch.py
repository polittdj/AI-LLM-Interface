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
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from app.documents.base import DocumentError, ExtractedDocument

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


_COPY_REMAINS = (
    "The temporary copy made for reading could not be deleted, because "
    "another program still has it open. This tool tries again when the next "
    "file is added and when it stops. Closing Microsoft Project releases it."
)


def read_and_discard(
    path: Path | str, name: str, read: Callable[[], ExtractedDocument]
) -> ExtractedDocument:
    """Run ``read``, delete ``path``, and say so if the copy stays.

    The one way the three upload paths read a scratch copy. ``name`` is
    what the analyst calls the file. A copy that remains is reported
    whether or not the read worked: a read that timed out is when Project
    is likeliest to be holding the file still.
    """
    try:
        document = read()
    except DocumentError as exc:
        if discard(path):
            raise
        noted = _with_sentence(exc, _COPY_REMAINS)
        if noted is None:
            raise
        # The originating error stays ``__cause__``, as the registry keeps it.
        raise noted from (exc.__cause__ if exc.__cause__ is not None else exc)
    except BaseException:
        discard(path)
        raise
    if discard(path):
        return document
    return replace(document, warnings=(*document.warnings, f"{name}: {_COPY_REMAINS}"))


def _with_sentence(exc: DocumentError, sentence: str) -> DocumentError | None:
    """The same failure saying one thing more, or None if it cannot."""
    try:
        return type(exc)(f"{exc} {sentence}")
    except TypeError:
        return None


__all__ = ["discard", "read_and_discard", "retry_left_behind"]
