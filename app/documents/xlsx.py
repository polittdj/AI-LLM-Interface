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

**The same ``None`` also means something else, and until 2026-09-23 this
module could not tell.** A formula that *was* calculated and returned
``""`` — the everyday ``=IF(x="","",...)`` — reads ``None`` too, because
``openpyxl`` collapses an empty stored value to ``None``. Reporting it
as uncached sent an analyst to re-save a workbook in Excel to recover a
value the file already held — and a re-save stores the same blank. The cell's
declared result type separates the two; :mod:`app.documents.xlsx_cache`
reads it, only for cells that need it, and every failure there falls
back to the old report rather than to silence.

All three diagnoses — the uncached formula, the calculated blank and
the stored zero below — ride on the second, formula-only read of the
file (:meth:`XlsxExtractor._open_formula_pass`);
``detect_uncached_formulas=False`` switches all three off, and a
workbook then renders exactly as ``openpyxl`` reads it.

**A stored ``0`` can be the same lie with a number on it.** ``XlsxWriter``
stores ``<v>0</v>`` for every formula it is given no result for, and
declares ``fullCalcOnLoad`` so that Excel computes the real values on
opening — measured, 3.2.9. ``openpyxl`` hands that ``0`` back as an
ordinary integer, so until 2026-09-24 a total nobody had calculated
read as a total of nothing, silently, and a cross-document check would
have compared it. When the workbook itself declares that its results
were never produced (:meth:`WorkbookXmlProbe.never_calculated`), every
formula cell storing ``0`` is marked in position rather than shown as
a figure, withdrawn from the arithmetic checks, and named in one
workbook-level warning. A workbook that declares nothing keeps its
zeros: a blank template's ``=H15*I15`` over empty inputs is a real
``0``, and Excel writes no such flag.

Per ``cui-compliance-constraints §2a`` extracted content inherits the
workbook's classification; per §2d this module logs nothing.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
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
from app.documents.xlsx_cache import StoredResult, WorkbookXmlProbe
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

UNRELIABLE_ZERO_MARKER = "[=formula, stored 0, not to be relied on]"
"""Rendered in a formula cell's position when its stored ``0`` is a placeholder.

Only in a workbook that declares its own results were never produced
(:meth:`WorkbookXmlProbe.never_calculated`): ``XlsxWriter`` stores
``<v>0</v>`` for every formula it did not compute and declares
``fullCalcOnLoad``, measured. In such a file a formula's ``0`` and a
producer's placeholder are the same bytes, and the marker says so
where the figure would have been — a bare ``0`` beside an extended
cost reads as an extended cost of nothing, and a model asked whether
two submissions agree will compare it.

**The zero is withheld from the text and from the arithmetic, not
reported as some other number.** Explicitly supplying ``0`` to
``XlsxWriter`` writes bytes identical to supplying nothing, so a real
zero in such a workbook is marked too; that costs the analyst one
recalculation, where trusting a placeholder costs a finding built on
it. Non-zero stored results in the same workbook are shown as stored —
a producer given a result stores that result.
"""

FORMULA_COORDINATE_REPORT_LIMIT = 50
"""Formula coordinates named individually in a warning.

Bounds the uncached-formula enumeration per sheet, and the stored-zero
enumeration per workbook.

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

    A ``str`` beginning ``=`` is the ordinary representation. An array
    or dynamic-array formula arrives as an ``openpyxl`` ``ArrayFormula``
    whose ``text`` begins ``=`` — measured, openpyxl 3.1.5, read-only
    and not. **It used to be excluded "so the marker is never printed
    over a value that is really there", and that reasoning was wrong:**
    this is only ever asked about a cell whose cached value read empty,
    so there is no value for the marker to cover. The exclusion's only
    effect was that an uncalculated array total rendered blank with no
    warning — found by review, 2026-09-23. Duck-typed on ``text`` so
    this module need not import ``openpyxl`` at load.

    **The asymmetry is chosen.** A false positive prints one marker
    beside a cell that was genuinely blank; a false negative loses a
    proposal's totals in silence. The same reasoning governs
    ``GatewayClient._looks_oversized``.
    """
    if isinstance(value, str):
        return value.startswith("=")
    if getattr(value, "t", None) == "dataTable":
        # openpyxl's DataTableFormula carries no text at all; its class
        # attribute ``t`` is how it says what it is. A data table whose
        # cache was lost — an openpyxl round trip loses it — rendered
        # blank with no warning (review, reproduced).
        return True
    text = getattr(value, "text", None)
    return isinstance(text, str) and text.startswith("=")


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


