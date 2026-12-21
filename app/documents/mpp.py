"""Microsoft Project ``.mpp`` reader: a parsed schedule, as text.

``.mpp`` is a closed binary format, so unlike every other extractor here
this one does not read the bytes itself. It hands the file to a
**reader** that returns an :class:`app.models.Schedule`, and
:mod:`app.documents.schedule_text` renders that. The reader is
injectable, so nothing in this module depends on which one it is.

One reader exists: Microsoft Project itself, through
:class:`app.parsers.MPProjectParser`. It is used only where
``SCHEDULE_PARSER_ENABLED`` is set, the host is Windows, and ``pywin32``
imports. That is the same switch the schedule dashboard uses, and it is
off by default, because reading a file starts Microsoft Project on the
analyst's own desktop session. Where no reader is available the file is
refused with what to do instead, and nothing is guessed from its bytes.

A read is refused while Microsoft Project is open, because it could
close the analyst's own session
(:func:`app.parsers.zombie_cleanup.require_project_closed`).
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Protocol

from app.config import Config
from app.documents.base import (
    DocumentExtractor,
    ExtractedDocument,
    ExtractorUnavailableError,
    MalformedDocumentError,
)
from app.documents.schedule_text import render_schedule
from app.models import Schedule
from app.parsers.com_parser import MPProjectParser
from app.parsers.exceptions import COMUnavailableError, ProjectInUseError

#: First bytes of an OLE compound file, the container ``.mpp`` uses.
OLE_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")

#: How long one read waits for another before giving up.
READ_WAIT_SECONDS = 120.0


class ScheduleReader(Protocol):
    """Anything that turns a ``.mpp`` path into a :class:`Schedule`."""

    #: Named in the extracted text, so a figure can be traced to it.
    name: str

    #: What this reader does not see, one sentence each. Also in the text.
    caveats: tuple[str, ...]

    def read(self, path: Path) -> Schedule: ...


class MicrosoftProjectReader:
    """Reads through an installed Microsoft Project, one file at a time."""

    name = "Microsoft Project, through automation"
    caveats = (
        "The critical path computed from this reader's output matched "
        "Microsoft Project on two real schedules in 2026. Dates, lags and "
        "resources were not compared one by one: check a few against "
        "Project before relying on them.",
        "Task calendars, calendar exceptions, and level-of-effort, "
        "rolling-wave and schedule-margin markings are not read.",
    )

    # Microsoft Project automation is single-threaded, and two drops can
    # arrive on two request threads.
    _lock = threading.Lock()

    @staticmethod
    def is_available() -> bool:
        """True when switched on, on Windows, with ``pywin32`` present.

        Does not prove that Microsoft Project is installed; only a read
        shows that, and :meth:`read` then raises
        :class:`COMUnavailableError`.
        """
        if not Config.is_real_parser_enabled() or sys.platform != "win32":
            return False
        try:
            import win32com.client  # noqa: F401, PLC0415
        except ImportError:
            return False
        return True

    def read(self, path: Path) -> Schedule:
        if not self._lock.acquire(timeout=READ_WAIT_SECONDS):
            raise ProjectInUseError(
                "Another Microsoft Project file is still being read. Try "
                "again when it has finished."
            )
        try:
            with MPProjectParser() as parser:
                return parser.parse(path)
        finally:
            self._lock.release()


def default_reader() -> ScheduleReader | None:
    """The reader this installation can use, or ``None``."""
    return MicrosoftProjectReader() if MicrosoftProjectReader.is_available() else None


class MppExtractor(DocumentExtractor):
    """Reads a Microsoft Project ``.mpp`` into labelled text."""

    extensions = (".mpp",)
    kind = "ms-project"

    def __init__(self, reader: ScheduleReader | None = None) -> None:
        self._reader = reader

    def extract(self, path: Path) -> ExtractedDocument:
        self._require_ole(path)

        # Resolved for each file, not at construction: the registry
        # builds this object once and keeps it for the process.
        reader = self._reader or default_reader()
        if reader is None:
            raise ExtractorUnavailableError(
                f"{path.name} is a Microsoft Project file, and reading those "
                f"directly is not switched on in this installation. In "
                f"Microsoft Project, choose File, Save As, XML Format "
                f"(*.xml), and attach the .xml file instead. The README "
                f"section on Microsoft Project files says how to switch "
                f"direct reading on."
            )

        try:
            schedule = reader.read(path)
        except ProjectInUseError as exc:
            raise ExtractorUnavailableError(
                f"{path.name} was not read. {exc}"
            ) from exc
        except COMUnavailableError as exc:
            raise ExtractorUnavailableError(
                f"{path.name} was not read: Microsoft Project could not be "
                f"started. Check that it is installed on this computer and "
                f"opens normally."
            ) from exc
        except Exception as exc:  # noqa: BLE001 — a reader is third-party ground
            raise MalformedDocumentError(
                f"{path.name} could not be read as a schedule, so nothing "
                f"was taken from it. {self._detail(exc, path)}"
            ) from exc

        warnings = list(reader.caveats)
        if schedule.status_date is None:
            warnings.append(
                f"{path.name}: no status date was read. Set one in Microsoft "
                f"Project if progress against it matters."
            )
        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=render_schedule(
                schedule, reader=reader.name, caveats=reader.caveats
            ),
            metadata={
                "reader": reader.name,
                "tasks": str(len(schedule.tasks)),
                "links": str(len(schedule.relations)),
                "resources": str(len(schedule.resources)),
            },
            warnings=tuple(warnings),
        )

    @staticmethod
    def _require_ole(path: Path) -> None:
        """Refuse a file that is not a ``.mpp`` before anything opens it."""
        try:
            with path.open("rb") as handle:
                head = handle.read(len(OLE_SIGNATURE))
        except OSError as exc:
            raise MalformedDocumentError(
                f"Could not read {path.name}: {type(exc).__name__}."
            ) from exc
        if head != OLE_SIGNATURE:
            raise MalformedDocumentError(
                f"{path.name} is named .mpp but is not a Microsoft Project "
                f"file: it does not begin the way one does."
            )

    @staticmethod
    def _detail(exc: Exception, path: Path) -> str:
        """The first line of the failure, without the scratch folder."""
        lines = str(exc).strip().splitlines()
        first = lines[0] if lines else ""
        for full in (str(path), str(path.absolute())):
            first = first.replace(full, path.name)
        return f"Detail: {type(exc).__name__}: {first}" if first else (
            f"Detail: {type(exc).__name__}."
        )


__all__ = [
    "MicrosoftProjectReader",
    "MppExtractor",
    "ScheduleReader",
    "default_reader",
]
