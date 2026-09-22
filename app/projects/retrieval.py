"""Retrieval over a project workspace's extracted documents.

A workspace is not a knowledge base of reviewed reference material, and
it is not a chat transcript. It is evidence: the documents an analyst
loaded because a claim turns on them. This module is where that
distinction is enforced, which is why it lives under ``app/projects``
rather than inside ``app/knowledge`` — the knowledge package indexes
*this tool's own* curated material, and a claimant's exhibit is not
that.

**Why retrieve at all rather than send the workspace.**

``app/chat/conversation.py`` enforces a character budget on everything
sent to a model, and a workspace is exactly the thing that breaks a
naive budget: twenty exhibits at forty thousand characters each do not
fit, and truncating them in load order means the twentieth document is
never seen and the analyst is never told which one lost. BM25 over the
workspace answers the question actually being asked — which passages
bear on this message — and what does not fit is *declared*, not
dropped in silence.

**Why lexical retrieval.** The same reason
``app/knowledge/__init__.py`` gives, and it binds harder here: building
an embedding index over a CUI exhibit by calling a hosted embedding API
**is** the export that ``cui-compliance-constraints §2a`` forbids. BM25
runs in the standard library on the analyst's own machine. Nothing in
this module opens a socket.

**The index is rebuilt, not mutated.** A workspace is small — tens of
documents — and a cached index that has silently diverged from the
files on disk is a forensic defect, not a performance win. The cache
below is keyed on the project's ``updated_at`` *and* its document
count, so adding or removing a document invalidates it by construction
rather than by remembering to call something.
"""

from __future__ import annotations

import threading

from app.chat.conversation import NO_RETRIEVAL_MATCH_DECLARATION
from app.costelements import CatalogError, assess, load_catalog
from app.costelements import render as render_coverage
from app.knowledge.corpus import TrustTier, chunk_plain_text
from app.knowledge.index import KnowledgeBase, to_prompt_context
from app.projects.store import ProjectStore, StoredDocument

DEFAULT_RETRIEVAL_LIMIT = 6
"""Passages pulled from a workspace for one message.

Enough that a question spanning two exhibits sees both; few enough that
the workspace cannot crowd out the conversation it is meant to support.
The character budget is the binding constraint in any case — this bound
only stops the renderer being handed work it will throw away.
"""

_CACHE_LIMIT = 8
"""Workspaces whose indices are held at once. Bounded because an index
holds extracted CUI text in process memory, and an unbounded cache of
that is a leak with a compliance consequence rather than only a
performance one."""


def index_documents(documents: tuple[StoredDocument, ...]) -> KnowledgeBase:
    """Build a searchable base over one workspace's extracted text.

    Empty extractions are skipped rather than indexed. A document that
    yielded no text cannot match a query, and indexing it would let a
    scanned PDF appear to have been searched when nothing in it ever
    was. ``render_context`` names those documents separately instead,
    so the analyst learns the file contributed nothing.
    """
    chunks = []
    for document in documents:
        if document.is_empty:
            continue
        chunks.extend(
            chunk_plain_text(
                document.text,
                source_id=document.source_name,
                source_path=document.document_id,
                tier=TrustTier.PROJECT,
            )
        )
    return KnowledgeBase(chunks)


class _IndexCache:
    """Process-wide, bounded, keyed on observable workspace state."""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[tuple[str, int], KnowledgeBase]] = {}
        self._lock = threading.Lock()

    def get(
        self, project_id: str, stamp: tuple[str, int]
    ) -> KnowledgeBase | None:
        with self._lock:
            found = self._entries.get(project_id)
        if found is None or found[0] != stamp:
            return None
        return found[1]

    def put(
        self, project_id: str, stamp: tuple[str, int], base: KnowledgeBase
    ) -> None:
        with self._lock:
            self._entries[project_id] = (stamp, base)
            while len(self._entries) > _CACHE_LIMIT:
                self._entries.pop(next(iter(self._entries)))

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_CACHE = _IndexCache()


def clear_cache() -> None:
    """Drop every cached index. Called by tests; safe at any time."""
    _CACHE.clear()


