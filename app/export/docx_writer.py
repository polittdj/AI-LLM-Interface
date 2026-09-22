"""Word (.docx) renderer, backed by ``python-docx``.

A pure-Python wheel (``py3-none-any``), so it installs without a
compiler on the no-admin workstation this tool targets
(``CLAUDE.md §1``). The import is deferred to render time so the
application still starts on a runtime that does not carry it, and the
failure names the package and the command rather than surfacing an
ImportError.
"""

from __future__ import annotations

import io

from app.export.base import (
    ConversationExport,
    ConversationExporter,
    ExporterUnavailableError,
    visible_turns,
)

_ROLE_LABELS = {"user": "Analyst", "assistant": "Assistant", "system": "System"}


class DocxExporter(ConversationExporter):
    format = "docx"
    media_type = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    def render(self, export: ConversationExport) -> bytes:
        try:
            from docx import Document
            from docx.shared import Pt
        except ImportError as exc:
            raise ExporterUnavailableError(
                "Word export requires the 'python-docx' package, which is "
                "not installed. Install it with: pip install python-docx "
                "— it is a pure-Python wheel and needs no administrator "
                "rights."
            ) from exc

        document = Document()

        document.add_heading(export.title, level=0)

        marking = document.add_paragraph()
        run = marking.add_run(export.classification.upper())
        run.bold = True
        marking.add_run(
            "  —  marking recorded by the tool for this conversation. Apply "
            "your organisation's own CUI marking before release."
        )

        document.add_heading("Provenance", level=1)
        table = document.add_table(rows=0, cols=2)
        table.style = "Light Grid Accent 1"
        for label, value in export.provenance_rows():
            cells = table.add_row().cells
            cells[0].text = label
            cells[1].text = value

        if export.attachments:
            document.add_heading("Documents in scope", level=1)
            files = document.add_table(rows=1, cols=4)
            files.style = "Light Grid Accent 1"
            header = files.rows[0].cells
            for index, name in enumerate(("File", "Type", "Sections", "SHA-256")):
                header[index].text = name
            for attachment in export.attachments:
                cells = files.add_row().cells
                cells[0].text = attachment.filename
                cells[1].text = attachment.kind
                # Never a bare zero. A reader scanning this column must
                # not have to infer that "0" means the model saw nothing
                # of this file.
                cells[2].text = (
                    "0 — NO TEXT EXTRACTED"
                    if attachment.is_empty
                    else str(attachment.section_count)
                )
                cells[3].text = attachment.sha256

        if export.notes:
            document.add_heading("Extraction notes", level=1)
            for note in export.notes:
                document.add_paragraph(note, style="List Bullet")

        document.add_heading("Conversation", level=1)
        for turn in visible_turns(export.turns):
            heading = document.add_paragraph()
            speaker = heading.add_run(
                f"{_ROLE_LABELS.get(turn.role, turn.role.capitalize())}"
            )
            speaker.bold = True
            stamp = heading.add_run(f"   {turn.timestamp}")
            stamp.font.size = Pt(8)
            document.add_paragraph(turn.content)

        buffer = io.BytesIO()
        document.save(buffer)
        return buffer.getvalue()


__all__ = ["DocxExporter"]
