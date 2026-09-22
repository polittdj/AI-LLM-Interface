"""Values, coordinates and findings for arithmetic reconciliation.

Deliberately free of any spreadsheet library. The engine reasons about
a rectangular grid of numbers and the addresses they came from; where
those numbers were read is the caller's problem. That keeps every rule
in this package testable against a literal grid, and it is why a test
for "the parts do not sum to the total" does not need a workbook.
"""

from __future__ import annotations

from dataclasses import dataclass


def column_letter(index: int) -> str:
    """A1-style column letter for a 0-based position. ``0`` is ``A``.

    **One definition, imported by everything that needs it.** A second
    copy of this in the extractor would be a second surface answering
    the same question, which ``HANDOFF.md §8.1o`` records drifting: a
    citation is only checkable if the letter in the rendered text and
    the letter in a finding are produced by the same arithmetic.
    """
    letters = ""
    number = index + 1
    while number > 0:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


@dataclass(frozen=True, slots=True)
class Grid:
    """A worksheet reduced to the numbers in it, and nothing else.

    ``rows`` is row-major. ``None`` means *that cell held no number* —
    it was blank, it was text, or it was a formula with no cached
    result. The engine never distinguishes those three, and must not:
    a rule that treated an unreadable total as a zero would report the
    sheet as internally consistent when the tool cannot see the figure
    at all. Absence stops a rule; it never satisfies one.

    Row *numbers* are 1-based worksheet rows, so ``rows[0]`` is row 1.
    The caller is responsible for passing every row including the blank
    ones — dropping them shifts every coordinate this package emits,
    and a citation that names the wrong cell is worse than no citation.
    """

    rows: tuple[tuple[float | None, ...], ...]
    sheet: str = ""

    @property
    def height(self) -> int:
        return len(self.rows)

    @property
    def width(self) -> int:
        return max((len(row) for row in self.rows), default=0)

    def value(self, row_index: int, column_index: int) -> float | None:
        """The number at a 0-based position, or ``None``.

        Out-of-range reads return ``None`` rather than raising, because
        real sheets are ragged and a rule asking about a column one row
        does not reach is asking an ordinary question.
        """
        if not 0 <= row_index < len(self.rows):
            return None
        row = self.rows[row_index]
        if not 0 <= column_index < len(row):
            return None
        return row[column_index]

    def coordinate(self, row_index: int, column_index: int) -> str:
        return f"{column_letter(column_index)}{row_index + 1}"


@dataclass(frozen=True, slots=True)
class Finding:
    """One cell whose value disagrees with the sheet's own arithmetic.

    Every field exists so the analyst can check the claim in Excel in
    under a minute. ``stated`` is what the cell says; ``implied`` is
    what the pattern says it should say; ``inputs`` names the cells the
    pattern was computed from. Nothing here is an opinion, and nothing
    here required a model.

    ``support`` and ``tested`` are the evidence that a *pattern* exists
    at all — 47 of 48 rows multiplying correctly is a pattern with one
    exception; 3 of 48 is a coincidence, and the engine must not dress
    the second up as the first. They are carried into the rendered text
    so a reader can weigh the finding rather than trust it.
    """

    kind: str
    sheet: str
    coordinate: str
    stated: float
    implied: float
    inputs: tuple[str, ...]
    explanation: str
    support: int
    tested: int

    @property
    def difference(self) -> float:
        return self.stated - self.implied

    @property
    def relative_difference(self) -> float:
        """Signed, relative to the implied value. ``0.0`` when implied is 0."""
        if self.implied == 0:
            return 0.0
        return self.difference / abs(self.implied)

    @property
    def magnitude(self) -> float:
        """How wrong, in absolute terms. The ranking key."""
        return abs(self.difference)


__all__ = ["Finding", "Grid", "column_letter"]
