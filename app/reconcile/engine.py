"""Run every rule over a grid, rank what comes back, and bound it.

The ranking is by magnitude, because an analyst reading a cost volume
wants the biggest discrepancy first and always. It is not by confidence:
a finding this package emits has already cleared its support threshold,
so ordering by confidence would rank a $4 rounding artefact above a
$2.4M subtotal that fails to foot.

The cap exists for the same reason the support thresholds do. A report
of four hundred findings is not read, and an engine whose output is not
read is worse than none, because the analyst believes the sheet was
checked. When the cap bites it says so and states the true count.
"""

from __future__ import annotations

from app.reconcile.model import Finding, Grid
from app.reconcile.products import find_product_breaks
from app.reconcile.totals import find_total_breaks

MAX_FINDINGS_PER_SHEET = 25
"""Findings reported per worksheet, largest first. Truncation is stated."""

RECONCILIATION_LABEL = "Arithmetic reconciliation of"
"""How every section of arithmetic this tool performed is headed.

It is the start of the section label the xlsx and PDF extractors emit,
so it is what a model's citation shows the analyst, and the start of
the header :func:`render` writes. The chat system prompt tells the
model not to redo arithmetic under it, and the ``/chat`` empty state
tells the analyst it marks the figures that were computed rather than
read. **Every one of those reads this constant, not a copy**: a label
the analyst is told to look for that an extractor has stopped writing
is a provenance claim with nothing behind it — HANDOFF.md 8.1o, 8.1ae.
"""


def reconcile(grid: Grid) -> list[Finding]:
    """Every rule, deduplicated by cell, ranked by how wrong it is.

    A cell can break a product *and* fail to foot — a hard-typed
    subtotal does both. Reporting it twice reads as two problems, so
    the larger discrepancy for a cell wins and the other is dropped.
    """
    by_cell: dict[str, Finding] = {}
    for finding in [*find_product_breaks(grid), *find_total_breaks(grid)]:
        existing = by_cell.get(finding.coordinate)
        if existing is None or finding.magnitude > existing.magnitude:
            by_cell[finding.coordinate] = finding
    return sorted(
        by_cell.values(), key=lambda f: (-f.magnitude, f.coordinate)
    )


def render(findings: list[Finding], *, sheet: str) -> str:
    """The findings as text a model and an analyst both read correctly.

    Returns ``""`` when there is nothing to say. **Silence here means
    "no rule fired", not "this sheet is correct"**, and the header says
    so: a sheet whose totals are unreadable formulas produces no
    findings for the same reason it produces no arithmetic, and an
    analyst told "no discrepancies" would draw the opposite conclusion
    from the right one.
    """
    if not findings:
        return ""

    shown = findings[:MAX_FINDINGS_PER_SHEET]
    lines = [
        # Neutral nouns on purpose. This renderer serves worksheets and
        # tables recovered from PDFs alike; wording that said "worksheet"
        # and "workbook" was wrong for half of what it describes, and a
        # second renderer for the other half is exactly the drift
        # HANDOFF.md 8.1o records.
        f"{RECONCILIATION_LABEL} {sheet} — computed by this tool "
        f"from the cell values, not inferred by a model. Each line names "
        f"the cells it was computed from so it can be checked against the "
        f"source. These are the checks that FIRED; the source can be "
        f"wrong in ways no rule here tests, and cells with no readable "
        f"value are not checked at all.",
    ]
    for finding in shown:
        lines.append(
            f"- {finding.explanation}. Difference {finding.difference:+,.2f} "
            f"({finding.relative_difference:+.2%}). This pattern holds in "
            f"{finding.support} of {finding.tested} comparable rows."
        )
    if len(findings) > len(shown):
        lines.append(
            f"- [{len(findings) - len(shown)} further finding(s) of "
            f"{len(findings)} not listed; the largest are shown.]"
        )
    return "\n".join(lines)


__all__ = [
    "MAX_FINDINGS_PER_SHEET",
    "RECONCILIATION_LABEL",
    "reconcile",
    "render",
]
