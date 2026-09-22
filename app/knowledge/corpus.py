"""Markdown corpus loading, heading-scoped chunking, and trust tiers.

Retrieval is only as good as what a hit can be traced back to. Every
chunk here carries its source and its full heading trail, so a citation
reads ``cui-compliance-constraints › 2. Eight Non-Negotiable CUI Rules ›
2a. Schedule file contents never leave the local machine`` rather than
"somewhere in the knowledge base". A claim nobody can check is a claim
nobody should act on, and in a forensic context the output may reach a
client or a tribunal.

Trust tiers exist because the two things being indexed are not the same
kind of material:

* :attr:`TrustTier.CURATED` — the skill files, BUILD-PLAN, and other
  reviewed documents. Written deliberately, edited, and authoritative.
* :attr:`TrustTier.TRANSCRIPT` — imported conversation history. A
  transcript is a record of *thinking*, which means it is full of
  abandoned approaches, mid-stream corrections, and confident wrong
  turns that were later fixed. Indexing it alongside reviewed material
  and retrieving both as equals means a model can surface a discarded
  hypothesis as settled fact. Transcripts are therefore excluded from
  retrieval unless a caller asks for them explicitly.
* :attr:`TrustTier.PROJECT` — extracted text from the documents an
  analyst loaded into a project workspace. This is *evidence*, not
  reference: a claimant's narrative, an owner's correspondence, a
  schedule export. It may be self-serving, superseded, or simply
  wrong, and the tool's job is to quote it accurately rather than to
  believe it. It is therefore neither curated nor a transcript, and
  marking it as either would misdescribe it to the model — as
  authority in the first case, as this tool's own discarded thinking
  in the second.

Per ``cui-compliance-constraints §2a`` indexed content inherits the
classification of its source. Nothing here opens a socket: the index is
built from local files by local computation.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

DEFAULT_MAX_CHUNK_CHARS = 6000
"""Upper bound on one chunk before it is split.

Heading-scoped sections in this corpus average well under this. The
bound exists for the outlier — a section with a long table or a
transcript with no headings at all — so one document cannot displace
everything else in a retrieval window.
"""

_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


class TrustTier(StrEnum):
    """How much weight a retrieved chunk's content should carry."""

    CURATED = "curated"
    TRANSCRIPT = "transcript"
    PROJECT = "project"


