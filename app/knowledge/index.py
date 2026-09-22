"""Two-tier knowledge base over the local corpus.

Each trust tier gets its **own** BM25 index rather than one shared index
filtered after retrieval. Two reasons, both load-bearing:

* **IDF is corpus-relative.** A term's inverse document frequency is
  computed over everything indexed. Folding transcripts into the same
  index changes what counts as a rare term in the curated material, so
  adding chat history would silently re-rank results over the skill
  files. Separate indices keep each tier's statistics its own.
* **Crowding.** Filtering after taking the top *N* means transcripts can
  occupy the window and be discarded, returning fewer curated hits than
  asked for. Searching the curated index directly cannot under-deliver.

Scores from different tiers are not directly comparable — different
corpora, different IDF bases — so a merged search marks each hit with
its tier and applies an explicit, visible weight rather than pretending
the numbers sit on one scale.

Nothing here opens a socket. Per ``cui-compliance-constraints §2a`` the
index inherits the classification of the files it was built from, and
per §2d this module logs nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.knowledge.bm25 import Bm25Index
from app.knowledge.corpus import (
    KnowledgeChunk,
    TrustTier,
    load_markdown_file,
    load_skill_corpus,
)

DEFAULT_TRANSCRIPT_WEIGHT = 0.5
"""Multiplier applied to transcript hits in a merged search.