_ZERO_AS_TIME = datetime.time(0, 0)
_ZERO_AS_DURATION = datetime.timedelta(0)


def _is_stored_zero(value: object) -> bool:
    """Is this cached value the number zero — not ``False``, not ``"0"``?

    ``bool`` is excluded for the reason :func:`_as_number` gives; a
    formula whose result is ``FALSE`` stores ``t="b"`` ``<v>0</v>`` and
    is a boolean, not a placeholder. A text ``"0"`` is a string result
    somebody produced and is not a number this module would check.

    **A serial ``0`` under a date, time or duration style is still the
    number zero**, and ``openpyxl`` hands it back as ``time(0, 0)``
    (any date or time format — a serial below one is a time of day) or
    ``timedelta(0)`` (an elapsed ``[h]:mm`` format). Review measured
    XlsxWriter writing ``<v>0</v>`` under a date format for a finish
    date it was given no result for, rendered ``00:00:00`` with no
    marker — the column a schedule tool meets first. A real
    ``datetime`` never comes from a stored zero.
    """
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return value == 0
    return value == _ZERO_AS_TIME or value == _ZERO_AS_DURATION


_RANGE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?$")


def _column_index(letters: str) -> int:
    """0-based column for A1-style letters; the inverse of ``column_letter``."""
    index = 0
    for letter in letters:
        index = index * 26 + (ord(letter) - ord("A") + 1)
    return index - 1


def _spilled_span(formula: object) -> tuple[int, int, int, int] | None:
    """``(first_row, first_column, last_row, last_column)`` of a range formula.

    An array or data-table formula stores its formula on the anchor cell
    alone and its ``ref`` names the cells it fills. XlsxWriter writes a
    plain ``<v>0</v>`` — no ``<f>`` — into every other cell of the range
    (``worksheet.py``, ``_write_array_formula``: ``_write_number(row,
    col, 0)``), so those cells look like literal zeros to the formula
    pass and were rendered as figures while the anchor was marked
    (review, 2026-09-24). Rows are 1-based and columns 0-based, as the
    renderer counts them. ``None`` for a single cell or no ``ref``.
    """
    ref = getattr(formula, "ref", None)
    if not isinstance(ref, str):
        return None
    match = _RANGE.match(ref.strip().upper())
    if match is None or match.group(3) is None:
        return None
    first_row, last_row = int(match.group(2)), int(match.group(4))
    first_column, last_column = _column_index(match.group(1)), _column_index(match.group(3))
    if last_row < first_row or last_column < first_column or first_row < 1:
        return None
    return first_row, first_column, last_row, last_column


