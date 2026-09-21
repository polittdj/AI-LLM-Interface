"""Okapi BM25 ranking over an in-process inverted index.

Why lexical and not vectors. Retrieval over CUI needs a similarity
function, and the usual answer is an embedding model. Calling a hosted
embedding API to build that index **is the export** — the document is
transmitted in full to obtain its vector, which is precisely what
``cui-compliance-constraints §2a`` forbids. A local embedding model
avoids that but drags in a multi-gigabyte runtime onto a workstation
with no administrator rights (``CLAUDE.md §1``).

BM25 needs neither. It is pure arithmetic over term counts, it runs in
the standard library, it has no model to download or update, and it
leaks nothing because nothing leaves the process. Over a corpus of a few
hundred heading-scoped chunks of dense technical prose, keyword overlap
is also simply a good match for how the material is queried: an analyst
asks about *BEI*, *CPLI*, *float*, *SNET*, *§2b* — terms that appear
literally in the text rather than needing semantic paraphrase.

The scoring is standard Okapi BM25:

    score(D, Q) = Σ IDF(q) · f(q,D)·(k1+1) / (f(q,D) + k1·(1 - b + b·|D|/avgdl))
    IDF(q)      = ln(1 + (N - n(q) + 0.5) / (n(q) + 0.5))

with ``k1 = 1.5`` and ``b = 0.75``. The IDF form above is the
non-negative variant; the classical form goes negative for terms
appearing in more than half the corpus, which on a small corpus lets a
common term actively subtract from a document's score.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

K1 = 1.5
B = 0.75

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
_SPLIT_RE = re.compile(r"[.\-/]")

#: Terms carrying no discriminating power in this corpus. Kept small on
#: purpose: an over-eager stoplist silently deletes real queries, and
#: BM25's IDF already suppresses common terms without help.
STOPWORDS: frozenset[str] = frozenset(
    """
    a an and are as at be been but by can do does for from had has have how
    i if in into is it its may must not of on or shall should so such than
    that the their then there these they this those to was were what when
    where which while who why will with would you your
    """.split()
)


def tokenize(text: str) -> list[str]:
    """Lowercase, split, and emit both joined and split compound forms.

    Domain vocabulary here is full of compounds — ``DCMA-14``,
    ``FS/SS/FF/SF``, ``NPR 7120.5``, ``pre-2009``. Emitting only the
    joined form means a query for ``dcma 14`` misses; emitting only the
    split parts means a query for ``dcma-14`` matches every document
    mentioning either half. Both are emitted, so either query form
    retrieves, and a document containing the exact compound scores
    higher than one containing only the pieces.
    """
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(text.lower()):
        token = match.group(0)
        if token in STOPWORDS:
            continue
        tokens.append(token)
        if _SPLIT_RE.search(token):
            tokens.extend(
                part for part in _SPLIT_RE.split(token) if part and part not in STOPWORDS
            )
    return tokens


@dataclass(frozen=True, slots=True)
class ScoredDocument:
    """One retrieval hit: the document's index position and its score."""

    doc_id: int
    score: float


@dataclass
class Bm25Index:
    """In-memory BM25 index. Build once, query many times.

    Documents are addressed by their insertion order, so a caller holds
    the payloads in a parallel sequence and maps ``doc_id`` back itself.
    Keeping payloads out of the index leaves the scorer independently
    testable and reusable across corpora.
    """

    _postings: dict[str, dict[int, int]] = field(default_factory=dict)
    _lengths: list[int] = field(default_factory=list)
    _total_length: int = 0

    @property
    def document_count(self) -> int:
        return len(self._lengths)

    @property
    def average_length(self) -> float:
        if not self._lengths:
            return 0.0
        return self._total_length / len(self._lengths)

    @property
    def vocabulary_size(self) -> int:
        return len(self._postings)

    def add(self, tokens: Sequence[str]) -> int:
        """Index one tokenized document. Returns its ``doc_id``."""
        doc_id = len(self._lengths)
        counts = Counter(tokens)
        for term, count in counts.items():
            self._postings.setdefault(term, {})[doc_id] = count
        self._lengths.append(len(tokens))
        self._total_length += len(tokens)
        return doc_id

    def add_text(self, text: str) -> int:
        return self.add(tokenize(text))

    def _idf(self, term: str) -> float:
        """Non-negative IDF.

        The classical ``ln((N - n + 0.5) / (n + 0.5))`` turns negative
        once a term appears in over half the corpus, letting a common
        term subtract score from a document that contains it. On a
        corpus of a few hundred chunks that is a real effect, not a
        theoretical one, so the ``1 +`` variant is used.
        """
        n = len(self._postings.get(term, ()))
        if n == 0:
            return 0.0
        total = len(self._lengths)
        return math.log(1 + (total - n + 0.5) / (n + 0.5))

    def search(
        self, query: str, limit: int = 10, min_score: float = 0.0
    ) -> list[ScoredDocument]:
        """Rank documents against ``query``, best first.

        Ties break on ``doc_id`` so results are stable across runs — a
        retrieval layer whose output reorders between identical calls
        makes every downstream answer unreproducible.
        """
        terms = tokenize(query)
        if not terms or not self._lengths:
            return []

        average = self.average_length or 1.0
        scores: dict[int, float] = {}

        for term in set(terms):
            postings = self._postings.get(term)
            if not postings:
                continue
            idf = self._idf(term)
            if idf <= 0.0:
                continue
            for doc_id, frequency in postings.items():
                length = self._lengths[doc_id]
                denominator = frequency + K1 * (1 - B + B * length / average)
                scores[doc_id] = scores.get(doc_id, 0.0) + idf * (
                    frequency * (K1 + 1) / denominator
                )

        ranked = [
            ScoredDocument(doc_id=doc_id, score=score)
            for doc_id, score in scores.items()
            if score > min_score
        ]
        ranked.sort(key=lambda hit: (-hit.score, hit.doc_id))
        return ranked[:limit]


def build_index(texts: Iterable[str]) -> Bm25Index:
    """Convenience constructor: index an iterable of raw documents."""
    index = Bm25Index()
    for text in texts:
        index.add_text(text)
    return index


__all__ = [
    "B",
    "K1",
    "STOPWORDS",
    "Bm25Index",
    "ScoredDocument",
    "build_index",
    "tokenize",
]
