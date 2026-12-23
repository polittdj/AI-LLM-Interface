"""Copies that earlier versions of the tool left behind, shown and then deleted.

``python -m app.documents.leftovers``

Until 2026-12-23 a copy made for reading had no place of its own
(:mod:`app.documents.scratch`). When the tool was stopped during a read it
stayed, and nothing on disk says for certain whose it was. So nothing here is
deleted by itself: the list comes first, and then the question.

**What the legacy dashboard stored is not listed.** It writes a record beside
each file (``.meta.json``), in a folder for each browser session, and the chat's
folders have another name. A folder with a record in it, or with anything else
that the chat never wrote, is passed over whole and counted. A schedule of the
dashboard whose record is missing cannot be told from a copy. So schedules are a
list of their own that says so, and every file is chosen by its number.
"""

from __future__ import annotations

import contextlib
import re
import sys
from datetime import datetime
from pathlib import Path

from app.documents.registry import default_registry
from app.documents.scratch import (
    HEX_32,
    is_copy,
    is_link,
    temporary_folders,
    uploads_folders,
)

_MKSTEMP = re.compile(r"tmp[a-z0-9_]{8}")


def _is_readable(path: Path) -> bool:
    return path.suffix.lower() in default_registry().supported_extensions


def in_uploads(uploads: Path) -> tuple[list[Path], int]:
    """The chat's own copies, and how many folders were passed over."""
    copies: list[Path] = []
    passed_over = 0
    for folder in sorted(uploads.glob("*")):
        if not HEX_32.fullmatch(folder.name) or not folder.is_dir():
            continue
        held = [] if is_link(folder) else sorted(folder.iterdir())
        if held and all(is_copy(path) and _is_readable(path) for path in held):
            copies += held
        elif held or is_link(folder):
            passed_over += 1
    return copies, passed_over


def in_temporary_folder(folder: Path) -> list[Path]:
    """Copies of documents added to a project, and of the files in a zip."""
    copies = [
        path
        for path in folder.glob("tmp*")
        if _MKSTEMP.fullmatch(path.stem) and path.is_file() and not is_link(path)
    ]
    for unpacked in folder.glob("asas_zip_*"):
        if unpacked.is_dir() and not is_link(unpacked):
            copies += [path for path in unpacked.iterdir() if is_copy(path)]
    return sorted(path for path in copies if _is_readable(path))


def chosen(answer: str, count: int) -> list[int] | None:
    """The numbers in ``DELETE 1 3 5-7`` or ``DELETE ALL``. ``None`` for anything
    else: what is not understood deletes nothing."""
    word, *wanted = answer.replace(",", " ").split() or [""]
    if word != "DELETE" or not wanted:
        return None
    if wanted == ["ALL"]:
        return list(range(1, count + 1))
    numbers: set[int] = set()
    for part in wanted:
        span = re.fullmatch(r"(\d{1,6})(?:-(\d{1,6}))?", part)
        if not span:
            return None
        first, last = int(span[1]), int(span[2] or span[1])
        if not 1 <= first <= last <= count:
            return None
        numbers.update(range(first, last + 1))
    return sorted(numbers)


def _offer(copies: list[Path]) -> None:
    found = [path.stat() for path in copies]
    for number, (path, seen) in enumerate(zip(copies, found, strict=True), start=1):
        changed = datetime.fromtimestamp(seen.st_mtime).strftime("%Y-%m-%d %H:%M")
        print(f"  {number:>3}. {seen.st_size:>13,} bytes  {changed}  {path}")
    numbers = chosen(
        input(
            "Press Enter to keep them. To delete some, type for example DELETE 1 3 5-7, "
            "or DELETE ALL: "
        ),
        len(copies),
    )
    if numbers is None:
        print("Nothing was deleted.")
        return
    gone = 0
    for path, seen in [(copies[number - 1], found[number - 1]) for number in numbers]:
        try:
            now = path.stat()
            if (now.st_size, now.st_mtime_ns) != (seen.st_size, seen.st_mtime_ns):
                print(f"  Not deleted, it has changed since it was listed: {path}")
                continue
            path.unlink()
            gone += 1
        except OSError as exc:
            print(f"  Not deleted ({type(exc).__name__}): {path}")
            continue
        if HEX_32.fullmatch(path.stem):
            with contextlib.suppress(OSError):  # there is more in it
                path.parent.rmdir()
    print(f"Deleted {gone} of {len(numbers)}.")


def main() -> int:
    print("Stop Analyst AI first: a file it is reading now could be listed here.")
    print("Looked in:")
    copies: list[Path] = []
    passed_over = 0
    for folder in uploads_folders():
        print(f"  {folder}")
        found, others = in_uploads(folder)
        copies += found
        passed_over += others
    temporary: list[Path] = []
    for folder in temporary_folders():
        print(f"  {folder}")
        temporary += in_temporary_folder(folder)

    schedules = [path for path in copies if path.suffix.lower() == ".mpp"]
    lists = [
        ("Copies that the chat left", "", [path for path in copies if path not in schedules]),
        (
            "Microsoft Project files that the chat or the reader check left",
            "If you ever used the old dashboard, one of these can be a file of it whose "
            "record is missing. Look at the dates.",
            schedules,
        ),
        (
            "Files in the temporary folders named as this tool named its copies",
            "Other programs use such names too. Look at the dates and sizes.",
            temporary,
        ),
    ]
    for number, (title, caution, found) in enumerate(lists, start=1):
        print(f"\n{number}. {title}: {len(found)}")
        if found:
            if caution:
                print(f"   {caution}")
            _offer(found)
    if passed_over:
        print(
            f"\n{passed_over} folder(s) hold something the chat never wrote, such as "
            "files of the old dashboard. They are not listed and not touched."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
