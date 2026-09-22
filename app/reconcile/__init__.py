"""Arithmetic reconciliation over spreadsheet grids.

**The layer that keeps a promise the chat surface already makes.**
``Figures are computed by the engine, not by the model`` is printed to
the analyst, and until this package existed nothing behind that sentence
computed anything about a cost workbook: the numbers went to a language
model as text and came back as prose.

Asking a model whether hours times rate equals the extended cost is
asking it to do the one thing it is least reliable at, over the material
where being wrong is most expensive. These rules do that arithmetic in
Python, cite the cells, and leave the model the job it is good at —
explaining and prioritising what the arithmetic found.

Nothing here knows what a column means. See :mod:`app.reconcile.products`
for why guessing would be worse than useless.
"""

from app.reconcile.engine import MAX_FINDINGS_PER_SHEET, reconcile, render
from app.reconcile.model import Finding, Grid, column_letter
from app.reconcile.products import find_product_breaks
from app.reconcile.totals import find_total_breaks

__all__ = [
    "MAX_FINDINGS_PER_SHEET",
    "Finding",
    "Grid",
    "column_letter",
    "find_product_breaks",
    "find_total_breaks",
    "reconcile",
    "render",
]