def _declaration(reason: str) -> tuple[str, str]:
    """``(what the workbook did, what that means)`` for a warning sentence.

    One phrasing for the three warnings that cite
    :meth:`WorkbookXmlProbe.never_calculated`, so they cannot drift
    (``§8.1o``). A second ``calcPr`` is a schema violation that makes
    the flags undecidable, not a statement the workbook makes — review
    found one warning saying it *declares* the duplication.
    """
    if reason == "more than one calcPr":
        return (
            "carries more than one calcPr",
            "so which calculation flags apply cannot be decided and its "
            "stored formula results are not relied on",
        )
    return (
        f"declares {reason}",
        "which says its stored formula results are not to be relied on",
    )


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
        probe = _LazyProbe(path)

        sections: list[DocumentSection] = []
        warnings: list[str] = []
        cached_blank_total = 0
        worksheets_read = 0
        unreliable_zeros: list[tuple[str, list[str]]] = []

        try:
            sheet_names = list(workbook.sheetnames)

            for name in sheet_names:
                sheet = workbook[name]
                if not hasattr(sheet, "iter_rows"):
                    # A chart sheet: a chart, and no cells. It used to
                    # raise AttributeError here and lose the whole
                    # workbook — a 500 on upload (review, 2026-09-23).
                    warnings.append(
                        f"Sheet {name!r} is a chart sheet. It holds no cell "
                        f"data, so nothing was read from it; the figures it "
                        f"charts, if any, are on the sheets it draws from."
                    )
                    continue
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
                    cached_blank,
                    diagnosis_lost,
                    unreliable,
                ) = self._render_sheet(
                    sheet,
                    formula_sheet,
                    lambda cells, sheet_name=name: probe.result_types(
                        sheet_name, cells
                    ),
                    probe.never_calculated,
                )
                cached_blank_total += len(cached_blank)
                if unreliable:
                    unreliable_zeros.append((name, unreliable))

                if diagnosis_lost:
                    # The same stop also ends the stored-zero check, and
                    # in a workbook that declares its results were never
                    # produced a 0 past that point is shown as a figure
                    # nothing can now doubt (review, 2026-09-24).
                    reason = probe.never_calculated()
                    also_zeros = ""
                    if reason:
                        did, means = _declaration(reason)
                        also_zeros = (
                            f" The workbook {did}, {means}; a 0 among them "
                            f"may be a formula nobody calculated, shown as a "
                            f"figure and used by the arithmetic checks "
                            f"because the check that would have marked it "
                            f"stopped."
                        )
                    warnings.append(
                        f"Sheet {name!r}: the check for formulas with no "
                        f"cached result stopped partway "
                        f"({diagnosis_lost[0]}). Cells after that point are "
                        f"shown as read, and a blank among them may be a "
                        f"formula whose value this tool does not know."
                        f"{also_zeros}"
                    )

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
                    producer = probe.producer()
                    said_by = (
                        f" The workbook's own properties name the application "
                        f"that wrote it as {producer!r}."
                        if producer
                        else ""
                    )
                    distrust = probe.calculation_distrust()
                    if distrust and probe.never_calculated():
                        did, means = _declaration(distrust)
                        said_by += (
                            f" The workbook {did}, {means}, so no empty "
                            f"result in it is read as a calculated blank."
                        )
                    elif distrust:
                        # forceFullCalc, manual mode, an interrupted
                        # calculation: grounds to withhold the blank
                        # reading, not a verdict on the stored numbers —
                        # which the stored-zero rule shows as figures, and
                        # one document must not say both (review).
                        said_by += (
                            f" The workbook declares {distrust}, so no empty "
                            f"result in it is read as a calculated blank."
                        )
                    warnings.append(
                        f"Sheet {name!r}: {len(uncached)} formula cell(s) "
                        f"have no cached result, so this tool does not know "
                        f"their values — {', '.join(shown)}{tail}. They are "
                        f"marked in position as "
                        f"{UNCACHED_FORMULA_MARKER}. A formula the file "
                        f"stores as a calculated blank — a text result that "
                        f"is empty — is read as blank and is not listed "
                        f"here.{said_by} Open a "
                        f"copy of the workbook in Excel, press Ctrl+Alt+F9 "
                        f"to force a full recalculation, re-save it, then "
                        f"re-upload, to recover them. Totals and extended "
                        f"costs are the cells most often affected."
                    )
                if not rendered.strip() and row_count and not cached_blank:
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
                worksheets_read += 1

                reconciliation = self._reconcile(numeric, name)
                if reconciliation:
                    sections.append(
                        DocumentSection(
                            label=f"{RECONCILIATION_LABEL} {name}",
                            text=reconciliation,
                        )
                    )

            if unreliable_zeros:
                # One warning for the workbook, after every sheet: the
                # declaration that withdraws these zeros is the
                # workbook's, not any sheet's, and the operator loads
                # ten files at a time — one line per sheet per file
                # would bury the line that matters.
                warnings.append(self._unreliable_zero_warning(unreliable_zeros, probe))
        finally:
            workbook.close()
            if formula_workbook is not None:
                formula_workbook.close()
            probe.close()

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata={
                # Worksheets read, not sections: a reconciliation section
                # sits beside its sheet, and counting it reported a
                # one-sheet workbook as two (found by a reader, 2026-09-24).
                # A chart sheet holds no cells, is not read, and is not
                # counted; it is still listed in sheet_names.
                "sheet_count": str(worksheets_read),
                "sheet_names": ", ".join(sheet_names),
                "formula_values": "cached-only (openpyxl does not evaluate)",
                "formula_cells_cached_blank": str(cached_blank_total),
                "formula_cells_zero_unreliable": str(
                    sum(len(coordinates) for _name, coordinates in unreliable_zeros)
                ),
            },
            warnings=tuple(warnings),
        )

    def _unreliable_zero_warning(
        self, by_sheet: list[tuple[str, list[str]]], probe: _LazyProbe
    ) -> str:
        """The one workbook-level line naming every stored zero withdrawn.

        ``by_sheet`` is ``(sheet name, coordinates)`` in workbook order,
        only for sheets where something was marked. The enumeration is
        cut at :data:`FORMULA_COORDINATE_REPORT_LIMIT` across the whole
        workbook and the cut says so; the count is always exact.
        """
        total = sum(len(coordinates) for _name, coordinates in by_sheet)
        shown: list[str] = []
        listed = 0
        for name, coordinates in by_sheet:
            room = FORMULA_COORDINATE_REPORT_LIMIT - listed
            if room <= 0:
                break
            take = coordinates[:room]
            listed += len(take)
            shown.append(f"Sheet {name!r}: {', '.join(take)}")
        more = total - listed
        tail = f", and {more} more" if more else ""

        reason = probe.never_calculated()
        declares = ""
        if reason:
            did, means = _declaration(reason)
            declares = f" The workbook {did}, {means}."
        producer = probe.producer()
        said_by = (
            f" The workbook's own properties name the application that "
            f"wrote it as {producer!r}."
            if producer
            else ""
        )
        return (
            f"Workbook: {total} formula cell(s) store a result of 0 — "
            f"{'; '.join(shown)}{tail}.{declares} A producer that has not "
            f"calculated a formula stores 0 in its place — XlsxWriter, "
            f"Apache POI and LibreOffice were each measured doing so — so "
            f"this tool does not read those zeros as values: each is marked in "
            f"position as {UNRELIABLE_ZERO_MARKER} and left out of the "
            f"arithmetic checks. Formula cells storing any other figure are "
            f"shown as stored.{said_by} Open a copy of the workbook in "
            f"Excel, press Ctrl+Alt+F9 to force a full recalculation, "
            f"re-save it, then re-upload, to recover them."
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
        self,
        sheet: Any,
        formula_sheet: Any = None,
        result_types: Callable[[Iterable[str]], Mapping[str, StoredResult]]
        | None = None,
        never_calculated: Callable[[], str | None] | None = None,
    ) -> tuple[
        str,
        int,
        bool,
        bool,
        list[str],
        tuple[tuple[float | None, ...], ...],
        list[str],
        list[str],
        list[str],
    ]:
        """Render a worksheet as addressable text.

        Returns ``(text, rows_seen, rows_truncated, columns_lost,
        uncached, numeric, cached_blank, diagnosis_lost,
        unreliable_zeros)``. ``uncached`` holds the A1-style coordinates
        of formula cells with no cached result, in reading order;
        ``cached_blank`` those whose cached result is an empty string,
        which render blank exactly as Excel shows them;
        ``diagnosis_lost`` names the error, if the formula pass failed
        partway; ``unreliable_zeros`` the formula cells whose stored
        ``0`` was withdrawn because ``never_calculated()`` — asked once,
        and only if there is such a cell — said the workbook declares
        its results were never produced.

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

        **Rows are held as cells and joined only at the end.** A formula
        that read as empty is marked provisionally, and whether it is a
        hole or a calculated blank is settled afterwards, in one probe
        of the sheet's XML for every such cell at once
        (:mod:`app.documents.xlsx_cache`). Settling it cell by cell as
        the rows arrive would re-read the sheet once per cell.
        """
        rows: list[tuple[int, list[str], bool]] = []
        provisional: dict[str, tuple[int, int, object]] = {}
        diagnosis_lost: list[str] = []
        rows_seen = 0
        truncated = False
        numeric: list[list[float | None]] = []
        zero_candidates: list[tuple[int, int, int, str]] = []
        spans: list[tuple[int, int, int, int]] = []

        _trust_no_dimension(sheet)
        value_rows = sheet.iter_rows(values_only=True)
        formula_rows: Iterator[tuple[object, ...]] = iter(())
        if formula_sheet is not None:
            _trust_no_dimension(formula_sheet)
            formula_rows = _until_it_fails(
                formula_sheet.iter_rows(values_only=True), diagnosis_lost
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
            lost_here = (
                self._max_columns is not None
                and len(row) > self._max_columns
                and any(
                    _cell_to_text(value).strip()
                    for value in row[self._max_columns :]
                )
            )

            visible = row[: self._max_columns]
            # Every row enters the numeric grid, including rows the row
            # cap below cuts from the *text*: a row cut for length is
            # still a row of the workbook, and a finding about it names a
            # cell the analyst opens in Excel — mirroring the cut here
            # would silently leave part of a cost volume unchecked.
            numeric.append([_as_number(value) for value in visible])
            cells: list[str] = []
            zero_here: list[tuple[int, str]] = []
            if spans:
                spans = [span for span in spans if span[2] >= number]
            for position, value in enumerate(visible):
                text = _cell_to_text(value)
                if not text or _is_stored_zero(value):
                    formula = (
                        formula_row[position]
                        if position < len(formula_row)
                        else None
                    )
                    if _is_formula(formula):
                        coordinate = f"{_column_letter(position)}{number}"
                        span = _spilled_span(formula)
                        if span is not None:
                            spans.append(span)
                        if not text:
                            provisional[coordinate] = (len(rows), position, formula)
                            text = UNCACHED_FORMULA_MARKER
                        else:
                            zero_here.append((position, coordinate))
                    elif text and any(
                        first_row <= number <= last_row
                        and first_column <= position <= last_column
                        for first_row, first_column, last_row, last_column in spans
                    ):
                        # A stored zero inside a range formula's spill:
                        # no <f> of its own, filled by the anchor's.
                        zero_here.append((position, f"{_column_letter(position)}{number}"))
                cells.append(text)

            if any(cells) or lost_here:
                rows.append((number, cells, lost_here))
                # A stored zero renders as "0", which is non-empty, so a
                # row holding one is always appended and is rows[-1].
                for position, coordinate in zero_here:
                    zero_candidates.append(
                        (len(rows) - 1, len(numeric) - 1, position, coordinate)
                    )

        cached_blank: list[str] = []
        if provisional and result_types is not None:
            try:
                declared = result_types(list(provisional))
            except Exception:  # noqa: BLE001 - diagnosis is best-effort
                declared = {}
            for coordinate, stored in declared.items():
                if coordinate not in provisional or not stored.is_calculated_blank:
                    continue
                index, position, formula = provisional[coordinate]
                # Two independent readings of the file must agree on the
                # formula before either is believed about the value —
                # the guard against every way the probe and openpyxl can
                # disagree about which cell is which (xlsx_cache).
                if not stored.agrees_with(formula):
                    continue
                del provisional[coordinate]
                rows[index][1][position] = ""
                cached_blank.append(coordinate)

        # A stored zero is doubted only on the workbook's own word, asked
        # once per sheet and only when a formula cell stored one: a
        # workbook whose formulas all carry non-zero results never opens
        # the probe for this. Withdrawn from the text and from the grid
        # together — the model must not see a figure the arithmetic was
        # told not to use (§8.1o: two surfaces answering one question).
        marked_zeros: list[tuple[int, str]] = []
        if zero_candidates and never_calculated is not None:
            try:
                reason = never_calculated()
            except Exception:  # noqa: BLE001 - diagnosis is best-effort
                reason = None
            if reason:
                for index, grid_row, position, coordinate in zero_candidates:
                    numeric[grid_row][position] = None
                    rows[index][1][position] = UNRELIABLE_ZERO_MARKER
                    marked_zeros.append((index, coordinate))

        # The row cap applies to rows as they finally render. Applied
        # during the read, as it once was, it counted a row whose only
        # content was a provisional marker the probe then cleared — so
        # the text held fewer rows than the warning said it did, found
        # by review, 2026-09-23.
        lines: list[str] = []
        widest = 0
        columns_lost = False
        rendered: set[int] = set()
        for number, cells, lost_here in rows:
            while cells and not cells[-1]:
                cells.pop()
            capped = self._max_rows is not None and len(lines) >= self._max_rows
            if not capped:
                # Before the cap, as it always was — including a row whose
                # only data lies past the column cap and so renders
                # nothing. Review found the first draft of this loop
                # skipping those rows before looking, and the warning
                # for exactly that loss going silent.
                columns_lost = columns_lost or lost_here
            if not cells:
                continue
            if capped:
                truncated = True
                continue
            rendered.add(number)
            widest = max(widest, len(cells))
            lines.append(f"{number}| " + " | ".join(cells))

        # Reading order, which is the order the cells were marked in —
        # restricted to rows that rendered, so the warning's count and the
        # markers on screen stay one fact (§8.1o), as they were before the
        # cap moved here. The truncation note already says rows were cut.
        uncached = [
            coordinate
            for coordinate, (index, _position, _formula) in provisional.items()
            if rows[index][0] in rendered
        ]
        unreliable_zeros = [
            coordinate for index, coordinate in marked_zeros if rows[index][0] in rendered
        ]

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
            tuple(tuple(row) for row in numeric),
            cached_blank,
            diagnosis_lost,
            unreliable_zeros,
        )


