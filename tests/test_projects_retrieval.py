"""Retrieval over a project workspace.

Three of these cover failures that were found by building the feature
and watching it not work, rather than by imagining what might go wrong,
and they are the reason this file exists rather than a couple of
assertions bolted onto the store's tests:

* A ``KnowledgeBase`` holding only project chunks returns **nothing**
  from a default ``search()``, because the default tier is curated. The
  call succeeds, the list is empty, and from the call site that is
  indistinguishable from a workspace with no matching text. It was
  caught here; without ``test_default_search_cannot_see_the_project_tier``
  nothing would catch it again.
* ``chunk_markdown`` reads a line beginning ``# `` as a section heading.
  Extracted schedule text is full of them, and the result is a citation
  under a heading the analyst never wrote.
* A workspace deleted out from under a live conversation must be
  *declared* to the model, not silently skipped.
"""

from __future__ import annotations

import pathlib

import pytest

from app.knowledge.corpus import TrustTier, chunk_plain_text
from app.knowledge.index import KnowledgeBase, to_prompt_context
from app.projects.retrieval import (
    clear_cache,
    index_documents,
    render_context,
)
from app.projects.store import ProjectStore, StoredDocument


@pytest.fixture(autouse=True)
def _clean_cache() -> None:
    clear_cache()


@pytest.fixture()
def store(tmp_path: pathlib.Path) -> ProjectStore:
    return ProjectStore(tmp_path / "projects")


def _document(
    text: str, name: str = "exhibit.pdf", document_id: str = "a" * 32
) -> StoredDocument:
    return StoredDocument(
        document_id=document_id,
        source_name=name,
        kind="pdf",
        text=text,
        digest="0" * 64,
        added_at="2026-09-22T00:00:00+00:00",
    )


# ---------------------------------------------------------------------------
# chunking
# ---------------------------------------------------------------------------


def test_a_hash_line_in_extracted_text_is_not_read_as_a_heading():
    """An XER task code must not become a fabricated section title."""
    chunks = chunk_plain_text("# 1200 install piles\nbody text", "sched.xer")
    assert len(chunks) == 1
    assert chunks[0].heading_trail == ("extracted text",)
    assert "# 1200 install piles" in chunks[0].text


def test_citation_does_not_repeat_the_filename():
    chunk = chunk_plain_text("body", "sched.xer")[0]
    assert chunk.citation == "sched.xer › extracted text"


def test_same_named_documents_get_distinct_chunk_ids():
    """Two revisions of one filename is the ordinary case, not the odd one."""
    first = chunk_plain_text("same text", "schedule.xlsx", "id-one")[0]
    second = chunk_plain_text("same text", "schedule.xlsx", "id-two")[0]
    assert first.chunk_id != second.chunk_id


def test_empty_text_yields_no_chunks():
    assert chunk_plain_text("   \n  ", "blank.pdf") == []


# ---------------------------------------------------------------------------
# tier isolation — the silent-empty-result trap
# ---------------------------------------------------------------------------


def test_default_search_cannot_see_the_project_tier():
    """Regression guard for the trap that makes retrieval look like a miss.

    ``search()`` defaults to the curated tier. A base built only from a
    workspace therefore answers every default query with ``[]`` — not an
    error, just nothing — and a caller that forgot ``tiers=`` sees a
    workspace that appears to contain no matches. This asserts the
    default really is blind, so the explicit argument in
    ``render_context`` cannot be "simplified" away by someone who
    assumes it is redundant.
    """
    base = KnowledgeBase(chunk_plain_text("float consumed on task 1200", "a.pdf"))
    assert base.search("float") == []
    assert len(base.search("float", tiers=[TrustTier.PROJECT])) == 1


def test_project_passages_are_marked_as_evidence_not_as_superseded_drafts():
    base = KnowledgeBase(chunk_plain_text("float consumed", "a.pdf"))
    hits = base.search("float", tiers=[TrustTier.PROJECT])
    rendered = to_prompt_context(hits)
    assert "PROJECT DOCUMENT" in rendered
    assert "analyst-supplied evidence" in rendered
    # The wording the old conditional would have produced, and which is
    # wrong for a claimant's exhibit.
    assert "may be superseded" not in rendered


def test_curated_and_transcript_markers_are_unchanged():
    """The marker map must not have altered the two tiers that predate it."""
    from app.knowledge.corpus import chunk_markdown

    curated = KnowledgeBase(
        chunk_markdown("# H\nfloat", "skill", "p", TrustTier.CURATED)
    )
    assert "[skill › H]\nfloat" in to_prompt_context(curated.search("float"))

    transcript = KnowledgeBase(
        chunk_markdown("# H\nfloat", "chat", "p", TrustTier.TRANSCRIPT)
    )
    rendered = to_prompt_context(
        transcript.search("float", tiers=[TrustTier.TRANSCRIPT])
    )
    assert "[TRANSCRIPT — unreviewed, may be superseded]" in rendered


# ---------------------------------------------------------------------------
# indexing
# ---------------------------------------------------------------------------


def test_documents_that_extracted_nothing_are_not_indexed():
    base = index_documents((_document(""), _document("float", "b.pdf", "b" * 32)))
    assert base.count(TrustTier.PROJECT) == 1


# ---------------------------------------------------------------------------
# render_context
# ---------------------------------------------------------------------------


