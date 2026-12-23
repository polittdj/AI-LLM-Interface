"""Document extraction contracts for the analyst upload path.

This package is deliberately separate from :mod:`app.parsers`. That
package is the Phase 1 forensic pipeline: it reads a Microsoft Project
``.mpp`` via COM into a :class:`app.models.Schedule` for the CPM and
manipulation engines, and its contracts are locked by BUILD-PLAN M3 and
M13 acceptance criteria. This package answers a different question —
"what text does this file contain that a model can reason over?"

An extractor returns labelled text with provenance, so that any claim a
model makes can be traced back to a named sheet, page, slide, or table
rather than to an undifferentiated blob. Where a file was read into a
:class:`Schedule` on the way to its text, that is handed on as well, in
memory only, so that what a question asks can be calculated and not read
out of a table by a model.

CUI posture: extracted text inherits the classification of its source
file per ``cui-compliance-constraints §2a``. Extractors are pure local
computation — they open no sockets, write no temporary files outside a
caller-supplied path, and shell out to nothing, with one exception:
``.mpp`` has no reader but Microsoft Project, so
:mod:`app.documents.mpp` drives the copy installed on this machine
through :mod:`app.parsers`. Per §2d they log
nothing; diagnostics travel as :attr:`ExtractedDocument.warnings` so the
caller decides what is safe to surface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from app.models import Schedule


class DocumentError(Exception):
    """Root of the document-extraction exception tree.

    Callers catch this to recognize any extraction failure without
    depending on which optional third-party reader was involved.
    """


class UnsupportedDocumentError(DocumentError):
    """Raised when no registered extractor claims a file extension.

    The registry fails closed: an unrecognized extension is refused
    rather than guessed at by sniffing content. Treating an unknown
    file as text and feeding the result to a model is how binary
    garbage becomes a confident answer.
    """


class MalformedDocumentError(DocumentError):
    """Raised when a file carries the right extension but will not parse.

    Distinct from :class:`UnsupportedDocumentError`: the format is
    supported, this particular file is broken. The originating error is
    preserved as ``__cause__``.
    """


class ExtractorUnavailableError(DocumentError):
    """Raised when an extractor's optional dependency is not installed.

    Office-format extractors depend on third-party readers that may be
    absent from a portable runtime. The extractor fails with an
    actionable message naming the missing package rather than an
    ImportError from deep inside the call stack.
    """


@dataclass(frozen=True, slots=True)
class DocumentSection:
    """One labelled, traceable unit of extracted text.

    ``label`` is the provenance a model's citation points back to — a
    sheet name, a page number, a slide number, a P6 table name. It is
    what makes "the schedule says X" checkable.
    """

    label: str
    text: str
    row_count: int | None = None

    def is_empty(self) -> bool:
        return not self.text.strip()


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """Everything one file yielded, with provenance and diagnostics.

    ``metadata`` carries format-level facts (P6 export version, PDF page
    count, workbook sheet names). ``warnings`` carries recoverable
    problems — a sheet that would not read, a page with no extractable
    text layer — so a partial extraction is visibly partial instead of
    quietly short.
    """

    source_name: str
    kind: str
    sections: tuple[DocumentSection, ...] = ()
    metadata: Mapping[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    schedules: tuple[tuple[str, Schedule], ...] = ()
    """Each schedule read, under the name its file has. Never stored."""

    @property
    def section_count(self) -> int:
        return len(self.sections)

    def renamed(self, scratch_name: str, display_name: str) -> ExtractedDocument:
        """The same extraction, speaking of the file by its real name.

        Every upload path writes the bytes to a generated scratch name
        before extracting — a ``uuid4`` hex for chat uploads and zip
        members, an ``mkstemp`` name for workspace documents — and the
        extractors name the file they were handed. **Reported
        2026-09-23:** the analyst's screen said *"6 page(s) of
        8588d2bc2c274094b2ae9db3a1362308.pdf carried no text layer"*
        about a PDF they knew as *CP12 Support for Salary Based
        Rates.pdf*. A diagnostic that names a file nobody has cannot be
        acted on, and in a zip of twenty members cannot even be matched
        to its document by elimination.

        Diagnostics, labels and ``source_name`` are rewritten. **Section
        text is not**: it is the document's own words, and no extractor
        writes its path into them — ``tests/test_scratch_names.py``
        asserts that end to end for zip members and workspace documents
        and through the registry — so
        rewriting it could only ever change content, never repair a
        leak.
        """
        if not scratch_name or scratch_name == display_name:
            return self
        return replace(
            self,
            source_name=self.source_name.replace(scratch_name, display_name),
            sections=tuple(
                DocumentSection(
                    label=section.label.replace(scratch_name, display_name),
                    text=section.text,
                    row_count=section.row_count,
                )
                for section in self.sections
            ),
            warnings=tuple(
                warning.replace(scratch_name, display_name)
                for warning in self.warnings
            ),
            schedules=tuple(
                (name.replace(scratch_name, display_name), schedule)
                for name, schedule in self.schedules
            ),
        )

    @property
    def is_empty(self) -> bool:
        """True iff no section carries any non-whitespace text.

        An empty extraction is a meaningful result, not a failure: a
        scanned PDF with no text layer parses perfectly and yields
        nothing. The caller needs to tell that apart from a crash.
        """
        return all(section.is_empty() for section in self.sections)

    def to_prompt_text(self, max_chars: int | None = None) -> str:
        """Render sections as labelled text suitable for a model prompt.

        Each section is prefixed with its label so provenance survives
        into the prompt. When ``max_chars`` is set, truncation happens on
        a section boundary where possible and appends an explicit notice,
        so a model is never silently handed a fragment it believes to be
        whole.
        """
        parts: list[str] = []
        used = 0

        for section in self.sections:
            if section.is_empty():
                continue
            block = f"--- {section.label} ---\n{section.text.strip()}\n"
            if max_chars is not None and used + len(block) > max_chars:
                remaining = max_chars - used
                if remaining > 0:
                    parts.append(block[:remaining])
                parts.append(
                    f"\n[TRUNCATED: {self.source_name} exceeded "
                    f"{max_chars} characters; content below this point "
                    f"was not included.]"
                )
                break
            parts.append(block)
            used += len(block)

        return "\n".join(parts).strip()


class DocumentExtractor(ABC):
    """Reads one family of file formats into an ExtractedDocument.

    Implementations are pure local computation. Construction must not
    touch the filesystem or the network; all work happens in
    :meth:`extract`.
    """

    #: Lowercased extensions, with leading dot, this extractor claims.
    extensions: tuple[str, ...] = ()

    #: Short stable identifier recorded as ExtractedDocument.kind.
    kind: str = ""

    @abstractmethod
    def extract(self, path: Path) -> ExtractedDocument:
        """Extract labelled text from ``path``.

        Raises :class:`MalformedDocumentError` when the file carries a
        claimed extension but cannot be read, and
        :class:`ExtractorUnavailableError` when a required optional
        dependency is missing.
        """


__all__ = [
    "DocumentError",
    "DocumentExtractor",
    "DocumentSection",
    "ExtractedDocument",
    "ExtractorUnavailableError",
    "MalformedDocumentError",
    "UnsupportedDocumentError",
]
