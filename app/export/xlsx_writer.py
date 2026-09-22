"""Excel (.xlsx) renderer, backed by ``openpyxl``.

``openpyxl`` is already a hard dependency — it reads the workbooks this
tool ingests — so this renderer adds nothing to install. The import is
still deferred, for symmetry with the other two and so a broken
installation degrades to one unavailable format rather than a dead
application.

Three sheets rather than one: provenance, documents, conversation. An
analyst pasting a figure into a claim needs the provenance beside it,
and a single sheet mixing metadata with transcript is a sheet nobody
can filter.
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


class XlsxExporter(ConversationExporter):
    format = "xlsx"
    media_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    def render(self, export: ConversationExport) -> bytes:
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Alignment, Font
        except ImportError as exc:  # pragma: no cover - openpyxl is required
            raise ExporterUnavailableError(
                "Excel export requires the 'openpyxl' package, which is "
                "not installed. Install it with: pip install openpyxl."
            ) from exc

        workbook = Workbook()
        bold = Font(bold=True)

        provenance = workbook.active
        provenance.title = "Provenance"
        provenance.append(["Field", "Value"])
        for cell in provenance[1]:
            cell.font = bold
        provenance.append(
            [
                "CUI marking",
                f"{export.classification.upper()} — tool record. Apply your "
                f"organisation's own marking before release.",
            ]
        )
        for label, value in export.provenance_rows():
            provenance.append([label, value])
        provenance.column_dimensions["A"].width = 32
        provenance.column_dimensions["B"].width = 96

        documents = workbook.create_sheet("Documents")
        documents.append(
            ["File", "Type", "Bytes", "Sections", "Text extracted?", "SHA-256"]
        )
        for cell in documents[1]:
            cell.font = bold
        for attachment in export.attachments:
            documents.append(
                [
                    attachment.filename,
                    attachment.kind,
                    attachment.byte_size,
                    attachment.section_count,
                    # Spelled out. A blank or a zero in this column is
                    # the difference between "the model read it" and
                    # "the model did not", and a reader must not have
                    # to infer which.
                    "NO — nothing extracted" if attachment.is_empty else "yes",
                    attachment.sha256,
                ]
            )
        for column, width in zip("ABCDEF", (52, 12, 12, 10, 24, 68), strict=True):
            documents.column_dimensions[column].width = width

        transcript = workbook.create_sheet("Conversation")
        transcript.append(["Speaker", "Timestamp", "Message"])
        for cell in transcript[1]:
            cell.font = bold
        for turn in visible_turns(export.turns):
            transcript.append(
                [
                    _ROLE_LABELS.get(turn.role, turn.role.capitalize()),
                    turn.timestamp,
                    turn.content,
                ]
            )
        transcript.column_dimensions["A"].width = 12
        transcript.column_dimensions["B"].width = 26
        transcript.column_dimensions["C"].width = 140
        for row in transcript.iter_rows(min_row=2, min_col=3, max_col=3):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")

        if export.notes:
            notes = workbook.create_sheet("Extraction notes")
            notes.append(["Note"])
            notes[1][0].font = bold
            for note in export.notes:
                notes.append([note])
            notes.column_dimensions["A"].width = 140

        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()


__all__ = ["XlsxExporter"]
