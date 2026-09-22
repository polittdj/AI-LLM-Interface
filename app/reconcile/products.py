"""Rows where two columns multiply into a third — except this one.

This is the check that answers *hours times rate does not equal the
extended cost*, which is the commonest internal disconnect in a priced
proposal and the one an analyst most wants found.

**It never asks what a column means.** Contractor headers are a swamp —
``Rate``, ``Hourly Rate``, ``Burdened Rate``, ``FPR``, or blank with the
figure merged into a cell above — and a detector that guesses which
column is the rate will sooner or later guess wrong and then produce
confidently incorrect arithmetic, which is precisely the failure this
whole layer exists to prevent. So the pattern is *discovered from the
sheet's own numbers*: if column D is column B times column C in forty-
seven of forty-eight rows, that is what the sheet does, whatever the
headers say, and the forty-eighth row is the finding.

## Why the guards are not optional

**Trivial operands are excluded.** ``x * 1 == x`` and ``x * 0 == 0``
hold in every sheet ever written, so a column of ones would "establish"
a relationship with every other column and bury the real findings.
Operands whose absolute value is at most :data:`TRIVIAL_OPERAND_LIMIT`
do not vote.

**Coincidence is bounded by support, not by hope.** With twenty numeric
columns there are over three thousand candidate triples, and some will
multiply correctly by accident. A triple must hold in at least
:data:`MIN_SUPPORTING_ROWS` rows *and* in at least
:data:`MIN_SUPPORT_FRACTION` of the rows where all three cells carry
non-trivial numbers. A relationship holding in half a sheet is not a
pattern; it is noise with a hypothesis attached.

**Discovery is sampled, verification is not.** Candidate triples are
proposed from the first :data:`DISCOVERY_SAMPLE_ROWS` usable rows, then
checked against every row in the sheet. Proposing from a sample keeps
the pairwise search bounded; verifying against everything is what makes
the finding true.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass

from app.reconcile.model import Finding, Grid
from app.reconcile.tolerance import (
    DISCOVERY_ABSOLUTE_TOLERANCE,
    DISCOVERY_RELATIVE_TOLERANCE,
    discovered,
    reportable,
)

TRIVIAL_OPERAND_LIMIT = 1.0
"""Operands at or below this magnitude neither establish nor break a
pattern. ``1`` and ``0`` multiply trivially; so, in practice, do the
percentages a sheet carries beside them."""

DISCOVERY_SAMPLE_ROWS = 40
"""Usable rows examined when proposing candidate triples."""

MIN_SUPPORTING_ROWS = 3
"""Rows a triple must hold in before it is a pattern at all.

Two points define a line and one row defines nothing. Three is the
smallest number at which "it happened to work" stops being the leading
explanation, and it is still small enough for the short labour tables a
subcontractor volume is full of.
"""

MIN_SUPPORT_FRACTION = 0.8
"""Fraction of applicable rows a triple must hold in.

At 0.8 a sheet where a fifth of the rows disagree yields nothing, on
purpose: that is not one broken row in a consistent table, it is a
table that does not do what the pattern claims, and reporting twenty
percent of a sheet as findings is how an engine gets ignored.

**Except for a lone exception, which is the whole point.** A fraction
alone silences the shortest tables: three correct rows and one wrong
one is 0.75, so a four-row labour table — the commonest shape in a
subcontractor volume — could never yield a finding however plainly
broken it was. A single break against at least
:data:`MIN_SUPPORTING_ROWS` holding rows therefore qualifies whatever
the fraction says. One exception to a rule the rest of the table obeys
is not noise; it is the signal, and the finding states its own support
so the reader weighs it.
"""

MAX_COLUMNS = 60
"""Columns considered. The pairwise search is quadratic in this.

