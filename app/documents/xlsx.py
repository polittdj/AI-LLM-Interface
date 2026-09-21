"""Microsoft Excel workbook reader.

Backed by ``openpyxl``, which is pure Python and installs from a wheel
with no compiler — a requirement on the no-local-admin workstation this
tool targets (``CLAUDE.md §1``). The import is deferred to extraction
time so this package stays importable on a runtime where the optional
reader is absent, matching the posture of :mod:`app.parsers`.

One gotcha shapes the whole module. ``openpyxl`` cannot evaluate
formulas; with ``data_only=True`` it returns the *cached* result Excel
last wrote. A workbook generated programmatically and never opened in
Excel has no cache, so every formula cell reads as blank. That failure
is silent and looks exactly like an empty spreadsheet, so this extractor
detects it and says so in a warning rather than handing a model a sheet
of blanks to draw conclusions from.

Per ``cui-compliance-constraints §2a`` extracted content inherits the
workbook's classification; per §2d this module logs nothing.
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

DEFAULT_MAX_ROWS_PER_SHEET = 500
DEFAULT_MAX_COLUMNS = 64


def _require_openpyxl() -> Any:
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ExtractorUnavailableError(
            "Reading .xlsx requires the 'openpyxl' package, which is not "
            "installed in this runtime. Install it with: pip install openpyxl"
        ) from exc
    return openpyxl


def _cell_to_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


class XlsxExtractor(DocumentExtractor):
    """Reads an ``.xlsx`` / ``.xlsm`` workbook into one section per sheet."""

    extensions = (".xlsx", ".xlsm")
    kind = "xlsx"

    def __init__(
        self,
        max_rows_per_sheet: int = DEFAULT_MAX_ROWS_PER_SHEET,
        max_columns: int = DEFAULT_MAX_COLUMNS,
    ) -> None:
        self._max_rows = max_rows_per_sheet
        self._max_columns = max_columns

    def extract(self, path: Path) -> ExtractedDocument:
        openpyxl = _require_openpyxl()

        try:
            workbook = openpyxl.load_workbook(
                filename=str(path), read_only=True, data_only=True
            )
        except Exception as exc:
            raise MalformedDocumentError(
                f"{path.name} could not be opened as an Excel workbook: "
                f"{type(exc).__name__}."
            ) from exc

        sections: list[DocumentSection] = []
        warnings: list[str] = []

        try:
            sheet_names = list(workbook.sheetnames)

            for name in sheet_names:
                sheet = workbook[name]
                rendered, row_count, truncated = self._render_sheet(sheet)

                if truncated:
                    warnings.append(
                        f"Sheet {name!r}: only the first {self._max_rows} "
                        f"row(s) were rendered into text."
                    )
                if not rendered.strip() and row_count:
                    warnings.append(
                        f"Sheet {name!r} reports {row_count} row(s) but every "
                        f"cell read as blank. This usually means the sheet is "
                        f"formula-driven and the workbook has no cached "
                        f"results — open and re-save it in Excel, then "
                        f"re-upload."
                    )

                sections.append(
                    DocumentSection(
                        label=f"Worksheet {name}",
                        text=rendered,
                        row_count=row_count,
                    )
                )
        finally:
            workbook.close()

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata={
                "sheet_count": str(len(sections)),
                "sheet_names": ", ".join(sheet_names),
                "formula_values": "cached-only (openpyxl does not evaluate)",
            },
            warnings=tuple(warnings),
        )

    def _render_sheet(self, sheet: Any) -> tuple[str, int, bool]:
        """Render a worksheet. Returns (text, rows_seen, was_truncated)."""
        lines: list[str] = []
        rows_seen = 0
        truncated = False

        for row in sheet.iter_rows(values_only=True):
            rows_seen += 1
            if len(lines) >= self._max_rows:
                truncated = True
                continue
            cells = [_cell_to_text(value) for value in row[: self._max_columns]]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                lines.append(" | ".join(cells))

        if truncated:
            lines.append(
                f"[{rows_seen - self._max_rows} further row(s) of {rows_seen} "
                f"not rendered]"
            )

        return "\n".join(lines), rows_seen, truncated


__all__ = ["DEFAULT_MAX_ROWS_PER_SHEET", "XlsxExtractor"]
