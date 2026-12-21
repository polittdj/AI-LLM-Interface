"""Deleting the scratch copy of an uploaded document.

Every upload path writes the bytes to a temporary file, extracts, and
deletes the file in a ``finally``, so no copy of a controlled document
outlives the request (``cui-compliance-constraints §2c``). On Windows a
file another program holds open cannot be deleted, and reading an
``.mpp`` hands the file to another program, which lets go of it a moment
after it is told to. So a refusal is retried for a few seconds.

A copy that still cannot be deleted is reported, not passed over: the
upload fails, and the message says where the copy is.
"""

from __future__ import annotations

import time
from pathlib import Path

from app.documents.base import DocumentError

#: How long a file that is held open is given to be released.
DELETE_WAIT_SECONDS = 10.0

_POLL_SECONDS = 0.25


class ScratchCopyLeftError(DocumentError):
    """Raised when the temporary copy of an upload could not be deleted."""


def delete_scratch(path: Path, display_name: str) -> None:
    """Delete ``path``, waiting briefly for another program to release it.

    ``display_name`` is the name the analyst knows the file by.
    """
    deadline = time.monotonic() + DELETE_WAIT_SECONDS
    while True:
        try:
            path.unlink(missing_ok=True)
            return
        except OSError as exc:
            if time.monotonic() >= deadline:
                raise ScratchCopyLeftError(
                    f"{display_name} was not added: the temporary copy made "
                    f"to read it could not be deleted, because another "
                    f"program has it open. Close Microsoft Project if it is "
                    f"running, then delete {path}."
                ) from exc
        time.sleep(_POLL_SECONDS)


__all__ = ["ScratchCopyLeftError", "delete_scratch"]
