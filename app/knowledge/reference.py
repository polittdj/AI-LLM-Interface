"""The curated library, offered to the chat when a question is about method.

:class:`~app.knowledge.index.KnowledgeBase` could always search the skill
files, and nothing in the chat asked it to: until 2026-12-25 its only callers
were its own tests. A question such as "is this concurrent delay" was answered
from whatever the model happened to know.

**Only for a question that names a method term.** The chat is a general
interface (operator ruling, 2026-09-22, ``app.routes.chat.SYSTEM_PROMPT``).
BM25 returns its best match for any question at all, so without
:data:`METHOD_TERMS` a question about a price list would carry a page on DCMA
thresholds.

**Only the subject-matter files.** Two of the skills and ``BUILD-PLAN.md`` tell
a developer how to build this tool. They are curated and they are not reference
for an analyst, so :data:`REFERENCE_SKILLS` names what may be sent instead of
taking whatever the folder holds.

**The passages are labelled as method, not as evidence.** They are full of
thresholds and worked examples. A model that takes one for a figure from the
analyst's schedule has invented a result, so :data:`HEADER` says what they are
in the same message that carries them.

The search is local, as in the rest of this package. The passages go where the
question goes, through the same gate and into the same audit trail.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from app.knowledge.bm25 import tokenize
from app.knowledge.corpus import load_skill_corpus
from app.knowledge.index import KnowledgeBase, to_prompt_context

SKILLS_DIR = Path(__file__).resolve().parents[2] / ".claude" / "skills"

REFERENCE_SKILLS: frozenset[str] = frozenset(
    {
        "acumen-reference",
        "dcma-14-point-assessment",
        "driving-slack-and-paths",
        "forensic-delay-and-evidence",
        "forensic-manipulation-patterns",
        "nasa-program-project-governance",
        "nasa-schedule-management",
    }
)
"""Skills an analyst's question may draw on, by name."""

MAX_PASSAGES = 3
MAX_CHARS = 8_000
"""Small beside an attached schedule, which can be several hundred thousand
characters. The reference is there to explain the question, not to compete with
the file it is asked about."""

HEADER = (
    "Method reference from this tool's own library follows. It explains terms, "
    "checks and methods. It says nothing about the analyst's files. Every figure "
    "in it is a published threshold, a formula or a made-up example, so never "
    "report one as a result. Cite the name in brackets when you rely on a "
    "passage. If the contract or an attached document sets a different rule, "
    "say so and use that one."
)

_NOT_REFERENCE = re.compile(
    r"purpose|cross-skill|references$|inferred content|does not cover", re.IGNORECASE
)
"""Sections that manage the skill file and hold nothing an analyst asked for."""

METHOD_TERMS = re.compile(
    r"""\b(?:
        dcma | decm | acumen | 14[\s-]point
      | bei | cpli | cei | hmi | tfci | spi\(?t\)? | tcpi | eac | jcl
      | (?:total|free|negative|high)?\s*(?:float|slack(?!\s+(?:channel|message|workspace)))
      | critical[\s-]path | driving[\s-]path | near[\s-]critical | longest\s+path
      | leads?\s+and\s+lags? | hard\s+constraints? | out[\s-]of[\s-]sequence
      | rebaselin\w* | re-baselin\w* | baseline\s+(?:execution|change|edit|tamper)\w*
      | schedule\s+(?:margin|risk|health|quality|manipulation|assessment)
      | rolling[\s-]wave | bow\s+wave | merge\s+bias | earned\s+(?:schedule|value)
      | delay\s+(?:analysis|claims?|methods?)
      | (?:concurrent|excusable|compensable|critical)\s+delays?
      | concurrency | pacing | time\s+impact | fragnets? | windows?\s+analysis
      | as[\s-](?:planned|built)(?!\s+(?:drawing|document|survey))
      | but[\s-]for | forensic\w* | manipulat\w* | tamper\w*
      | gao | key\s+decision\s+points? | kdps? | standing\s+review\s+board
      | life[\s-]cycle\s+reviews? | agency\s+baseline\s+commitment
    )\b""",
    re.IGNORECASE | re.VERBOSE,
)
"""Words that make a question one about scheduling method.

"Baseline" alone is not here, nor are "delay", "critical" and "lag": they turn
up in questions about any contract or price list.
"""


@lru_cache(maxsize=4)
def reference_base(skills_dir: Path = SKILLS_DIR) -> KnowledgeBase:
    """The analyst-facing part of the library, read once for each run."""
    return KnowledgeBase(
        chunk
        for chunk in load_skill_corpus(skills_dir)
        if chunk.source_id in REFERENCE_SKILLS
        and not _NOT_REFERENCE.search(chunk.heading_trail[-1])
    )


def render_reference(question: str, skills_dir: Path = SKILLS_DIR) -> str:
    """Passages bearing on a question about method, or ``""`` for any other.

    Nothing is said when there is nothing to show. Unlike a workspace, which
    the analyst chose and must be told about, this library was never promised.
    """
    named = {
        token
        for term in METHOD_TERMS.finditer(question)
        for token in tokenize(term.group())
    }
    if not named:
        return ""
    # The whole question ranks the passages, because "collapsed" is what tells
    # one as-built method from another. But a passage has to hold a word of the
    # term asked about: "what happens at a KDP" once led with a table on delay
    # methods, on the strength of "happened".
    ranked = reference_base(skills_dir).search(question, limit=MAX_PASSAGES * 5)
    hits = [
        hit for hit in ranked if named & set(tokenize(hit.chunk.indexable_text))
    ][:MAX_PASSAGES]
    if not hits:
        return ""
    return f"{HEADER}\n\n{to_prompt_context(hits, max_chars=MAX_CHARS)}"


__all__ = [
    "HEADER",
    "MAX_CHARS",
    "MAX_PASSAGES",
    "METHOD_TERMS",
    "REFERENCE_SKILLS",
    "SKILLS_DIR",
    "reference_base",
    "render_reference",
]