A transcript records thinking in progress — including approaches that
were later abandoned and corrected. When it is retrieved alongside
reviewed material it should have to clear a higher bar to displace it.
The weight is a visible, adjustable policy, not a hidden constant: it is
reported on every merged result so a caller can see what was applied.
"""


@dataclass(frozen=True, slots=True)
class Retrieved:
    """One retrieval hit: the chunk, its score, and how it was weighted."""

    chunk: KnowledgeChunk
    score: float
    weight: float = 1.0

    @property
    def tier(self) -> TrustTier:
        return self.chunk.tier

    @property
    def citation(self) -> str:
        return self.chunk.citation


class KnowledgeBase:
    """Searchable corpus, partitioned by trust tier.

    Built once at startup from local files. Adding chunks rebuilds the
    affected tier's index, which is cheap at this corpus size and keeps
    the alternative — incremental index mutation with stale length
    statistics — out of the codebase entirely.
    """

    def __init__(self, chunks: Iterable[KnowledgeChunk] = ()) -> None:
        self._chunks: dict[TrustTier, list[KnowledgeChunk]] = {
            tier: [] for tier in TrustTier
        }
        self._indices: dict[TrustTier, Bm25Index] = {}
        self.add(chunks)

    def add(self, chunks: Iterable[KnowledgeChunk]) -> int:
        """Add chunks and rebuild the indices of the tiers they touch."""
        touched: set[TrustTier] = set()
        added = 0
        for chunk in chunks:
            self._chunks[chunk.tier].append(chunk)
            touched.add(chunk.tier)
            added += 1
        for tier in touched:
            self._rebuild(tier)
        return added

    def _rebuild(self, tier: TrustTier) -> None:
        index = Bm25Index()
        for chunk in self._chunks[tier]:
            index.add_text(chunk.indexable_text)
        self._indices[tier] = index

    @property
    def chunk_count(self) -> int:
        return sum(len(chunks) for chunks in self._chunks.values())

    def count(self, tier: TrustTier) -> int:
        return len(self._chunks[tier])

    def sources(self, tier: TrustTier | None = None) -> tuple[str, ...]:
        """Distinct source ids, sorted, optionally limited to one tier."""
        tiers = (tier,) if tier is not None else tuple(TrustTier)
        found = {chunk.source_id for t in tiers for chunk in self._chunks[t]}
        return tuple(sorted(found))

    def _search_tier(
        self, tier: TrustTier, query: str, limit: int, weight: float
    ) -> list[Retrieved]:
        index = self._indices.get(tier)
        if index is None or not self._chunks[tier]:
            return []
        chunks = self._chunks[tier]
        return [
            Retrieved(chunk=chunks[hit.doc_id], score=hit.score * weight, weight=weight)
            for hit in index.search(query, limit=limit)
        ]

    def search(
        self,
        query: str,
        limit: int = 8,
        *,
        include_transcripts: bool = False,
        transcript_weight: float = DEFAULT_TRANSCRIPT_WEIGHT,
        tiers: Sequence[TrustTier] | None = None,
    ) -> list[Retrieved]:
        """Retrieve the best-matching chunks, curated tier by default.

        ``include_transcripts`` must be set explicitly. Imported chat
        history is excluded from every default retrieval path so that
        enabling it is a decision somebody made, recorded in the call,
        rather than a default nobody chose.

        ``tiers`` names the tiers to search outright and overrides the
        default and ``include_transcripts`` alike. It exists because
        the default is *curated only*, so a base built from one other
        tier — a project workspace, say — returns nothing at all from a
        default search while looking, from the call site, exactly like
        a working retrieval that found no match. That failure is silent
        and it is indistinguishable from an empty corpus, so the
        alternative is an explicit argument rather than a convention.

        ``transcript_weight`` still applies to the transcript tier when
        it is named here, so the ``weight`` reported on a hit always
        describes what was actually done to its score.
        """
        results: list[Retrieved] = []

        if tiers is not None:
            for tier in tiers:
                weight = transcript_weight if tier is TrustTier.TRANSCRIPT else 1.0
                results.extend(self._search_tier(tier, query, limit, weight))
        else:
            results = self._search_tier(TrustTier.CURATED, query, limit, 1.0)
            if include_transcripts:
                results.extend(
                    self._search_tier(
                        TrustTier.TRANSCRIPT, query, limit, transcript_weight
                    )
                )

        results.sort(key=lambda hit: (-hit.score, hit.chunk.chunk_id))
        return results[:limit]

    @classmethod
    def from_repository(
        cls, root: Path, extra_documents: Sequence[Path] = ()
    ) -> KnowledgeBase:
        """Build the Tier-1 base from a repository checkout.

        Loads every ``.claude/skills/*/SKILL.md`` plus
        ``docs/BUILD-PLAN.md`` when present. Missing paths are skipped
        rather than raising: a checkout without the skills directory is
        a smaller knowledge base, not a broken application.
        """
        chunks: list[KnowledgeChunk] = list(load_skill_corpus(root / ".claude" / "skills"))

        candidates = [root / "docs" / "BUILD-PLAN.md", *extra_documents]
        for path in candidates:
            if path.is_file():
                chunks.extend(load_markdown_file(path, tier=TrustTier.CURATED))

        return cls(chunks)


_TIER_MARKERS: dict[TrustTier, str] = {
    TrustTier.CURATED: "",
    TrustTier.TRANSCRIPT: " [TRANSCRIPT — unreviewed, may be superseded]",
    TrustTier.PROJECT: (
        " [PROJECT DOCUMENT — analyst-supplied evidence, not reviewed "
        "reference; quote it, do not treat it as authority]"
    ),
}
"""Per-tier trust marker for a rendered passage.

A map rather than a conditional because the conditional it replaced
labelled *everything* outside the curated tier "unreviewed, may be
superseded" — accurate for a transcript of this tool's own thinking,
wrong for a claimant's own exhibit, which is not this tool's superseded
draft and should not be described to a model as though it were. An
unmapped future tier falls back to the conservative wording rather than
to no marker at all: a passage nobody has classified is not thereby
authoritative.
"""


def to_prompt_context(
    results: Sequence[Retrieved], max_chars: int | None = None
) -> str:
    """Render hits as cited context for a model prompt.

    Every block is prefixed with its citation and, for anything outside
    the curated tier, an explicit trust marker. A model that is handed a
    transcript excerpt without that marker has no way to know it is
    reading a discarded idea.
    """
    parts: list[str] = []
    used = 0

    for result in results:
        marker = _TIER_MARKERS.get(
            result.tier, f" [{result.tier.value.upper()} — unreviewed]"
        )
        block = f"[{result.citation}]{marker}\n{result.chunk.text.strip()}\n"

        if max_chars is not None and used + len(block) > max_chars:
            parts.append(
                f"\n[TRUNCATED: {len(results) - len(parts)} further "
                f"passage(s) omitted for length.]"
            )
            break

        parts.append(block)
        used += len(block)

    return "\n".join(parts).strip()


__all__ = [
    "DEFAULT_TRANSCRIPT_WEIGHT",
    "KnowledgeBase",
    "Retrieved",
    "to_prompt_context",
]
