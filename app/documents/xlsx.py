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

from itertools import zip_longest
from pathlib import Path
from typing import Any

from app.documents.base import (
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    ExtractorUnavailableError,
    MalformedDocumentError,
)
from app.reconcile import (
    RECONCILIATION_LABEL,
    Grid,
    column_letter,
    reconcile,
    render,
)

_column_letter = column_letter
"""One definition, shared with :mod:`app.reconcile`.

A private copy lived here first. It was correct, and that is exactly
why it was dangerous: the rendered text says ``D2`` and a
reconciliation finding says ``D2``, and two implementations of the same
arithmetic will eventually disagree past column Z — at which point a
finding cites a cell the analyst cannot find. ``HANDOFF.md §8.1o``:
assert the agreement between two surfaces, or do not have two.

``app.reconcile`` carries no third-party imports, so this does not
compromise the deferred ``openpyxl`` import below.
"""

DEFAULT_MAX_ROWS_PER_SHEET: int | None = None
"""Rows rendered per worksheet. ``None`` means every row.

**Operator ruling 2026-09-22: uncapped.** This was 500, which is fewer
rows than a single pricing package, and the analyst met it immediately
on real cost volumes. A cap that a normal working file exceeds is not a
safety margin, it is a defect with a warning attached.

It remains a parameter rather than being deleted, because a caller with
a reason to bound a run should be able to — and because a bound that is
set must still announce itself, which is what the column cap below
failed to do.
"""

DEFAULT_MAX_COLUMNS: int | None = None
"""Columns rendered per row. ``None`` means every column.

**This one was worse than the row cap, and not because of its value.**
It was 64, and unlike the row cap it was applied *silently* —
``row[: self._max_columns]`` with no flag, no warning and nothing on
screen. A cost workbook lays periods across columns, so a five-year
monthly spread runs past 64 before the labels are counted: whole years
of cost data were dropped with the analyst told nothing at all.

Uncapped now, and if a caller sets a bound the drop is reported — but
only when content was actually lost. Trailing blank cells are padding,
not data, and warning about them would teach the analyst to ignore the
warning that matters.
"""


UNCACHED_FORMULA_MARKER = "[=formula, no cached value]"
"""Rendered in a cell's own position when a formula has no cached result.

**A marker in position, not a footnote.** ``openpyxl`` cannot evaluate
formulas; with ``data_only=True`` an uncached formula cell is
indistinguishable from an empty one — both read ``None``. Dropping it
does three things, and each is worse than the last: the value is lost;
the *column* shifts left when the cell is trailing, so a four-column
header sits above a three-column row; and nothing says either happened.

Measured on a four-row cost sheet before this existed: two labour rows
and a total rendered as ``Category | Hours | Rate | Extended`` followed
by ``Sr Engineer | 1200 | 185.5`` — **every extended cost gone, the
TOTAL row reduced to the word TOTAL, and no warning at all.** A model
reading that will take the rate for the extended cost, and this tool's
own chat surface promises the analyst that figures are computed rather
than guessed.

The marker is non-empty, so the trailing-blank trim below keeps it and
the column alignment survives.
"""

FORMULA_COORDINATE_REPORT_LIMIT = 50
"""Uncached-formula coordinates named individually in a warning.

Bounded because a workbook can hold hundreds of thousands of them and a
multi-megabyte warning is not a warning. The *count* is always exact and
always stated; only the enumeration is cut, and the cut says so.
"""


def _require_openpyxl() -> Any:
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ExtractorUnavailableError(
            "Reading .xlsx requires the 'openpyxl' package, which is not "
            "installed in this runtime. Install it with: pip install openpyxl"
        ) from exc
    return openpyxl


def _is_formula(value: object) -> bool:
    """Does this cell, read without ``data_only``, hold a formula?

    A ``str`` beginning ``=`` is the ordinary representation. Anything
    else — including an array-formula object on some ``openpyxl``
    versions — is deliberately *not* treated as one, so the marker is
    never printed over a value that is really there.

    **The asymmetry is chosen.** A false positive prints one marker
    beside a cell that was genuinely blank; a false negative loses a
    proposal's totals in silence. The same reasoning governs
    ``GatewayClient._looks_oversized``.
    """
    return isinstance(value, str) and value.startswith("=")


