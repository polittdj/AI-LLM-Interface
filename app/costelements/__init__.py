"""Detecting what a cost proposal does *not* contain.

The one question in the operator's set that no amount of reading can
answer, because the answer is not in any document. See
:mod:`app.costelements.catalog` for why no regulatory list ships here,
and :mod:`app.costelements.coverage` for why nothing this package emits
is a verdict.
"""

from app.costelements.catalog import (
    CATALOG_PATH_VARIABLE,
    GENERIC_CATALOG,
    Catalog,
    CatalogError,
    CostElement,
    catalog_from_mapping,
    load_catalog,
)
from app.costelements.coverage import Coverage, Mention, assess, render

__all__ = [
    "CATALOG_PATH_VARIABLE",
    "GENERIC_CATALOG",
    "Catalog",
    "CatalogError",
    "CostElement",
    "Coverage",
    "Mention",
    "assess",
    "catalog_from_mapping",
    "load_catalog",
    "render",
]