@dataclass(frozen=True, slots=True)
class KnowledgeChunk:
    """One retrievable unit of text with full provenance."""

    chunk_id: str
    source_id: str
    source_path: str
    tier: TrustTier
    heading_trail: tuple[str, ...]
    text: str
    part: int = 1
    part_count: int = 1

    @property
    def citation(self) -> str:
        """Human-readable provenance, suitable for a model's citation."""
        trail = " › ".join(self.heading_trail) if self.heading_trail else "(untitled)"
        suffix = f" [{self.part}/{self.part_count}]" if self.part_count > 1 else ""
        return f"{self.source_id} › {trail}{suffix}"

    @property
    def indexable_text(self) -> str:
        """Body plus heading trail, for indexing.

        Headings are repeated into the indexed text on purpose: a
        section titled "Negative Float" should be retrievable by that
        phrase even when the body never repeats it verbatim.
        """
        return "\n".join((*self.heading_trail, self.text))

    def is_curated(self) -> bool:
        return self.tier is TrustTier.CURATED


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Split leading YAML frontmatter from the body.

    A deliberately small parser: the skill files use flat ``key: value``
    frontmatter, and pulling in a YAML dependency to read two fields
    would add an attack surface and an install step for no benefit.
    Continuation lines are folded into the preceding key so a long
    ``description:`` survives intact. Anything more structured is left
    in the body rather than guessed at.
    """
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text

    fields: dict[str, str] = {}
    current: str | None = None

    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        if not line[0].isspace() and ":" in line:
            key, _, value = line.partition(":")
            current = key.strip()
            fields[current] = value.strip()
        elif current is not None:
            fields[current] = f"{fields[current]} {line.strip()}".strip()

    return fields, text[match.end() :]


def _split_oversized(text: str, limit: int) -> list[str]:
    """Split on paragraph boundaries where possible, hard-split otherwise."""
    if len(text) <= limit:
        return [text]

    parts: list[str] = []
    current: list[str] = []
    used = 0

    for paragraph in text.split("\n\n"):
        block = paragraph + "\n\n"
        if used + len(block) > limit and current:
            parts.append("".join(current).rstrip())
            current, used = [], 0
        if len(block) > limit:
            # A single paragraph over the limit (a wide table, a long
            # code block). Hard-split rather than emit an oversized chunk.
            for start in range(0, len(block), limit):
                parts.append(block[start : start + limit].rstrip())
            continue
        current.append(block)
        used += len(block)

    if current:
        parts.append("".join(current).rstrip())

    return [part for part in parts if part.strip()]


def _chunk_id(source_id: str, trail: tuple[str, ...], part: int) -> str:
    digest = hashlib.sha256(
        "\u0000".join((source_id, *trail, str(part))).encode("utf-8")
    ).hexdigest()
    return digest[:16]


def chunk_markdown(
    text: str,
    source_id: str,
    source_path: str,
    tier: TrustTier = TrustTier.CURATED,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
) -> list[KnowledgeChunk]:
    """Split markdown into heading-scoped chunks carrying their trail.

    A section's body runs from its heading to the next heading of the
    same or shallower depth. Prose appearing before any heading becomes
    its own chunk rather than being dropped, since a document's opening
    paragraphs are frequently the part worth retrieving.
    """
    _, body = parse_frontmatter(text)

    sections: list[tuple[tuple[str, ...], list[str]]] = []
    trail: list[str] = []
    current: list[str] = []
    current_trail: tuple[str, ...] = ()

    def flush() -> None:
        if current and any(line.strip() for line in current):
            sections.append((current_trail, list(current)))
        current.clear()

    for line in body.splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            flush()
            depth = len(heading.group(1))
            title = heading.group(2).strip()
            del trail[depth - 1 :]
            trail.append(title)
            current_trail = tuple(trail)
            continue
        current.append(line)

    flush()

    chunks: list[KnowledgeChunk] = []
    for section_trail, lines in sections:
        section_text = "\n".join(lines).strip()
        if not section_text:
            continue
        parts = _split_oversized(section_text, max_chars)
        for position, part_text in enumerate(parts, start=1):
            chunks.append(
                KnowledgeChunk(
                    chunk_id=_chunk_id(source_id, section_trail, position),
                    source_id=source_id,
                    source_path=source_path,
                    tier=tier,
                    heading_trail=section_trail,
                    text=part_text,
                    part=position,
                    part_count=len(parts),
                )
            )

    return chunks


def chunk_plain_text(
    text: str,
    source_id: str,
    source_path: str = "",
    tier: TrustTier = TrustTier.PROJECT,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    heading: str = "extracted text",
) -> list[KnowledgeChunk]:
    """Chunk extracted, non-markdown text under a single heading trail.

    Extracted schedule material is not markdown and must not be parsed
    as though it were. An XER export, a CSV dump and a PDF's text layer
    all routinely carry lines that begin ``# `` — a task code, a column
    header, a numbered note — and :func:`chunk_markdown` reads those as
    section headings. That invents a document structure the source does
    not have and then cites passages under headings the analyst never
    wrote. In a forensic context a fabricated citation is worse than no
    citation, because it is the citation somebody checks.

    The whole body therefore sits under one trail, and that trail says
    what the passage actually is rather than restating the filename:
    ``source_id`` is already the first element of a citation, so a
    trail of ``(source_id,)`` would render ``sched.xer > sched.xer``.
    Oversized text is split on paragraph boundaries by
    :func:`_split_oversized`, and each part carries its ``part`` and
    ``part_count`` so a citation says which piece it came from —
    ``sched.xer > extracted text [2/5]``.

    ``source_path`` is mixed into the chunk id but is not displayed.
    Two files in one workspace may legitimately share a name — two
    revisions of ``schedule.xlsx`` is the ordinary case, not the odd
    one — and ids derived from the display name alone would collide
    between them.
    """
    body = text.strip()
    if not body:
        return []

    trail = (heading,) if heading else ()
    salt = f"{source_path}\x00{source_id}" if source_path else source_id
    parts = _split_oversized(body, max_chars)
    return [
        KnowledgeChunk(
            chunk_id=_chunk_id(salt, trail, position),
            source_id=source_id,
            source_path=source_path,
            tier=tier,
            heading_trail=trail,
            text=part_text,
            part=position,
            part_count=len(parts),
        )
        for position, part_text in enumerate(parts, start=1)
    ]


def load_markdown_file(
    path: Path,
    source_id: str | None = None,
    tier: TrustTier = TrustTier.CURATED,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
) -> list[KnowledgeChunk]:
    """Read and chunk one markdown file.

    ``source_id`` defaults to the skill name in frontmatter when present,
    then to the parent directory name for a ``SKILL.md``, then to the
    file stem — so a skill is cited by its own name rather than by the
    uninformative filename every skill shares.
    """
    text = path.read_text(encoding="utf-8", errors="replace")

    if source_id is None:
        fields, _ = parse_frontmatter(text)
        source_id = fields.get("name") or (
            path.parent.name if path.stem.upper() == "SKILL" else path.stem
        )

    return chunk_markdown(text, source_id, str(path), tier, max_chars)


def iter_skill_files(skills_dir: Path) -> Iterator[Path]:
    """Yield every ``SKILL.md`` under a skills directory, sorted.

    Sorted so index construction is deterministic: ``doc_id`` values are
    assignment-ordered, and an index whose ids shift between runs makes
    a cached retrieval result meaningless.
    """
    if not skills_dir.is_dir():
        return
    for child in sorted(skills_dir.iterdir()):
        candidate = child / "SKILL.md"
        if child.is_dir() and candidate.is_file():
            yield candidate


def load_skill_corpus(
    skills_dir: Path, max_chars: int = DEFAULT_MAX_CHUNK_CHARS
) -> list[KnowledgeChunk]:
    """Load every skill under ``skills_dir`` as curated chunks."""
    chunks: list[KnowledgeChunk] = []
    for path in iter_skill_files(skills_dir):
        chunks.extend(
            load_markdown_file(path, tier=TrustTier.CURATED, max_chars=max_chars)
        )
    return chunks


__all__ = [
    "DEFAULT_MAX_CHUNK_CHARS",
    "KnowledgeChunk",
    "TrustTier",
    "chunk_markdown",
    "chunk_plain_text",
    "iter_skill_files",
    "load_markdown_file",
    "load_skill_corpus",
    "parse_frontmatter",
]
