"""Total rows that add up in some columns and not in others.

This is the check that answers *the WBS elements do not sum to the
total*, and it works by letting the sheet identify its own total rows
rather than looking for the word "TOTAL" — which appears as ``Total``,
``TOTAL``, ``Subtotal``, ``Sum``, ``Grand Total``, a bold blank, or
nothing at all, and which a proposal in any language other than English
will not carry.

## How a total row is identified

A row is a **total candidate for one column** when its value equals the
sum of the unbroken run of numbers immediately above it in that column.
That is cheap and it is also weak: in a column of small integers some
row will satisfy it by chance.

So a row is treated as a real total row only when it is a candidate in
at least :data:`MIN_AGREEING_COLUMNS` columns. Two independent columns
both footing to the same row is not a coincidence worth worrying about,
and it is evidence produced by the sheet rather than by a guess about
its vocabulary.

**Then, and only then**, every other numeric column at that row is
checked against its own run. A column that does not foot, in a row the
sheet has already demonstrated is a total row, is the finding — and it
is exactly the shape of a subtotal that was hard-typed after the detail
beneath it changed.

## What stops the run

The run above a total is the unbroken sequence of numbers directly
above it. It ends at the first gap — a blank, a label, an unreadable
formula — because that gap is how a sheet separates one block from the
next. A run that read through gaps would add the previous section into
this section's total and report every correct sheet as broken.
"""

from __future__ import annotations

from app.reconcile.model import Finding, Grid
from app.reconcile.tolerance import discovered, reportable

MIN_AGREEING_COLUMNS = 2
"""Columns that must independently foot to a row before it is a total.

One is a coincidence generator. Two is enough: for a row to foot in two
separate columns by accident, two unrelated sums must land on two
unrelated values at the same offset.
"""

MIN_RUN_LENGTH = 3
"""Numbers a run must contain before its sum means anything.

**This was 2, and 2 produced false positives on correct sheets.**
Measured on a clean three-column grid whose detail rows ran
``100, 200, 300`` beside ``1000, 2000, 3000``: in both columns the
third value *is* the sum of the two above it, because that is what an
arithmetic ramp does. Two columns therefore "agreed" that row 3 was a
total row, :data:`MIN_AGREEING_COLUMNS` was satisfied by a coincidence
rather than by evidence, and a third column that did not ramp was
reported as a discrepancy in a sheet with nothing wrong with it.

Cost spreads are full of ramps — escalation, staffing build-up, a
straight-line spread across periods — so this was not an exotic case,
it was the common one, and an engine that fires on correct sheets is
worse than no engine because the analyst stops reading it.

Three is the smallest run for which ``a + b + c`` landing exactly on
the value beneath it is unlikely to be an accident of sequence. **The
cost is real and is stated rather than hidden: a block of exactly two
detail rows above its own subtotal is no longer checked.** A missed
finding is recoverable; a false one spends the analyst's trust, and
this package has no way to earn it back.
"""

MAX_COLUMNS = 60
"""Columns considered, matching :mod:`app.reconcile.products`."""


def find_total_breaks(grid: Grid) -> list[Finding]:
    """Columns that fail to foot in a row the sheet shows is a total.

    **The run above each cell is carried forward, not re-walked**, and
    that is the difference between usable and unusable. Recomputing the
    unbroken block above every cell is quadratic in the sheet's height:
    profiled on a single 800-row, 40-column worksheet it made
    **twenty-five million** value reads and took **25 seconds**, for one
    sheet of one workbook of a twenty-file submission. A cost volume
    runs to thousands of rows.

    Scanning top-down and keeping each column's current block start,
    running sum and length makes it linear — one pass, one read per
    cell. The semantics are unchanged: a block still ends at the first
    cell with no readable number, and a total row still joins the block
    beneath it exactly as re-walking would have found it.
    """
    width = min(grid.width, MAX_COLUMNS)
    findings: list[Finding] = []

    starts = [0] * width
    sums = [0.0] * width
    lengths = [0] * width

    for row_index in range(grid.height):
        footing: dict[int, tuple[float, int, int]] = {}
        failing: dict[int, tuple[float, int, int]] = {}

        for column in range(width):
            stated = grid.value(row_index, column)
            if stated is None:
                # The block ends here. An unreadable cell is a boundary,
                # never a zero: a run that read through one would fold
                # the previous section into this section's total.
                starts[column] = row_index + 1
                sums[column] = 0.0
                lengths[column] = 0
                continue

            if lengths[column] >= MIN_RUN_LENGTH:
                block = (sums[column], starts[column], row_index - 1)
                if discovered(stated, sums[column]):
                    footing[column] = block
                else:
                    failing[column] = block

            sums[column] += stated
            lengths[column] += 1

        if len(footing) < MIN_AGREEING_COLUMNS:
            continue

        for column, (implied, run_first, run_last) in {
            **footing,
            **failing,
        }.items():
            stated = grid.value(row_index, column)
            if not reportable(stated, implied):
                continue
            at = grid.coordinate(row_index, column)
            first = grid.coordinate(run_first, column)
            last = grid.coordinate(run_last, column)
            # The column under test never appears in its own supporting
            # evidence. It can be in ``footing`` — agreeing within the
            # loose discovery bound while still exceeding the tight
            # reporting one — and listing it produced a sentence saying
            # the same cell both foots and does not foot.
            agreeing = sorted(
                grid.coordinate(row_index, other)
                for other in footing
                if other != column
            )
            others = (
                f" It also foots in {', '.join(agreeing)}." if agreeing else ""
            )
            if column in footing:
                detail = (
                    f"{at} is within the tolerance used to recognise a "
                    f"total row, but out by more than rounding explains"
                )
            else:
                detail = f"{at} does not foot"
            findings.append(
                Finding(
                    kind="column_total",
                    sheet=grid.sheet,
                    coordinate=at,
                    stated=stated,
                    implied=implied,
                    inputs=(f"{first}:{last}",),
                    explanation=(
                        f"{first}:{last} sums to {implied:,.2f}, but {at} "
                        f"states {stated:,.2f}. Row {row_index + 1} is a "
                        f"total row.{others} {detail}"
                    ),
                    support=len(footing),
                    tested=len(footing) + len(failing),
                )
            )
    return findings


__all__ = ["find_total_breaks"]