def _trust_no_dimension(sheet: Any) -> None:
    """Make a read-only sheet read every row, not the rows it declares.

    ``openpyxl`` in read-only mode bounds iteration by the sheet's
    ``<dimension>`` element. excelize (Go) writes ``<dimension
    ref="A1"/>`` whatever the sheet holds, so every cell but A1 was
    dropped **with no warning** — found by the producer survey,
    reproduced on ``main`` and on this change alike. ``reset_dimensions``
    is openpyxl's documented remedy; rows then arrive ragged rather than
    padded, which the renderer and ``app.reconcile.Grid`` both accept.
    """
    reset = getattr(sheet, "reset_dimensions", None)
    if callable(reset):
        reset()


def _until_it_fails(
    rows: Iterable[tuple[object, ...]], failed: list[str]
) -> Iterator[tuple[object, ...]]:
    """Yield the formula pass's rows until it raises, then stop and say why.

    The formula pass is a diagnosis. ``_open_formula_pass`` already
    refuses to let a failed *open* cost the analyst the document; this
    extends that to a failure *during* the read — review reproduced one
    in openpyxl's shared-formula translator, which took the whole
    workbook down with it.
    """
    try:
        yield from rows
    except Exception as exc:  # noqa: BLE001 - diagnosis is best-effort
        failed.append(type(exc).__name__)


