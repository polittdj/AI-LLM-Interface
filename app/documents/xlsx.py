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

Per ``cui-compliance-constraints §2a`` extracted content inherits the
workbook's classification; per §2d this module logs nothing.
"""

from __future__ import annotations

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
                ) = self._render_sheet(
                    sheet,
                    formula_sheet,
                    lambda cells, sheet_name=name: probe.result_types(
                        sheet_name, cells
                    ),
                )
                cached_blank_total += len(cached_blank)

                if diagnosis_lost:
                    warnings.append(
                        f"Sheet {name!r}: the check for formulas with no "
                        f"cached result stopped partway "
                        f"({diagnosis_lost[0]}). Cells after that point are "
                        f"shown as read, and a blank among them may be a "
                        f"formula whose value this tool does not know."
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
                    if distrust:
                        said_by += (
                            f" The workbook declares {distrust}, which says its "
                            f"stored results are not to be relied on, so no "
                            f"empty result in it is read as a calculated blank."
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
            probe.close()

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata={
                "sheet_count": str(len(sections)),
                "sheet_names": ", ".join(sheet_names),
                "formula_values": "cached-only (openpyxl does not evaluate)",
                "formula_cells_cached_blank": str(cached_blank_total),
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
        self,
        sheet: Any,
        formula_sheet: Any = None,
        result_types: Callable[[Iterable[str]], Mapping[str, StoredResult]]
        | None = None,
    ) -> tuple[
        str,
        int,
        bool,
        bool,
        list[str],
        tuple[tuple[float | None, ...], ...],
        list[str],
        list[str],
    ]:
        """Render a worksheet as addressable text.

        Returns ``(text, rows_seen, rows_truncated, columns_lost,
        uncached, numeric, cached_blank, diagnosis_lost)``. ``uncached``
        holds the A1-style coordinates of formula cells with no cached
        result, in reading order; ``cached_blank`` those whose cached
        result is an empty string, which render blank exactly as Excel
        shows them; ``diagnosis_lost`` names the error, if the formula
        pass failed partway.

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
        numeric: list[tuple[float | None, ...]] = []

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
                        provisional[coordinate] = (len(rows), position, formula)
                        text = UNCACHED_FORMULA_MARKER
                cells.append(text)

            if any(cells) or lost_here:
                rows.append((number, cells, lost_here))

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
            cached_blank,
            diagnosis_lost,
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

    def close(self) -> None:
        if self._probe is not None:
            self._probe.close()
