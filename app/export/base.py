"""Export contract: what an exported conversation is allowed to claim.

An export leaves this tool and goes to a government customer, a claim
file, or a colleague who was not in the room. It is therefore held to a
stricter standard than the screen it came from: **the document must not
imply the model saw more than it saw.**

Three properties follow, and each is asserted by a test rather than
left to the renderers' good intentions:

* **Every attachment in scope is listed, including the ones that
  yielded nothing.** A scanned page OCR could not read, a workbook with
  no cached formula results — those are in the record. A reader looking
  at a conclusion and a file list must not conclude the file informed
  the conclusion when it was empty.
* **The backend that answered is named.** A remote gateway, a local
  model and a refusal read identically in a transcript. Which one
  produced the text is provenance, not trivia.
* **The classification travels with the document.** The tool records
  the marking it held the conversation under. **This is the tool's own
  record and not an authoritative CUI designation** — no primary source
  for CUI banner-marking format is cited in
  ``cui-compliance-constraints``, so none is invented here. The
  operator applies their organisation's marking.

Per ``§2c`` the export subsystem's output is CUI and must never reach
the git index. This package writes nothing to a server directory: every
renderer returns bytes, the route streams them, and the only copy is
the one the analyst saves. A file that is never written cannot be
committed.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


class ExportError(Exception):
    """Base for export failures."""


class ExporterUnavailableError(ExportError):
    """A renderer's optional dependency is absent.

    Named separately so the route can say *which package* and *how to
    install it* rather than surfacing an ImportError from deep inside a
    third-party call stack. Every renderer defers its import to render
    time for the same reason the document extractors do: the portable
    runtime on the target workstation may not carry it, and the
    application must still start.
    """


@dataclass(frozen=True, slots=True)
class ExportAttachment:
    """One document that was in scope, and whether it said anything."""

    filename: str
    kind: str
    byte_size: int
    sha256: str
    section_count: int
    is_empty: bool
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExportTurn:
    """One turn of the conversation."""

    role: str
    content: str
    timestamp: str
    answered_by: str = ""
    """The backend and model of this one answer: a conversation can have
    been answered by several."""

    def speaker(self, labels: Mapping[str, str]) -> str:
        """The name over this turn, the same in every format."""
        name = labels.get(self.role, self.role.capitalize())
        return f"{name} ({self.answered_by})" if self.answered_by else name


@dataclass(frozen=True, slots=True)
class ConversationExport:
    """Everything an exported conversation is entitled to state.

    Assembled by the route from the live conversation, so a renderer
    cannot reach past this into application state and quietly include
    something the contract above forbids.
    """

    title: str
    conversation_id: str
    exported_at: str
    classification: str
    backend: str
    turns: tuple[ExportTurn, ...] = ()
    attachments: tuple[ExportAttachment, ...] = ()
    project: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def empty_attachments(self) -> tuple[ExportAttachment, ...]:
        """Attachments that yielded no text. Never omitted from a render."""
        return tuple(a for a in self.attachments if a.is_empty)

    def provenance_rows(self) -> tuple[tuple[str, str], ...]:
        """Label/value pairs every renderer states, in one place.

        Shared so the three formats cannot drift into disagreeing about
        the same conversation — the failure ``HANDOFF.md §8.1o``
        records, which is what happens when two surfaces answer one
        question from two methods.
        """
        rows: list[tuple[str, str]] = [
            ("Conversation", self.title),
            ("Conversation ID", self.conversation_id),
            ("Exported", self.exported_at),
            ("Classification (tool record)", self.classification.upper()),
            ("Answered by", self.backend),
            ("Project workspace", self.project or "none selected"),
            ("Documents in scope", str(len(self.attachments))),
        ]
        empty = self.empty_attachments
        if empty:
            rows.append(
                (
                    "Documents yielding no text",
                    f"{len(empty)} — {', '.join(a.filename for a in empty)}",
                )
            )
        return tuple(rows)


class ConversationExporter(ABC):
    """Renders a :class:`ConversationExport` to one file format."""

    #: Short format token used in the route and the filename suffix.
    format: str = ""

    #: MIME type for the download response.
    media_type: str = ""

    @abstractmethod
    def render(self, export: ConversationExport) -> bytes:
        """Return the finished document as bytes.

        Raises :class:`ExporterUnavailableError` when the optional
        dependency is missing. Writes nothing to disk.
        """


def visible_turns(turns: Sequence[ExportTurn]) -> tuple[ExportTurn, ...]:
    """Turns with content, in order. Empty turns are dropped, not blanked."""
    return tuple(t for t in turns if t.content.strip())


__all__ = [
    "ConversationExport",
    "ConversationExporter",
    "ExportAttachment",
    "ExportError",
    "ExportTurn",
    "ExporterUnavailableError",
    "visible_turns",
]