def test_render_context_returns_cited_passages(store: ProjectStore):
    project = store.create("Claim 14")
    store._write_document(project.project_id, _document("float consumed on task 1200"))

    rendered = render_context(store, project.project_id, "float", 10_000)

    assert "Claim 14" in rendered
    assert "exhibit.pdf" in rendered
    assert "float consumed on task 1200" in rendered
    assert "not this tool's reference documentation" in rendered


def test_a_deleted_workspace_is_declared_rather_than_skipped(store: ProjectStore):
    """Silence would let the model answer as though it had looked."""
    rendered = render_context(store, "f" * 32, "float", 10_000)
    assert "could not be read" in rendered
    assert "Answer only from what is shown" in rendered


def test_a_malformed_identifier_is_declared_not_raised(store: ProjectStore):
    rendered = render_context(store, "not-a-hex-id", "float", 10_000)
    assert "could not be read" in rendered


def test_unreadable_documents_are_named(store: ProjectStore):
    project = store.create("Claim 14")
    store._write_document(project.project_id, _document("", "scanned.pdf"))
    store._write_document(
        project.project_id, _document("float", "readable.pdf", "b" * 32)
    )

    rendered = render_context(store, project.project_id, "float", 10_000)
    assert "scanned.pdf" in rendered
    assert "yielded no extractable text" in rendered


def test_zero_budget_renders_nothing(store: ProjectStore):
    project = store.create("Claim 14")
    store._write_document(project.project_id, _document("float"))
    assert render_context(store, project.project_id, "float", 0) == ""


def test_an_empty_workspace_renders_nothing(store: ProjectStore):
    project = store.create("Empty")
    assert render_context(store, project.project_id, "float", 10_000) == ""


def test_truncation_is_declared_and_the_budget_is_respected(store: ProjectStore):
    project = store.create("Big")
    for index in range(6):
        store._write_document(
            project.project_id,
            _document(
                "float " + ("padding " * 900), f"ex{index}.pdf", f"{index:032x}"
            ),
        )

    budget = 4_000
    rendered = render_context(store, project.project_id, "float", budget)

    assert "TRUNCATED" in rendered
    # The header and notes are costed against the budget too, so the
    # whole rendered block stays within it rather than only its body.
    assert len(rendered) <= budget


def test_adding_a_document_invalidates_the_cached_index(store: ProjectStore):
    """A cache keyed on something that does not move is a stale-data bug."""
    project = store.create("Claim 14")
    store._write_document(project.project_id, _document("float consumed"))
    assert "float consumed" in render_context(
        store, project.project_id, "float", 10_000
    )

    store._write_document(
        project.project_id, _document("concurrent delay", "second.pdf", "b" * 32)
    )
    rendered = render_context(store, project.project_id, "concurrent", 10_000)
    assert "concurrent delay" in rendered


# ---------------------------------------------------------------------------
# stemming — the miss that became the critical path
# ---------------------------------------------------------------------------


def test_an_inflected_exhibit_answers_the_root_question():
    """The defect this file exists to keep fixed.

    Measured 2026-09-22 before the fix: an exhibit reading "delayed"
    returned **nothing at all** for `delay`, `delays` or `delaying`,
    identically across `.xlsx` and `.pdf` — it was never a format
    problem. It was tolerable while whole documents rode in the prompt
    anyway; it stopped being tolerable when the budgets were uncapped
    and retrieval became the only way to use a large corpus.
    """
    from app.knowledge.bm25 import tokenize

    document = tokenize("the contractor delayed the pour")
    for question in ("delay", "delays", "delaying", "delayed"):
        query = tokenize(question)
        assert set(query) & set(document), f"{question!r} still misses 'delayed'"


def test_the_surface_form_survives_alongside_the_stem():
    """Stem *as well as*, never *instead of*.

    Replacing the surface form would make `pricing` and `priced`
    indistinguishable in the index. In a corpus where the difference
    between a price and the act of pricing is the point, that is a real
    loss — and it would also stop an exact-word query outscoring a
    merely-same-root one.
    """
    from app.knowledge.bm25 import tokenize

    tokens = tokenize("pricing")
    assert "pricing" in tokens, "the word the author actually wrote was discarded"
    assert "price" in tokens, "no stem was emitted"


def test_a_word_that_stems_to_itself_is_not_emitted_twice():
    """Doubling a term silently doubles its BM25 term frequency."""
    from app.knowledge.bm25 import tokenize

    assert tokenize("pour").count("pour") == 1


def test_digits_and_short_tokens_are_left_alone():
    """Stemming an identifier is noise at best and corruption at worst."""
    from app.knowledge.bm25 import tokenize

    assert tokenize("2026") == ["2026"]
    assert tokenize("cp 012") == ["cp", "012"]


def test_retrieval_survives_the_stemmer_being_absent():
    """An optional package must never take the search index down.

    Degrades to exact-token matching — worse than with it, identical to
    the behaviour that shipped before it, and emphatically not an
    exception thrown from the middle of a query.
    """
    import app.knowledge.bm25 as bm25

    saved_stemmer, saved_flag = bm25._STEMMER, bm25._STEMMER_RESOLVED
    bm25._STEMMER, bm25._STEMMER_RESOLVED = None, True
    try:
        tokens = bm25.tokenize("the contractor delayed the pour")
    finally:
        bm25._STEMMER, bm25._STEMMER_RESOLVED = saved_stemmer, saved_flag

    assert tokens == ["contractor", "delayed", "pour"]
