"""What a cost proposal is expected to contain, and who says so.

**Absence has no text to match.** ``HANDOFF.md §8.1x`` recorded that
about BM25 and prescribed map-reduce; `§8.1ab` recorded that map-reduce
has the same blind spot. Neither more context nor more passes can tell
an analyst that an element of cost is *missing*, because a missing
element is in none of the documents. Only comparison against a list of
what should be there can do that, and this module is that list.

## The catalog is data, and whose data it is matters more than its contents

A catalog carries an ``authority`` string. When it is empty the catalog
**claims no authority at all**, and everything derived from it says so.
:data:`GENERIC_CATALOG` is deliberately of that kind: it is ordinary
cost-accounting vocabulary that any estimator would recognise, it is
**not** a transcription of any regulation, and it must never be
presented as one.

**No regulatory catalog ships with this tool, and none will be written
from memory.** The natural authority for a US Government proposal is
the FAR's cost-element structure for proposal submission — commonly
cited as FAR 15.408 Table 15-2 — but that citation is **unverified
here and FAR is amended**, so the operator supplies the text and the
citation, or the tool goes without. A fabricated regulatory citation in
front of a contracting officer is the single worst output this
application could produce.

An operator catalog is loaded from the path in ``COST_ELEMENT_CATALOG``.
See :func:`load_catalog`.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CostElement:
    """One element a proposal is expected to price.

    ``aliases`` exist because the same element is named differently by
    every contractor — *G&A*, *General and Administrative*, *G and A*.
    Matching on the canonical name alone would report an element absent
    because the estimator spelled it out.
    """

    element_id: str
    name: str
    aliases: tuple[str, ...] = ()
    note: str = ""

    @property
    def terms(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)


@dataclass(frozen=True, slots=True)
class Catalog:
    """A named list of expected elements, and the authority behind it."""

    name: str
    elements: tuple[CostElement, ...]
    authority: str = ""

    @property
    def is_authoritative(self) -> bool:
        """Does anything stand behind this list?

        ``False`` for :data:`GENERIC_CATALOG`. Every rendered output
        consults this and says which kind it used, because "G&A was not
        found" read as a regulatory finding is a different and much more
        dangerous sentence than the same words read as a checklist note.
        """
        return bool(self.authority.strip())


GENERIC_CATALOG = Catalog(
    name="Generic cost-element vocabulary",
    authority="",
    elements=(
        CostElement("direct_labor", "direct labor", ("direct labour", "labor hours")),
        CostElement("labor_rates", "labor rate", ("labour rate", "hourly rate", "burdened rate")),
        CostElement("fringe", "fringe", ("fringe benefits",)),
        CostElement("overhead", "overhead", ("indirect cost", "burden")),
        CostElement("g_and_a", "G&A", ("general and administrative", "G and A")),
        CostElement("materials", "materials", ("material cost", "bill of materials")),
        CostElement("subcontracts", "subcontract", ("subcontractor", "teammate cost")),
        CostElement("odc", "other direct costs", ("ODC",)),
        CostElement("travel", "travel", ("travel cost", "per diem")),
        CostElement("equipment", "equipment", ("capital equipment",)),
        CostElement("escalation", "escalation", ("inflation factor", "escalation rate")),
        CostElement("fee", "fee", ("profit", "fee or profit")),
        CostElement("cost_of_money", "cost of money", ("FCCM", "facilities capital cost of money")),
        CostElement("basis_of_estimate", "basis of estimate", ("BOE", "estimating rationale")),
    ),
)
"""Ordinary cost-accounting vocabulary. **NOT a regulatory catalog.**

Shipped so the machinery has data to work on and the analyst gets
something useful on day one. It claims no authority, every output built
from it says so, and it is not derived from any regulation. Replace it
with :func:`load_catalog` when the operator supplies a real one.
"""

CATALOG_PATH_VARIABLE = "COST_ELEMENT_CATALOG"
"""Environment variable naming an operator-supplied catalog file."""


class CatalogError(ValueError):
    """An operator catalog that could not be read as one.

    Raised rather than silently falling back. A tool that quietly
    reverts to its generic list when the operator's file is malformed
    would report against the wrong catalog while the operator believed
    theirs was in force — and the output would say so in good faith.
    """


def catalog_from_mapping(payload: object) -> Catalog:
    """Build a catalog from decoded JSON, refusing anything ambiguous."""
    if not isinstance(payload, dict):
        raise CatalogError("A catalog file must contain a JSON object.")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise CatalogError("A catalog must carry a 'name'.")

    raw = payload.get("elements")
    if not isinstance(raw, list) or not raw:
        raise CatalogError("A catalog must carry a non-empty 'elements' list.")

    elements: list[CostElement] = []
    for index, entry in enumerate(raw, start=1):
        if not isinstance(entry, dict):
            raise CatalogError(f"Element {index} is not an object.")
        element_name = str(entry.get("name") or "").strip()
        if not element_name:
            raise CatalogError(f"Element {index} has no 'name'.")
        aliases = entry.get("aliases") or []
        if not isinstance(aliases, list):
            raise CatalogError(f"Element {index}: 'aliases' must be a list.")
        elements.append(
            CostElement(
                element_id=str(entry.get("id") or element_name).strip(),
                name=element_name,
                aliases=tuple(str(a).strip() for a in aliases if str(a).strip()),
                note=str(entry.get("note") or "").strip(),
            )
        )

    return Catalog(
        name=name,
        elements=tuple(elements),
        authority=str(payload.get("authority") or "").strip(),
    )


def load_catalog(path: str | None = None) -> Catalog:
    """The operator's catalog, or the generic one.

    ``path`` defaults to ``COST_ELEMENT_CATALOG``. With neither, the
    generic vocabulary is returned — usable, and honest about claiming
    nothing. A path that is set but unreadable **raises**: see
    :class:`CatalogError`.
    """
    resolved = path or os.environ.get(CATALOG_PATH_VARIABLE, "").strip()
    if not resolved:
        return GENERIC_CATALOG

    target = Path(resolved)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CatalogError(
            f"The cost-element catalog at {resolved} could not be read: "
            f"{type(exc).__name__}. Nothing was checked against it."
        ) from exc
    except json.JSONDecodeError as exc:
        raise CatalogError(
            f"The cost-element catalog at {resolved} is not valid JSON "
            f"(line {exc.lineno}). Nothing was checked against it."
        ) from exc
    return catalog_from_mapping(payload)


__all__ = [
    "CATALOG_PATH_VARIABLE",
    "GENERIC_CATALOG",
    "Catalog",
    "CatalogError",
    "CostElement",
    "catalog_from_mapping",
    "load_catalog",
]
