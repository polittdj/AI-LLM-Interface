"""Deleting the scratch copy of an upload, including when it will not go.

Every upload path writes the bytes to disk because extractors read from a
path, and deletes them in the same request (``cui-compliance-constraints
§2c``). Until ``.mpp`` that delete could not fail for an ordinary reason:
each extractor closed its own handle. Microsoft Project is another
process, and Windows refuses to delete a file it still holds. A
``PermissionError`` raised inside the ``finally`` then replaced the
sentence explaining the failure with a bare 500, and the copy stayed.

**A copy also stays when the tool is stopped while it reads**, because the
server is then ended at once and nothing here runs. So every copy is made in
one place, ``being_read`` in the uploads folder, in a directory of the process
that made it. That process holds a lock there for as long as it runs. The next
start deletes what it finds without one (:func:`clear_abandoned`), and leaves
alone what another running copy of the tool is reading. The legacy dashboard
keeps its files beside that place and never in it.
"""

from __future__ import annotations

import atexit
import contextlib
import os
import re
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO

from app.config import Config
from app.documents.base import DocumentError, ExtractedDocument

_ATTEMPTS = 5
_PAUSE_SECONDS = 0.2

_LEFT_BEHIND: set[Path] = set()
_LOCK = threading.Lock()

BEING_READ = "being_read"
"""No session of the legacy dashboard can be called this: theirs are 32 hex
digits."""
_OWNER = "owner.lock"
HEX_32 = re.compile(r"[0-9a-f]{32}")

_areas: dict[Path, tuple[Path, IO[bytes]]] = {}
"""This process's own directory in each uploads folder, and its lock."""


def _locked(handle: IO[bytes]) -> bool:
    """Take the lock, unless a running process has it. Windows and POSIX both
    let go of it when the process ends, however it ends."""
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def is_link(path: Path) -> bool:
    """What is behind it is somewhere else, and not the tool's."""
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def is_copy(path: Path) -> bool:
    """A file with the kind of name that a copy gets."""
    return not is_link(path) and path.is_file() and bool(HEX_32.fullmatch(path.stem))


def temporary_folders() -> list[Path]:
    """This session's temporary folder, and those of the user's other sessions.

    Windows can give each remote desktop session a folder of its own in the
    user's ``Temp``, called by the number of the session: ``Temp\\3`` on the
    workstation, 2026-12-23. After the next sign-in it is another one, and what
    a stop left would be looked for in the wrong place.
    """
    own = Path(tempfile.gettempdir())
    shared = own.parent if own.name.isdigit() else own
    if shared.name.lower() != "temp":
        return [own]
    others = [shared, *(path for path in shared.glob("*") if path.name.isdigit())]
    return [own, *(path for path in sorted(others) if path != own and not is_link(path))]


def uploads_folders() -> list[Path]:
    """The uploads folder, and that of each other session where it is in the
    temporary folder."""
    chosen = Path(Config.UPLOAD_ROOT)
    if chosen.parent != Path(tempfile.gettempdir()):
        return [chosen]
    return [folder / chosen.name for folder in temporary_folders()]


def new_copy(suffix: str, uploads: Path | None = None) -> Path:
    """Where to write a file so that it can be read. Nothing is there yet."""
    root = Path(uploads or Config.UPLOAD_ROOT)
    with _LOCK:
        area, _ = _areas.get(root, (None, None))
        if area is None or not area.is_dir():
            area = _new_area(root)
        return area / f"{uuid.uuid4().hex}{suffix.lower()}"


def _new_area(root: Path) -> Path:
    # Again where a start of the tool in this very moment took the directory
    # for abandoned. Not for ever: some network drives refuse every lock. The
    # copies are then made without one, and no start of the tool deletes them,
    # because it is refused the lock as well.
    for _ in range(5):
        area = root / BEING_READ / uuid.uuid4().hex
        area.mkdir(parents=True)
        handle = (area / _OWNER).open("a+b")
        if _locked(handle) and (area / _OWNER).exists():
            break
    _areas[root] = (area, handle)
    return area


@dataclass(frozen=True, slots=True)
class Cleared:
    """What a start of the tool found of runs that had been stopped."""

    copies: int = 0
    size: int = 0
    kept: int = 0
    """Copies that could not be deleted."""


def clear_abandoned(uploads: Path | None = None) -> Cleared:
    """Delete the copies of processes that are gone. Never raises: a copy that
    stays is no reason for the tool not to start."""
    found = Cleared()
    folders = [uploads] if uploads else uploads_folders()
    for area in [area for folder in folders for area in (folder / BEING_READ).glob("*")]:
        with contextlib.suppress(OSError):
            if HEX_32.fullmatch(area.name) and not is_link(area):
                found = _clear(area, found)
    return found


def _clear(area: Path, found: Cleared) -> Cleared:
    try:
        handle = (area / _OWNER).open("r+b")
    except OSError:
        return found  # being made in this moment, or not ours
    with handle:
        if not _locked(handle):
            return found
        for copy in [path for path in area.iterdir() if is_copy(path)]:
            try:
                size = copy.stat().st_size
                copy.unlink()
            except OSError:
                found = replace(found, kept=found.kept + 1)
            else:
                found = replace(found, copies=found.copies + 1, size=found.size + size)
        empty = [path.name for path in area.iterdir()] == [_OWNER]
        if empty and os.name != "nt":
            _remove_area(area)  # under the lock, or its next owner could lose it
    if empty and os.name == "nt":
        _remove_area(area)  # Windows does not delete an open file
    return found


def _remove_area(area: Path) -> None:
    """The lock and the directory, which are nobody's file. No matter if not."""
    with contextlib.suppress(OSError):
        (area / _OWNER).unlink(missing_ok=True)
        area.rmdir()


@atexit.register
def _leave() -> None:
    with _LOCK:
        for area, handle in _areas.values():
            handle.close()
            if area.is_dir() and [path.name for path in area.iterdir()] == [_OWNER]:
                _remove_area(area)
        _areas.clear()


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


__all__ = [
    "BEING_READ",
    "HEX_32",
    "Cleared",
    "clear_abandoned",
    "discard",
    "is_copy",
    "is_link",
    "new_copy",
    "read_and_discard",
    "retry_left_behind",
    "temporary_folders",
    "uploads_folders",
]
