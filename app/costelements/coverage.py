"""Which expected elements appear by name, and the sentence that matters.

**"Not found" is not "missing", and conflating the two is the whole
risk of this feature.** An element can be absent from this report and
present in the proposal — named in a way the catalog does not know,
priced inside another element, or sitting in a document the analyst did
not load. So nothing here returns a verdict. It returns *a list of
questions to ask*, and says that in the output rather than relying on
the reader to infer it.

The reverse is weaker still. A term appearing is evidence the subject is
*mentioned*, not that it is priced, complete or correct. A volume that
says "no travel is proposed" contains the word *travel*. The report says
where each term was found so the analyst judges rather than trusts.

Matching is whole-word and case-insensitive. Substring matching would
find *fee* inside *coffee* and *G&A* inside nothing at all, and a
checklist that reports false coverage is worse than no checklist,
because it lets a real gap pass unexamined.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.costelements.catalog import Catalog, CostElement

MAX_EXCERPT_CHARS = 90
"""Characters of surrounding text shown for a match. Enough to judge
whether the mention is a pricing line or a passing reference."""


@dataclass(frozen=True, slots=True)
class Mention:
    """Where a term was found, and what surrounded it."""

    element_id: str
    term: str
    source: str
    excerpt: str


@dataclass(frozen=True, slots=True)
class Coverage:
    """What appeared, what did not, and against which catalog."""

    catalog: Catalog
    mentions: tuple[Mention, ...]
    absent: tuple[CostElement, ...]

    @property
    def present_ids(self) -> frozenset[str]:
        return frozenset(m.element_id for m in self.mentions)


def _pattern(term: str) -> re.Pattern[str]:
    """Whole-word, case-insensitive, punctuation-safe.

    ``G&A`` is escaped and bounded with lookarounds rather than ``\\b``
    because ``&`` is not a word character, so ``\\bG&A\\b`` does not mean
    what it looks like it means.
    """
    escaped = re.escape(term.strip())
    return re.compile(
        rf"(?<![0-9A-Za-z]){escaped}(?![0-9A-Za-z])", re.IGNORECASE
    )


def _excerpt(text: str, start: int, end: int) -> str:
    margin = max((MAX_EXCERPT_CHARS - (end - start)) // 2, 0)
    left = max(start - margin, 0)
    right = min(end + margin, len(text))
    return " ".join(text[left:right].split())


def assess(catalog: Catalog, sources: dict[str, str]) -> Coverage:
    """Search each source for every element's name and aliases.

    ``sources`` maps a name the analyst will recognise — a filename —
    to its extracted text. The name is carried into every mention so a
    coverage line can be checked in the document it came from.

    Only the **first** mention of each element is kept. The question is
    whether the subject appears at all; listing forty occurrences of
    *overhead* would bury the elements that appear none.
    """
    mentions: list[Mention] = []
    absent: list[CostElement] = []

    for element in catalog.elements:
        found: Mention | None = None
        for term in element.terms:
            pattern = _pattern(term)
            for source, text in sources.items():
                match = pattern.search(text)
                if match is None:
                    continue
                found = Mention(
                    element_id=element.element_id,
                    term=term,
                    source=source,
                    excerpt=_excerpt(text, match.start(), match.end()),
                )
                break
            if found is not None:
                break
        if found is None:
            absent.append(element)
        else:
            mentions.append(found)

    return Coverage(
        catalog=catalog, mentions=tuple(mentions), absent=tuple(absent)
    )


def render(coverage: Coverage) -> str:
    """The coverage as text that cannot be mistaken for a verdict."""
    catalog = coverage.catalog
    if not catalog.elements:
        return ""

    if catalog.is_authoritative:
        provenance = (
            f'Checked against "{catalog.name}", which the operator '
            f"attributes to: {catalog.authority}."
        )
    else:
        provenance = (
            f'Checked against "{catalog.name}". **This list carries no '
            f"authority.** It is ordinary cost-accounting vocabulary, not "
            f"a regulation, and nothing below is a compliance finding. "
            f"Supply an authoritative catalog to change that."
        )

    lines = [
        f"Cost-element coverage. {provenance}",
        "",
        "NOT FOUND BY NAME — these are questions to ask, not findings. "
        "An element may be present under a name this list does not know, "
        "priced inside another element, or in a document this workspace "
        "does not hold:",
    ]
    if coverage.absent:
        for element in coverage.absent:
            note = f" ({element.note})" if element.note else ""
            lines.append(f"  - {element.name}{note}")
    else:
        lines.append("  - (none; every listed element appears somewhere)")

    lines.append("")
    lines.append(
        "FOUND BY NAME. A term appearing means the subject is mentioned, "
        "NOT that it is priced, complete or correct — a volume stating "
        "that no travel is proposed contains the word travel:"
    )
    if coverage.mentions:
        for mention in coverage.mentions:
            lines.append(
                f"  - {mention.term} — {mention.source}: “{mention.excerpt}”"
            )
    else:
        lines.append("  - (none)")

    return "\n".join(lines)


__all__ = ["MAX_EXCERPT_CHARS", "Coverage", "Mention", "assess", "render"]