def _as_number(value: object) -> float | None:
    """The cell as a number, or ``None`` if it is not one.

    **Booleans are excluded, and that is not pedantry.** ``bool`` is a
    subclass of ``int`` in Python, so a column of ``TRUE`` flags would
    arrive as a column of ones — and a column of ones multiplies
    trivially with everything, which is exactly the noise
    ``products.TRIVIAL_OPERAND_LIMIT`` exists to suppress. Letting them
    in would defeat that guard at the source.

    **A number stored as text is deliberately not parsed.** Workbooks do
    carry them, and leaving them out means those cells go unchecked —
    stated plainly here rather than hidden, because the alternative is
    guessing whether ``2024`` in a column is a year, a quantity or a
    part number. Reading a year as an operand would invent arithmetic
    the sheet never performed, and an invented finding costs more than
    a missed one.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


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
        max_rows_per_sheet: int | None = DEFAULT_MAX_ROWS_PER_SHEET,
        max_columns: int | None = DEFAULT_MAX_COLUMNS,
        detect_uncached_formulas: bool = True,
        reconcile_arithmetic: bool = True,
    ) -> None:
        self._max_rows = max_rows_per_sheet
        self._max_columns = max_columns
        self._detect_uncached_formulas = detect_uncached_formulas
        self._reconcile_arithmetic = reconcile_arithmetic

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

        formula_workbook = self._open_formula_pass(openpyxl, path)

        sections: list[DocumentSection] = []
        warnings: list[str] = []

        try:
            sheet_names = list(workbook.sheetnames)

            for name in sheet_names:
                sheet = workbook[name]
                formula_sheet = (
                    formula_workbook[name]
                    if formula_workbook is not None
                    and name in formula_workbook.sheetnames
                    else None
                )
                (
                    rendered,
                    row_count,
                    truncated,
                    columns_lost,
                    uncached,
                    numeric,
                ) = self._render_sheet(sheet, formula_sheet)

                if truncated:
                    warnings.append(
                        f"Sheet {name!r}: only the first {self._max_rows} "
                        f"row(s) were rendered into text."
                    )
                if columns_lost:
                    warnings.append(
                        f"Sheet {name!r}: columns beyond the first "
                        f"{self._max_columns} held data and were NOT "
                        f"rendered into text."
                    )
                if uncached:
                    shown = uncached[:FORMULA_COORDINATE_REPORT_LIMIT]
                    more = len(uncached) - len(shown)
                    tail = f", and {more} more" if more else ""
                    warnings.append(
                        f"Sheet {name!r}: {len(uncached)} formula cell(s) "
                        f"have no cached result, so this tool does not know "
                        f"their values — {', '.join(shown)}{tail}. They are "
                        f"marked in position as "
                        f"{UNCACHED_FORMULA_MARKER}. Open the workbook in "
                        f"Excel and re-save it, then re-upload, to recover "
                        f"them. Totals and extended costs are the cells most "
                        f"often affected."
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

                reconciliation = self._reconcile(numeric, name)
                if reconciliation:
                    sections.append(
                        DocumentSection(
                            label=f"{RECONCILIATION_LABEL} {name}",
                            text=reconciliation,
                        )
                    )
        finally:
            workbook.close()
            if formula_workbook is not None:
                formula_workbook.close()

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

    def _reconcile(
        self, numeric: tuple[tuple[float | None, ...], ...], sheet: str
    ) -> str:
        """Arithmetic the tool performs itself, rendered beside the sheet.

        A section rather than a warning, because warnings reach the
        analyst's screen and the *section text* is what a model reasons
        over — and the point of computing this is that the model should
        explain findings rather than invent them.

        Emitted only when a rule fired. An empty section on every clean
        worksheet would be noise, and :func:`app.reconcile.render`'s own
        header carries the caveat that matters: silence means no rule
        fired, not that the sheet is correct.
        """
        if not self._reconcile_arithmetic:
            return ""
        return render(reconcile(Grid(rows=numeric, sheet=sheet)), sheet=sheet)

    def _open_formula_pass(self, openpyxl: Any, path: Path) -> Any:
        """Open a second, un-evaluated view of the same workbook.

        ``data_only=True`` hands back the cached result of a formula and
        ``None`` when there is no cache — which is the same thing an
        empty cell hands back. The two are only separable by reading the
        file again *without* ``data_only``, where a formula cell holds
        its formula string. There is no cheaper way: the distinction is
        not in the data the first pass returns.

        The cost is a second parse of the same bytes, which is why the
        constructor can switch it off. It is on by default because the
        failure it detects is silent and total, and a caller with a
        reason to skip it is rarer than an analyst who needs their
        totals.

        Returns ``None`` rather than raising if the second open fails.
        The first pass already succeeded, so the extraction is viable;
        losing the *diagnosis* must not cost the analyst the document.
        """
        if not self._detect_uncached_formulas:
            return None
        try:
            return openpyxl.load_workbook(
                filename=str(path), read_only=True, data_only=False
            )
        except Exception:  # noqa: BLE001 - diagnosis is best-effort
            return None

    def _render_sheet(
        self, sheet: Any, formula_sheet: Any = None
    ) -> tuple[str, int, bool, bool, list[str], tuple[tuple[float | None, ...], ...]]:
        """Render a worksheet as addressable text.

        Returns ``(text, rows_seen, rows_truncated, columns_lost,
        uncached)``. ``uncached`` holds the A1-style coordinates of
        formula cells with no cached result, in reading order.

        **Every rendered row carries its true worksheet row number**, so
        a figure in the output can be cited as ``Sheet!D14`` and checked
        in Excel. The number is the enumeration index, not a count of
        rendered lines, because blank rows are skipped: a sheet whose
        data starts at row 10 with three blank rows inside it would
        otherwise have every citation off by a different amount, and a
        wrong cell reference in a forensic document is worse than none.
        Measured: ``iter_rows`` pads leading blank rows, so the index is
        the worksheet row even when the used range starts at ``D10``,
        and position 0 of each tuple is always column A.
        """
        lines: list[str] = []
        rows_seen = 0
        truncated = False
        columns_lost = False
        uncached: list[str] = []
        widest = 0
        numeric: list[tuple[float | None, ...]] = []

        value_rows = sheet.iter_rows(values_only=True)
        formula_rows = (
            formula_sheet.iter_rows(values_only=True)
            if formula_sheet is not None
            else iter(())
        )

        for number, (row, formula_row) in enumerate(
            zip_longest(value_rows, formula_rows, fillvalue=()), start=1
        ):
            if row is None:
                # zip_longest padding past the value sheet's last row.
                # Nothing to render; a formula sheet cannot be longer
                # than the value sheet of the same file, but a defensive
                # skip costs nothing and a crash here costs the upload.
                continue
            rows_seen += 1
            if self._max_rows is not None and len(lines) >= self._max_rows:
                truncated = True
                # The row still enters the numeric grid. A row cut from
                # the *text* for length is still a row of the workbook,
                # and a finding about it names a cell the analyst opens
                # in Excel — mirroring the cut here would silently leave
                # part of a cost volume unchecked.
                numeric.append(tuple(_as_number(value) for value in row))
                continue

            if self._max_columns is not None and len(row) > self._max_columns:
                if any(
                    _cell_to_text(value).strip()
                    for value in row[self._max_columns :]
                ):
                    columns_lost = True

            visible = row[: self._max_columns]
            numeric.append(tuple(_as_number(value) for value in visible))
            cells: list[str] = []
            for position, value in enumerate(visible):
                text = _cell_to_text(value)
                if not text:
                    formula = (
                        formula_row[position]
                        if position < len(formula_row)
                        else None
                    )
                    if _is_formula(formula):
                        coordinate = f"{_column_letter(position)}{number}"
                        uncached.append(coordinate)
                        text = UNCACHED_FORMULA_MARKER
                cells.append(text)

            while cells and not cells[-1]:
                cells.pop()
            if cells:
                widest = max(widest, len(cells))
                lines.append(f"{number}| " + " | ".join(cells))

        if truncated:
            lines.append(
                f"[{rows_seen - self._max_rows} further row(s) of {rows_seen} "
                f"not rendered]"
            )

        if lines and widest:
            # A column guide, laid out exactly like a data row so the
            # positions line up by eye. Without it a reader can count
            # pipes to find column D; with it they can read it off.
            guide = "#| " + " | ".join(
                _column_letter(index) for index in range(widest)
            )
            lines.insert(0, guide)

        return (
            "\n".join(lines),
            rows_seen,
            truncated,
            columns_lost,
            uncached,
            tuple(numeric),
        )