class _LazyProbe:
    """A :class:`WorkbookXmlProbe` opened on first use, and never fatally.

    Most workbooks never need it: it is consulted only when a formula
    cell read as empty. When it cannot open — a workbook ``openpyxl``
    read but the standard library's zip reader will not — it answers
    "nothing known", which leaves every such cell reported as uncached,
    the behaviour this module had before the probe existed.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._probe: WorkbookXmlProbe | None = None
        self._failed = False

    def _open(self) -> WorkbookXmlProbe | None:
        if self._probe is None and not self._failed:
            try:
                self._probe = WorkbookXmlProbe(self._path)
            except Exception:  # noqa: BLE001 - diagnosis is best-effort
                self._failed = True
        return self._probe

    def result_types(
        self, sheet: str, cells: Iterable[str]
    ) -> Mapping[str, StoredResult]:
        probe = self._open()
        return probe.result_types(sheet, cells) if probe is not None else {}

    def producer(self) -> str | None:
        probe = self._open()
        if probe is None:
            return None
        try:
            return probe.producer()
        except Exception:  # noqa: BLE001 - diagnosis is best-effort
            return None

    def calculation_distrust(self) -> str | None:
        probe = self._open()
        if probe is None:
            return None
        try:
            return probe.calculation_distrust()
        except Exception:  # noqa: BLE001 - diagnosis is best-effort
            return None

    def never_calculated(self) -> str | None:
        """``None`` when the probe cannot open: a stored zero is then shown as stored.

        That is the direction the extractor had before this question
        existed, and the only one available — without the workbook's
        own declaration there is nothing to doubt a number on.
        """
        probe = self._open()
        if probe is None:
            return None
        try:
            return probe.never_calculated()
        except Exception:  # noqa: BLE001 - diagnosis is best-effort
            return None

    def close(self) -> None:
        if self._probe is not None:
            self._probe.close()
