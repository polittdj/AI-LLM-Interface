"""Microsoft PowerPoint reader.

Backed by ``python-pptx``. The import is deferred to extraction time so
this package stays importable where the optional reader is absent.

Three sources of text are pulled per slide, because a schedule briefing
puts its load-bearing content in all three and taking only the first
loses most of it:

* **Shape text** — titles, bullets, callouts.
* **Tables** — where milestone dates, variances, and status actually
  live in a program review deck.
* **Speaker notes** — frequently the only place the reasoning behind a
  date change is written down.

Charts are not extracted. Their underlying data lives in an embedded
workbook part, and reading it reliably is a larger job than it looks;
slides carrying chart shapes are flagged so the omission is visible
rather than assumed away.

Per ``cui-compliance-constraints §2a`` extracted content inherits the
deck's classification; per §2d this module logs nothing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.documents.base import (
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    ExtractorUnavailableError,
    MalformedDocumentError,
)

DEFAULT_MAX_SLIDES: int | None = None
"""Slides rendered. ``None`` means every one of them.

**Operator ruling 2026-09-22: uncapped.** Was 300. The analyst met the
spreadsheet equivalent of this bound on a real working file and lost
data to it, so every extraction cap in this package was removed at the
same time rather than one at a time. It stays a parameter: a caller
that wants a bound can set one, and a bound that is set still announces
itself.
"""


def _require_pptx() -> Any:
    try:
        from pptx import Presentation
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ExtractorUnavailableError(
            "Reading .pptx requires the 'python-pptx' package, which is not "
            "installed in this runtime. Install it with: "
            "pip install python-pptx"
        ) from exc
    return Presentation


def _table_text(table: Any) -> str:
    lines: list[str] = []
    for row in table.rows:
        cells = [(cell.text or "").strip().replace("\n", " ") for cell in row.cells]
        while cells and not cells[-1]:
            cells.pop()
        if cells:
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _notes_text(slide: Any) -> str:
    if not getattr(slide, "has_notes_slide", False):
        return ""
    notes_slide = slide.notes_slide
    frame = getattr(notes_slide, "notes_text_frame", None)
    return (frame.text or "").strip() if frame is not None else ""


class PptxExtractor(DocumentExtractor):
    """Reads a ``.pptx`` into one section per slide."""

    extensions = (".pptx",)
    kind = "pptx"

    def __init__(self, max_slides: int | None = DEFAULT_MAX_SLIDES) -> None:
        self._max_slides = max_slides

    def extract(self, path: Path) -> ExtractedDocument:
        Presentation = _require_pptx()

        try:
            presentation = Presentation(str(path))
        except Exception as exc:
            raise MalformedDocumentError(
                f"{path.name} could not be opened as a PowerPoint "
                f"presentation: {type(exc).__name__}."
            ) from exc

        slides = list(presentation.slides)
        sections: list[DocumentSection] = []
        warnings: list[str] = []
        charts_seen = 0

        for index, slide in enumerate(slides[: self._max_slides]):
            number = index + 1
            blocks: list[str] = []
            tables = 0

            for shape in slide.shapes:
                if getattr(shape, "has_chart", False):
                    charts_seen += 1
                if getattr(shape, "has_table", False):
                    tables += 1
                    rendered = _table_text(shape.table)
                    if rendered:
                        blocks.append(f"[table]\n{rendered}")
                    continue
                if getattr(shape, "has_text_frame", False):
                    text = (shape.text_frame.text or "").strip()
                    if text:
                        blocks.append(text)

            notes = _notes_text(slide)
            if notes:
                blocks.append(f"[speaker notes]\n{notes}")

            sections.append(
                DocumentSection(
                    label=f"Slide {number}",
                    text="\n\n".join(blocks),
                    row_count=tables or None,
                )
            )

        if self._max_slides is not None and len(slides) > self._max_slides:
            warnings.append(
                f"Only the first {self._max_slides} of {len(slides)} slide(s) "
                f"were extracted."
            )
        if charts_seen:
            warnings.append(
                f"{charts_seen} chart shape(s) were present. Chart series "
                f"data is not extracted; any figure shown only in a chart is "
                f"absent from this text."
            )

        empty = sum(1 for section in sections if section.is_empty())
        if sections and empty == len(sections):
            warnings.append(
                f"{path.name} yielded no text from any of its "
                f"{len(sections)} slide(s). The deck may be entirely images."
            )

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata={
                "slide_count": str(len(slides)),
                "slides_extracted": str(len(sections)),
                "slides_without_text": str(empty),
                "chart_shapes": str(charts_seen),
            },
            warnings=tuple(warnings),
        )


__all__ = ["DEFAULT_MAX_SLIDES", "PptxExtractor"]
