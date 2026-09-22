"""Local knowledge base over the repository's curated documentation.

Answers "what does our own reference material say about X" without
anything leaving the workstation. The corpus is the eight skill
directories under ``.claude/skills/`` plus ``docs/BUILD-PLAN.md`` —
material that is already the authority for how this tool behaves.

Two decisions define this package:

**Retrieval is lexical, not vector.** Building an embedding index over
CUI by calling a hosted embedding API *is* the export: the document is
transmitted in full to obtain its vector, exactly what
``cui-compliance-constraints §2a`` forbids. A local embedding model
avoids the egress but needs a multi-gigabyte runtime on a workstation
with no administrator rights. BM25 needs neither, runs in the standard
library, and suits a corpus queried by literal domain terms — *BEI*,
*CPLI*, *SNET*, *§2b* — rather than by paraphrase.

**Curated and transcript material are indexed separately.** A skill file
is reviewed, edited, authoritative prose. A conversation transcript is a
record of thinking in progress, full of abandoned approaches and
corrections that were later made. Retrieving them as equals lets a model
present a discarded hypothesis as settled. Transcripts live in their own
tier, in their own index, excluded from every default retrieval, and
labelled when they do surface.

Nothing here opens a socket. Per §2d nothing logs.
"""

from __future__ import annotations

from app.knowledge.bm25 import Bm25Index, ScoredDocument, build_index, tokenize
from app.knowledge.corpus import (
    DEFAULT_MAX_CHUNK_CHARS,
    KnowledgeChunk,
    TrustTier,
    chunk_markdown,
    chunk_plain_text,
    iter_skill_files,
    load_markdown_file,
    load_skill_corpus,
    parse_frontmatter,
)
from app.knowledge.index import (
    DEFAULT_TRANSCRIPT_WEIGHT,
    KnowledgeBase,
    Retrieved,
    to_prompt_context,
)

__all__ = [
    "DEFAULT_MAX_CHUNK_CHARS",
    "DEFAULT_TRANSCRIPT_WEIGHT",
    "Bm25Index",
    "KnowledgeBase",
    "KnowledgeChunk",
    "Retrieved",
    "ScoredDocument",
    "TrustTier",
    "build_index",
    "chunk_markdown",
    "chunk_plain_text",
    "iter_skill_files",
    "load_markdown_file",
    "load_skill_corpus",
    "parse_frontmatter",
    "to_prompt_context",
    "tokenize",
]
