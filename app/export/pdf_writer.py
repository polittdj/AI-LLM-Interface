"""PDF renderer, backed by ``reportlab``.

Measured 2026-09-22: ``reportlab`` publishes a ``py3-none-any`` wheel,
so it installs without a compiler and without administrator rights on
the target workstation (``CLAUDE.md §1``). The import is deferred to
render time so a runtime lacking it loses one format rather than the
application.

``Paragraph`` is used rather than raw ``drawString`` because a cost
narrative wraps, and a renderer that silently clips a sentence at the
right margin would be this codebase's oldest defect in a new costume.
"""

from __future__ import annotations

import io
from html import escape

from app.export.base import (
    ConversationExport,
    ConversationExporter,
    ExporterUnavailableError,
    visible_turns,
)

_ROLE_LABELS = {"user": "Analyst", "assistant": "Assistant", "system": "System"}


class PdfExporter(ConversationExporter):
    format = "pdf"
    media_type = "application/pdf"

    def render(self, export: ConversationExport) -> bytes:
        try:
            from reportlab.lib.enums import TA_LEFT
            from reportlab.lib.pagesizes import LETTER
            from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
            from reportlab.lib.units import inch
            from reportlab.platypus import (
                PageBreak,
                Paragraph,
                SimpleDocTemplate,
                Spacer,
            )
        except ImportError as exc:
            raise ExporterUnavailableError(
                "PDF export requires the 'reportlab' package, which is not "
                "installed. Install it with: pip install reportlab — it is "
                "a pure-Python wheel and needs no administrator rights."
            ) from exc

        styles = getSampleStyleSheet()
        body = ParagraphStyle(
            "ExportBody",
            parent=styles["BodyText"],
            alignment=TA_LEFT,
            spaceAfter=8,
        )
        marking = ParagraphStyle(
            "Marking", parent=styles["Normal"], fontSize=9, spaceAfter=12
        )

        story: list[object] = [
            Paragraph(escape(export.title), styles["Title"]),
            Paragraph(
                f"<b>{escape(export.classification.upper())}</b> — marking "
                f"recorded by the tool for this conversation. Apply your "
                f"organisation's own CUI marking before release.",
                marking,
            ),
            Paragraph("Provenance", styles["Heading2"]),
        ]
        for label, value in export.provenance_rows():
            story.append(
                Paragraph(f"<b>{escape(label)}:</b> {escape(value)}", body)
            )

        if export.attachments:
            story.append(Paragraph("Documents in scope", styles["Heading2"]))
            for attachment in export.attachments:
                state = (
                    "<b>NO TEXT EXTRACTED</b>"
                    if attachment.is_empty
                    else f"{attachment.section_count} section(s)"
                )
                story.append(
                    Paragraph(
                        f"{escape(attachment.filename)} "
                        f"({escape(attachment.kind)}) — {state}<br/>"
                        f"<font size=7>SHA-256 {escape(attachment.sha256)}</font>",
                        body,
                    )
                )

        if export.notes:
            story.append(Paragraph("Extraction notes", styles["Heading2"]))
            for note in export.notes:
                story.append(Paragraph(escape(note), body))

        story.append(PageBreak())
        story.append(Paragraph("Conversation", styles["Heading2"]))
        for turn in visible_turns(export.turns):
            speaker = _ROLE_LABELS.get(turn.role, turn.role.capitalize())
            story.append(
                Paragraph(
                    f"<b>{escape(speaker)}</b> "
                    f"<font size=7>{escape(turn.timestamp)}</font>",
                    body,
                )
            )
            # Newlines are not markup to reportlab; without this a
            # multi-paragraph answer renders as one wall.
            for block in turn.content.split("\n"):
                if block.strip():
                    story.append(Paragraph(escape(block), body))
            story.append(Spacer(1, 0.12 * inch))

        buffer = io.BytesIO()
        SimpleDocTemplate(
            buffer,
            pagesize=LETTER,
            title=export.title,
            leftMargin=0.9 * inch,
            rightMargin=0.9 * inch,
            topMargin=0.9 * inch,
            bottomMargin=0.9 * inch,
        ).build(story)
        return buffer.getvalue()


__all__ = ["PdfExporter"]
