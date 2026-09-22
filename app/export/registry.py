"""Format token to renderer. Fails closed on an unknown format."""

from __future__ import annotations

from app.export.base import ConversationExport, ConversationExporter, ExportError
from app.export.docx_writer import DocxExporter
from app.export.pdf_writer import PdfExporter
from app.export.xlsx_writer import XlsxExporter

_EXPORTERS: dict[str, ConversationExporter] = {
    exporter.format: exporter
    for exporter in (DocxExporter(), XlsxExporter(), PdfExporter())
}

SUPPORTED_FORMATS: tuple[str, ...] = tuple(sorted(_EXPORTERS))


def exporter_for(fmt: str) -> ConversationExporter:
    """Return the renderer for ``fmt``, or raise.

    Fails closed rather than defaulting to a format the caller did not
    ask for: an analyst who typed ``doc`` and silently received a PDF
    has been given the wrong artifact for their claim file.
    """
    exporter = _EXPORTERS.get(fmt.lower().lstrip("."))
    if exporter is None:
        raise ExportError(
            f"No exporter for format {fmt!r}. Supported: "
            f"{', '.join(SUPPORTED_FORMATS)}."
        )
    return exporter


def render_export(fmt: str, export: ConversationExport) -> tuple[bytes, str]:
    """Render and return ``(payload, media_type)``."""
    exporter = exporter_for(fmt)
    return exporter.render(export), exporter.media_type


__all__ = ["SUPPORTED_FORMATS", "exporter_for", "render_export"]