A cost sheet laying five years of months across the page runs to about
sixty columns, so this is above the real working width while keeping
the search bounded on a workbook with a runaway used range.
"""



@dataclass(frozen=True, slots=True)
class Triple:
    """``left * right`` is claimed to equal ``product``, by column index."""

    left: int
    right: int
    product: int


def _usable(value: float | None) -> bool:
    return value is not None and abs(value) > TRIVIAL_OPERAND_LIMIT


def _candidates(grid: Grid, row_index: int, width: int) -> set[Triple]:
    """Triples this one row is consistent with.

    Built by multiplying every non-trivial pair and looking for the
    result elsewhere in the same row.

    **The lookup is a binary search, not a third loop**, and that is not
    premature optimisation. Scanning every column for each pair is
    cubic in the width: at the 60 columns a five-year monthly spread
    reaches, that is about 216,000 comparisons per row and 8.6 million
    across the discovery sample — seconds per worksheet, multiplied by
    every sheet in every workbook of a twenty-file submission. Sorting
    the row once and bisecting a tolerance window around each product
    makes it quadratic-log: roughly 1,800 pairs and a handful of
    probes each.
    """
    values = [grid.value(row_index, column) for column in range(width)]
    ordered = sorted(
        ((value, column) for column, value in enumerate(values) if value is not None),
        key=lambda pair: pair[0],
    )
    if len(ordered) < 3:
        return set()
    keys = [value for value, _ in ordered]

    found: set[Triple] = set()
    for left in range(width):
        if not _usable(values[left]):
            continue
        for right in range(left + 1, width):
            if not _usable(values[right]):
                continue
            implied = values[left] * values[right]
            window = max(
                DISCOVERY_ABSOLUTE_TOLERANCE,
                DISCOVERY_RELATIVE_TOLERANCE * abs(implied),
            )
            low = bisect_left(keys, implied - window)
            high = bisect_right(keys, implied + window)
            for stated, product in ordered[low:high]:
                if product in (left, right):
                    continue
                if discovered(stated, implied):
                    found.add(Triple(left, right, product))
    return found


def _applicable(grid: Grid, row_index: int, triple: Triple) -> bool:
    """Does this row have the three non-trivial numbers the triple needs?"""
    left = grid.value(row_index, triple.left)
    right = grid.value(row_index, triple.right)
    product = grid.value(row_index, triple.product)
    return _usable(left) and _usable(right) and product is not None


def _holds(grid: Grid, row_index: int, triple: Triple) -> bool:
    left = grid.value(row_index, triple.left)
    right = grid.value(row_index, triple.right)
    product = grid.value(row_index, triple.product)
    return discovered(product, left * right)


def find_product_breaks(grid: Grid) -> list[Finding]:
    """Rows that break a multiplication the rest of the sheet obeys."""
    width = min(grid.width, MAX_COLUMNS)
    if width < 3 or grid.height < MIN_SUPPORTING_ROWS:
        return []

    proposed: Counter[Triple] = Counter()
    sampled = 0
    for row_index in range(grid.height):
        if sampled >= DISCOVERY_SAMPLE_ROWS:
            break
        row_candidates = _candidates(grid, row_index, width)
        if not row_candidates:
            continue
        sampled += 1
        proposed.update(row_candidates)

    findings: list[Finding] = []
    for triple in proposed:
        # Every proposed triple is verified against every row, however
        # thinly it was proposed. A threshold here was written, measured
        # and removed: it bought about a tenth of a second per sheet and
        # it could only ever *suppress* a pattern — one genuinely
        # holding in the sheet but proposed by only one or two sampled
        # rows would have been dropped. A missed finding costs more than
        # a tenth of a second. See HANDOFF.md for the wrong diagnosis
        # that produced it.
        applicable = [
            row_index
            for row_index in range(grid.height)
            if _applicable(grid, row_index, triple)
        ]
        if len(applicable) < MIN_SUPPORTING_ROWS:
            continue
        holding = [r for r in applicable if _holds(grid, r, triple)]
        if len(holding) < MIN_SUPPORTING_ROWS:
            continue
        breaks = len(applicable) - len(holding)
        weak = len(holding) / len(applicable) < MIN_SUPPORT_FRACTION
        if weak and breaks > 1:
            continue

        for row_index in applicable:
            left = grid.value(row_index, triple.left)
            right = grid.value(row_index, triple.right)
            stated = grid.value(row_index, triple.product)
            implied = left * right
            if not reportable(stated, implied):
                continue
            left_at = grid.coordinate(row_index, triple.left)
            right_at = grid.coordinate(row_index, triple.right)
            at = grid.coordinate(row_index, triple.product)
            findings.append(
                Finding(
                    kind="product",
                    sheet=grid.sheet,
                    coordinate=at,
                    stated=stated,
                    implied=implied,
                    inputs=(left_at, right_at),
                    explanation=(
                        f"{left_at} x {right_at} = {implied:,.2f}, "
                        f"but {at} states {stated:,.2f}"
                    ),
                    support=len(holding),
                    tested=len(applicable),
                )
            )
    return findings


__all__ = ["Triple", "find_product_breaks"]
