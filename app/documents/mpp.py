"""Native Microsoft Project ``.mpp`` reader for chat and workspaces.

``.mpp`` is a closed binary format, so this extractor reads nothing
itself. It asks a *reader* for an :class:`app.models.Schedule` and
renders that as text (:mod:`app.documents.schedule_text`). The reader is
injectable for the reason the dashboard provider's is: the only one built
drives Microsoft Project, which no test machine has.

**The default reader is Microsoft Project itself**, through
:func:`app.parsers.parse_mpp`: the locked parser decision
(``BUILD-PLAN.md §2.3``), and the only reader whose dates and slack are
the scheduling engine's own. MPXJ is not used; that decision excludes it.

Links are read tolerantly here and strictly on the dashboard. The
dashboard computes a critical path, which one missing link makes wrong,
so it refuses. This path shows the schedule, so one link to another
project's file must not cost the analyst the other four thousand tasks;
what was left out is listed at the top of the text.

Failure messages are fixed sentences chosen by exception class, with the
parser's own ``reason`` in them. A parser exception's message is never
shown: it carries the scratch path, with the Windows user name in it, and
fragments of file content.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.documents.base import (
    DocumentExtractor,
    ExtractedDocument,
    ExtractorUnavailableError,
    MalformedDocumentError,
)
from app.documents.schedule_text import schedule_sections
from app.models import Schedule

_OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
"""First eight bytes of an OLE compound file, the container ``.mpp`` uses.

Checked before Microsoft Project is started. Given a text file, Project
opens an import wizard, on a window nobody can see.
"""


@dataclass(frozen=True, slots=True)
class ScheduleReader:
    """Something that turns an ``.mpp`` into a :class:`Schedule`.

    ``name`` is printed at the top of the extracted text, so a figure can
    always be traced to what read it.
    """

    name: str
    read: Callable[[Path], Schedule]


def _read_with_microsoft_project(path: Path) -> Schedule:
    from app.parsers import parse_mpp

    return parse_mpp(path, strict_links=False)


MICROSOFT_PROJECT = ScheduleReader(
    name="Microsoft Project on this computer, through its automation interface",
    read=_read_with_microsoft_project,
)


class MppExtractor(DocumentExtractor):
    """Reads ``.mpp`` into labelled text through a :class:`ScheduleReader`."""

    extensions = (".mpp",)
    kind = "ms-project"

    def __init__(self, reader: ScheduleReader = MICROSOFT_PROJECT) -> None:
        self._reader = reader

    def extract(self, path: Path) -> ExtractedDocument:
        name = path.name
        _require_ole_container(path)
        schedule = self._read(path)

        warnings = [f"{name}: {said}" for said in _read_in_full(schedule)]
        if not schedule.tasks:
            warnings.append(f"{name} opened, and contains no tasks.")
        if schedule.status_date is None:
            warnings.append(
                f"{name} has no status date set. Progress and lateness cannot "
                f"be judged against one."
            )
        # One line for each kind of thing. The first real file put four
        # hundred UniqueIDs on the screen and called two calendars six items.
        warnings.extend(
            f"{name}: {said}. The extracted text starts with the details."
            for said in schedule.reader_summary
        )

        return ExtractedDocument(
            source_name=name,
            kind=self.kind,
            sections=schedule_sections(schedule, reader=self._reader.name),
            metadata={
                "reader": self._reader.name,
                "tasks": str(len(schedule.tasks)),
                "links": str(len(schedule.relations)),
                "resources": str(len(schedule.resources)),
            },
            warnings=tuple(warnings),
            schedules=((name, schedule),),
        )

    def _read(self, path: Path) -> Schedule:
        from app.parsers.exceptions import (
            COMUnavailableError,
            MPOpenError,
            ReadRefusedError,
        )

        name = path.name
        try:
            return self._reader.read(path)
        except ReadRefusedError as exc:
            # The ones whose text is written for the analyst and is constant.
            raise ExtractorUnavailableError(f"{name} was not read. {exc}") from exc
        except COMUnavailableError as exc:
            raise ExtractorUnavailableError(
                f"{name} was not read. A .mpp file can only be read where "
                f"Microsoft Project is installed, and this tool could not "
                f"start it on this computer{_because(exc)}. If you can open the "
                f"file in Microsoft Project elsewhere, use File > Save As > XML "
                f"Format and add the .xml file instead."
            ) from exc
        except MPOpenError as exc:
            raise MalformedDocumentError(
                f"{name} was not read. Microsoft Project would not open it"
                f"{_because(exc)}. If you can open the file in Microsoft "
                f"Project yourself, use File > Save As > XML Format and add "
                f"the .xml file instead."
            ) from exc
        except Exception as exc:  # noqa: BLE001 — COM raises its own types
            raise MalformedDocumentError(
                f"{name} was not read. Microsoft Project opened it, but its "
                f"contents could not be read completely"
                f"{_because(exc)} ({type(exc).__name__}), so nothing from it "
                f"is shown."
            ) from exc


def _read_in_full(schedule: Schedule) -> list[str]:
    """The line under the file, or none for a reader held to no counts.

    What the read does not settle stands with it (``ReadCheck.not_settled``).
    """
    check = schedule.read_check
    if check is None:
        return []
    figures = (
        f"{check.tasks:,} tasks, {check.resources:,} resources and "
        f"{check.assignments_read:,} resource assignments, held against Microsoft "
        f"Project's own counts."
        + (
            f" {check.calendars} calendar(s) were read, with {check.calendar_exceptions:,} "
            f"entries for holidays and other exceptions to the usual week."
            if check.calendars
            else ""
        )
    )
    if check.not_settled:
        return [
            f"tasks, resources and resource assignments were read in full: {figures} "
            + " ".join(check.not_settled)
        ]
    return [f"read in full: {figures}"]


def _because(exc: Exception) -> str:
    """``exc``'s own account of the step that failed, if it has one."""
    from app.parsers.exceptions import reason_of

    reason = reason_of(exc)
    return f": {reason}" if reason else ""


def _require_ole_container(path: Path) -> None:
    try:
        with path.open("rb") as handle:
            signature = handle.read(len(_OLE_SIGNATURE))
    except OSError as exc:
        raise MalformedDocumentError(
            f"Could not read {path.name}: {type(exc).__name__}."
        ) from exc
    if signature != _OLE_SIGNATURE:
        raise MalformedDocumentError(
            f"{path.name} is not a Microsoft Project file. Its extension is "
            f".mpp but its contents are something else, so it was not opened."
        )


__all__ = ["MICROSOFT_PROJECT", "MppExtractor", "ScheduleReader"]