def _coverage_note(documents: tuple[StoredDocument, ...]) -> str:
    """Which expected cost elements appear by name in this workspace.

    **The one question no amount of reading answers.** Retrieval and a
    map-reduce pass share a blind spot — a missing element of cost is in
    none of the documents, so nothing that reads them can find it. Only
    comparison against a list of what should be there can, and that list
    is :mod:`app.costelements`.

    Included on every message rather than only on questions that sound
    like completeness questions, because guessing intent from wording is
    how an analyst asking "is anything wrong here" silently gets a
    narrower answer than they asked for. It costs on the order of a
    kilobyte against a multi-million-character budget.

    A broken operator catalog is **reported, never silently replaced**
    with the generic one: a tool that quietly reverted would check
    against the wrong list while the operator believed theirs was in
    force, and would say so in good faith.
    """
    readable = {
        document.source_name: document.text
        for document in documents
        if not document.is_empty
    }
    if not readable:
        return ""

    try:
        catalog = load_catalog()
    except CatalogError as exc:
        return (
            f"[Cost-element coverage was not checked: {exc} No conclusion "
            f"about missing elements can be drawn from this conversation.]"
        )

    return render_coverage(assess(catalog, readable))


def render_context(
    store: ProjectStore,
    project_id: str,
    query: str,
    max_chars: int | None,
    *,
    limit: int = DEFAULT_RETRIEVAL_LIMIT,
) -> str:
    """Render the workspace passages bearing on ``query``, within budget.

    Returns ``""`` when there is nothing to say — no such project, no
    documents, no budget, or no match. Every other outcome is stated in
    the text, including the two that a silent renderer would hide: that
    a document in the workspace yielded no extractable text, and that
    passages were cut for length.
    """
    if max_chars is not None and max_chars <= 0:
        return ""

    try:
        project = store.get(project_id)
    except ValueError:
        project = None

    if project is None:
        # The workspace was deleted, or the id is malformed and came
        # from a client that has drifted. Either way this conversation
        # still names it, and the model must be told the material it
        # was going to be given is not there. Returning "" would let it
        # answer as though the workspace had been consulted and found
        # to contain nothing, which is a different and false claim.
        return (
            "[The project workspace selected for this conversation could "
            "not be read — it has been deleted, or its identifier is no "
            "longer valid. No workspace material is shown. Answer only "
            "from what is shown.]"
        )

    documents = store.list_documents(project_id)
    if not documents:
        return ""

    stamp = (project.updated_at, len(documents))
    base = _CACHE.get(project_id, stamp)
    if base is None:
        base = index_documents(documents)
        _CACHE.put(project_id, stamp, base)

    header = (
        f"Reference material from the project workspace "
        f"\"{project.name}\" follows. It is the analyst's own evidence, "
        f"not this tool's reference documentation: quote it with its "
        f"citation and do not treat it as authority. Do not infer "
        f"values it does not state."
    )

    unreadable = [d.source_name for d in documents if d.is_empty]
    notes: list[str] = []
    if unreadable:
        notes.append(
            f"[{len(unreadable)} document(s) in this workspace yielded no "
            f"extractable text and were not searched: "
            f"{', '.join(sorted(unreadable))}. A question about their "
            f"contents cannot be answered from them.]"
        )

    coverage = _coverage_note(documents)
    if coverage:
        notes.append(coverage)

    hits = base.search(query, limit=limit, tiers=[TrustTier.PROJECT])
    fixed = len(header) + sum(len(note) + 2 for note in notes)
    body = to_prompt_context(
        hits,
        max_chars=None if max_chars is None else max(max_chars - fixed, 0),
    )

    if not body and not notes:
        return ""

    if not body:
        # The workspace has something to say — coverage, or a document
        # that yielded no text — but retrieval matched nothing. Before
        # cost-element coverage existed, returning a non-empty block in
        # this case was impossible, so the caller's own declaration
        # covered it. Now it is reachable, and omitting the declaration
        # here reintroduces exactly the silence §8.1v closed: the model
        # would see workspace material and infer the workspace had been
        # searched against the question.
        notes.append(NO_RETRIEVAL_MATCH_DECLARATION)

    return "\n\n".join([header, *notes, body]).strip()


__all__ = [
    "DEFAULT_RETRIEVAL_LIMIT",
    "clear_cache",
    "index_documents",
    "render_context",
]
