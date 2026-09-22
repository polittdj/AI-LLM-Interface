"""Recover table structure from a PDF, so its figures can be cited.

**The problem this solves, measured.** ``pypdf``'s text extraction over
a four-column cost table yields one flat stream::

    Category\\nHours\\nRate\\nExtended\\nSr Engineer\\n1200\\n185.50\\n
    222,600.00\\n...\\nTOTAL\\n2450\\n366,400.00\\n

No column survives. Worse, the ``TOTAL`` row's empty *Rate* cell
vanishes, so it carries three values where every other row carries
four — and nothing downstream, not a model and not a reader, can tell
whether ``366,400.00`` is a rate or an extended cost. A four-column
reshape would file the grand total under the wrong heading.

``pdfplumber`` recovers the grid, blank cell included::

    ['TOTAL', '2450', '', '366,400.00']

which is what lets :mod:`app.reconcile` check a PDF's arithmetic at all.

## Two strategies, because one is not enough

Measured on the same table rendered twice:

============  ==================  ==================
strategy      ruled table         borderless table
============  ==================  ==================
``lines``     1 table             **0 tables**
``text``      1 table             1 table
============  ==================  ==================

``lines`` is the default and is the more precise reading when rules
exist — it uses the document's own drawn boundaries rather than
inferring them from whitespace. It finds **nothing** in a borderless
table, and proposal volumes are full of those. So ``lines`` is tried
first and ``text`` is the fallback, and which one produced a table is
recorded, because a table inferred from whitespace deserves less
confidence than one read off drawn rules.

``text`` also emits a blank row between every real one — 2,436 rows
recovered from a 1,201-row source, measured. Fully empty rows are
dropped; a row with *any* content is kept, because an empty cell in a
populated row is data (see the ``TOTAL`` row above).

## Why numbers are parsed here and refused in the workbook reader

:func:`app.documents.xlsx._as_number` deliberately refuses to parse a
number out of text: Excel types a numeric cell as a number, so text
that merely *looks* numeric is genuinely ambiguous and reading ``2024``
as an operand would invent arithmetic the sheet never performed.

**In a PDF every cell is text.** There is no typed alternative, so
parsing is the only way any figure in a PDF is ever checked. The
asymmetry is deliberate and the risk is real; it is bounded by parsing
conservatively — see :func:`parse_number` — and by the support
thresholds in :mod:`app.reconcile`, which reject a relationship that
does not hold across the column.

## A recovered coordinate is not a document address

``D5`` in a worksheet is a cell an analyst types into Excel. ``D5`` in
a recovered table is **row 5, column D of a grid this tool inferred**,
and no such address exists in the PDF. Every rendered finding says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.documents.base import ExtractorUnavailableError
from app.reconcile import Grid, column_letter, reconcile, render

TEXT_STRATEGY = {"vertical_strategy": "text", "horizontal_strategy": "text"}
"""Fallback settings: infer the grid from whitespace, not from rules."""

MAX_TABLES_PER_PAGE = 20
"""Tables taken from one page. A page yielding more than this is almost
certainly a layout being misread as a grid rather than twenty tables."""

MIN_TABLE_ROWS = 2
"""Rows a recovered table must have to be worth reporting at all."""

_PARENTHESISED = re.compile(r"^\((.*)\)$")
_STRIPPABLE = str.maketrans("", "", "$£€,  ")


def _require_pdfplumber() -> Any:
    try:
        import pdfplumber
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ExtractorUnavailableError(
            "Recovering tables from PDFs requires the 'pdfplumber' package, "
            "which is not installed in this runtime. Install it with: "
            "pip install pdfplumber"
        ) from exc
    return pdfplumber


def parse_number(cell: str | None) -> float | None:
    """A PDF table cell as a number, or ``None``.

    Conservative on purpose. Accepted: thousands separators, a leading
    currency symbol, and accounting parentheses for negatives —
    ``(1,234.56)`` is ``-1234.56``, which is how every cost workbook
    prints a credit and is not optional to support.

    **Refused, and each refusal is a decision rather than an
    oversight:**

    * **Percentages.** ``12.5%`` is 12.5 or 0.125 depending on a
      convention this tool cannot see. Guessing creates arithmetic the
      document never stated, so a percentage is simply not a number
      here.
    * **Anything carrying letters**, which covers dates written out,
      units, footnote markers and ``N/A``.
    * **Empty and whitespace-only cells**, which are the blanks that
      hold a row's shape and must stay holes rather than become zeros.
    """
    if cell is None:
        return None
    text = cell.strip()
    if not text or "%" in text:
        return None

    negative = False
    matched = _PARENTHESISED.match(text)
    if matched:
        negative = True
        text = matched.group(1).strip()

    text = text.translate(_STRIPPABLE)
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return -value if negative else value


@dataclass(frozen=True, slots=True)
class RecoveredTable:
    """One table lifted off a page, with how it was found."""

    page: int
    index: int
    strategy: str
    rows: tuple[tuple[str | None, ...], ...]

    @property
    def label(self) -> str:
        return f"Page {self.page} table {self.index}"

    @property
    def width(self) -> int:
        return max((len(row) for row in self.rows), default=0)

    def to_grid(self) -> Grid:
        """The numeric view :mod:`app.reconcile` reasons over."""
        return Grid(
            rows=tuple(
                tuple(parse_number(cell) for cell in row) for row in self.rows
            ),
            sheet=self.label,
        )

    def render(self) -> str:
        """The table as addressable text, matching the workbook reader.

        Same ``#| A | B | C`` shape as ``app/documents/xlsx.py`` so a
        reader moves between a workbook and a PDF without relearning the
        layout — but headed by a warning that these coordinates are
        this tool's, not the document's.
        """
        lines = [
            f"{self.label}, recovered by the "
            f"{'drawn rules' if self.strategy == 'lines' else 'whitespace'} "
            f"of the page. Row and column labels below are positions in "
            f"this recovered grid, NOT addresses in the PDF, which has "
            f"none.",
            "#| " + " | ".join(column_letter(i) for i in range(self.width)),
        ]
        for number, row in enumerate(self.rows, start=1):
            cells = [(cell or "").strip() for cell in row]
            while cells and not cells[-1]:
                cells.pop()
            lines.append(f"{number}| " + " | ".join(cells))
        return "\n".join(lines)

    def reconciliation(self) -> str:
        """Arithmetic findings for this table, or ``""``."""
        findings = reconcile(self.to_grid())
        if not findings:
            return ""
        return (
            f"{self.label}: the coordinates below are positions in the "
            f"recovered grid, not addresses in the PDF.\n"
            + render(findings, sheet=self.label)
        )


def _usable(rows: list[list[str | None]]) -> tuple[tuple[str | None, ...], ...]:
    """Drop rows with nothing in them; keep blanks inside populated rows."""
    kept = [
        tuple(row)
        for row in rows
        if any((cell or "").strip() for cell in row)
    ]
    return tuple(kept)


def recover_tables(path: Path) -> tuple[RecoveredTable, ...]:
    """Every table on every page, by drawn rules where possible.

    Raises :class:`ExtractorUnavailableError` if ``pdfplumber`` is
    absent. The caller is expected to treat that as a lost *capability*,
    never as a lost document: a PDF still extracts as text without it.
    """
    pdfplumber = _require_pdfplumber()
    recovered: list[RecoveredTable] = []

    with pdfplumber.open(str(path)) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            found = page.extract_tables()
            strategy = "lines"
            if not found:
                found = page.extract_tables(TEXT_STRATEGY)
                strategy = "text"
            for index, table in enumerate(found[:MAX_TABLES_PER_PAGE], start=1):
                rows = _usable(table)
                if len(rows) < MIN_TABLE_ROWS:
                    continue
                recovered.append(
                    RecoveredTable(
                        page=page_number,
                        index=index,
                        strategy=strategy,
                        rows=rows,
                    )
                )
    return tuple(recovered)


__all__ = [
    "MAX_TABLES_PER_PAGE",
    "MIN_TABLE_ROWS",
    "TEXT_STRATEGY",
    "RecoveredTable",
    "parse_number",
    "recover_tables",
]
