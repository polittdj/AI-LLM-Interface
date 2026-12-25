"""Tests for the local knowledge base.

The end-to-end tests run against the repository's real skill files
rather than fixtures. A retrieval layer that scores well on synthetic
documents and returns the wrong skill for "what is the BEI threshold"
is worthless, and only the real corpus can catch that.

No network. Retrieval is pure local computation by construction.
"""

from __future__ import annotations

import pathlib

import pytest

from app.knowledge import (
    Bm25Index,
    KnowledgeBase,
    KnowledgeChunk,
    TrustTier,
    chunk_markdown,
    iter_skill_files,
    load_skill_corpus,
    parse_frontmatter,
    to_prompt_context,
    tokenize,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / ".claude" / "skills"


# ---------------------------------------------------------------------------
# Tokenization
# ---------------------------------------------------------------------------


def test_compound_terms_emit_both_joined_and_split_forms():
    """'dcma-14' and 'dcma 14' must both retrieve the same material."""
    tokens = tokenize("DCMA-14 assessment")
    assert "dcma-14" in tokens
    assert "dcma" in tokens
    assert "14" in tokens


def test_slash_separated_relationship_types_are_split():
    tokens = tokenize("FS/SS/FF/SF counts")
    assert "fs/ss/ff/sf" in tokens
    for part in ("fs", "ss", "ff", "sf"):
        assert part in tokens


def test_stopwords_are_dropped_and_case_is_folded():
    tokens = tokenize("The FLOAT of the Activity")
    assert "the" not in tokens
    assert "of" not in tokens
    assert "float" in tokens
    assert "activity" in tokens


def test_tokenize_handles_empty_and_punctuation_only_input():
    assert tokenize("") == []
    assert tokenize("--- ... ///") == []


# ---------------------------------------------------------------------------
# BM25
# ---------------------------------------------------------------------------


def test_bm25_ranks_the_document_that_actually_discusses_the_term():
    index = Bm25Index()
    index.add_text("total float and free float on the critical path")
    index.add_text("resource levelling and assignment units")
    index.add_text("float float float float")

    hits = index.search("float")
    assert hits[0].doc_id == 2
    assert {hit.doc_id for hit in hits} == {0, 2}


def test_bm25_idf_is_never_negative():
    """The classical IDF goes negative past 50% document frequency."""
    index = Bm25Index()
    for _ in range(10):
        index.add_text("schedule")
    assert index._idf("schedule") >= 0.0

    hits = index.search("schedule")
    assert hits
    assert all(hit.score > 0 for hit in hits)


def test_bm25_results_are_stable_across_identical_calls():
    index = Bm25Index()
    for _ in range(5):
        index.add_text("identical body text")
    first = [hit.doc_id for hit in index.search("identical")]
    second = [hit.doc_id for hit in index.search("identical")]
    assert first == second == sorted(first)


def test_bm25_empty_query_and_empty_index_return_nothing():
    assert Bm25Index().search("anything") == []
    index = Bm25Index()
    index.add_text("content")
    assert index.search("") == []
    assert index.search("termthatdoesnotappear") == []


def test_bm25_reports_corpus_statistics():
    index = Bm25Index()
    index.add_text("one two three")
    index.add_text("four five")
    assert index.document_count == 2
    assert index.average_length == 2.5
    assert index.vocabulary_size == 5


# ---------------------------------------------------------------------------
# Frontmatter and chunking
# ---------------------------------------------------------------------------


def test_frontmatter_is_parsed_and_stripped():
    fields, body = parse_frontmatter(
        "---\nname: my-skill\ndescription: Does a thing.\n---\n# Title\n\nBody.\n"
    )
    assert fields == {"name": "my-skill", "description": "Does a thing."}
    assert body.startswith("# Title")


def test_frontmatter_continuation_lines_are_folded():
    fields, _ = parse_frontmatter(
        "---\ndescription: A long description that\n  wraps onto another line.\n---\nx\n"
    )
    assert fields["description"] == "A long description that wraps onto another line."


def test_absent_frontmatter_leaves_the_body_untouched():
    fields, body = parse_frontmatter("# Just a heading\n")
    assert fields == {}
    assert body == "# Just a heading\n"


def test_chunking_carries_the_full_heading_trail():
    chunks = chunk_markdown(
        "# Doc\n\nIntro.\n\n## Section\n\nAlpha.\n\n### Sub\n\nBeta.\n",
        source_id="s",
        source_path="/tmp/s.md",
    )
    trails = [chunk.heading_trail for chunk in chunks]
    assert ("Doc",) in trails
    assert ("Doc", "Section") in trails
    assert ("Doc", "Section", "Sub") in trails


def test_a_deeper_heading_does_not_inherit_a_sibling_trail():
    chunks = chunk_markdown(
        "# D\n\n## A\n\na\n\n### A1\n\na1\n\n## B\n\nb\n",
        source_id="s",
        source_path="p",
    )
    by_text = {chunk.text: chunk.heading_trail for chunk in chunks}
    assert by_text["a1"] == ("D", "A", "A1")
    assert by_text["b"] == ("D", "B"), "trail leaked from the previous section"


def test_preamble_before_any_heading_is_kept():
    chunks = chunk_markdown("Leading prose.\n\n# Later\n\nBody.\n", "s", "p")
    assert any(chunk.text == "Leading prose." for chunk in chunks)


def test_oversized_sections_split_and_report_their_parts():
    body = "\n\n".join(["paragraph " * 40] * 20)
    chunks = chunk_markdown(f"# T\n\n{body}\n", "s", "p", max_chars=500)
    assert len(chunks) > 1
    assert all(chunk.part_count == len(chunks) for chunk in chunks)
    assert [chunk.part for chunk in chunks] == list(range(1, len(chunks) + 1))
    assert "[1/" in chunks[0].citation


def test_chunk_ids_are_deterministic_and_distinct():
    source = "# T\n\n## A\n\na\n\n## B\n\nb\n"
    first = chunk_markdown(source, "s", "p")
    second = chunk_markdown(source, "s", "p")
    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
    assert len({c.chunk_id for c in first}) == len(first)


def test_indexable_text_includes_the_heading_trail():
    chunk = KnowledgeChunk(
        chunk_id="x",
        source_id="s",
        source_path="p",
        tier=TrustTier.CURATED,
        heading_trail=("Doc", "Negative Float"),
        text="Body that never repeats the phrase.",
    )
    assert "Negative Float" in chunk.indexable_text


# ---------------------------------------------------------------------------
# The real corpus
# ---------------------------------------------------------------------------


def test_every_skill_directory_is_discovered():
    found = {path.parent.name for path in iter_skill_files(SKILLS_DIR)}
    assert len(found) == 9, f"expected 9 skills, found {sorted(found)}"
    assert "cui-compliance-constraints" in found
    assert "dcma-14-point-assessment" in found


def test_skills_are_cited_by_name_not_by_filename():
    """Every SKILL.md shares a filename; citations must not."""
    chunks = load_skill_corpus(SKILLS_DIR)
    source_ids = {chunk.source_id for chunk in chunks}
    assert "SKILL" not in source_ids
    assert "cui-compliance-constraints" in source_ids
    assert len(source_ids) == 9


def test_missing_skills_directory_yields_an_empty_corpus_not_an_error():
    assert load_skill_corpus(pathlib.Path("/nonexistent/skills")) == []
    assert list(iter_skill_files(pathlib.Path("/nonexistent"))) == []


@pytest.fixture(scope="module")
def knowledge_base() -> KnowledgeBase:
    return KnowledgeBase.from_repository(REPO_ROOT)


def test_repository_base_indexes_the_skills_and_build_plan(knowledge_base):
    assert knowledge_base.chunk_count > 100
    sources = knowledge_base.sources(TrustTier.CURATED)
    assert "cui-compliance-constraints" in sources
    assert any("BUILD-PLAN" in source for source in sources)


@pytest.mark.parametrize(
    ("query", "expected_source"),
    [
        ("DCMA 14 point BEI baseline execution index", "dcma-14-point-assessment"),
        ("may schedule data be sent to a cloud API", "cui-compliance-constraints"),
        ("win32com COM automation zombie process", "mpp-parsing-com-automation"),
        ("driving path total slack free slack focus point", "driving-slack-and-paths"),
        ("constraint injection float inflation across versions",
         "forensic-manipulation-patterns"),
        ("key decision point life cycle review KDP", "nasa-program-project-governance"),
        ("DECM tripwire metric formula Acumen", "acumen-reference"),
        ("time impact analysis fragnet concurrent delay", "forensic-delay-and-evidence"),
    ],
)
def test_real_queries_retrieve_the_right_skill(
    knowledge_base, query: str, expected_source: str
):
    """The test that matters: does it return the correct reference?"""
    hits = knowledge_base.search(query, limit=5)
    assert hits, f"no hits for {query!r}"
    retrieved = [hit.chunk.source_id for hit in hits]
    assert expected_source in retrieved, (
        f"{query!r} returned {retrieved}, expected {expected_source!r} among them"
    )


def test_every_hit_carries_a_traceable_citation(knowledge_base):
    for hit in knowledge_base.search("negative float threshold", limit=5):
        assert "›" in hit.citation
        assert hit.chunk.source_path
        assert hit.chunk.source_id in hit.citation


# ---------------------------------------------------------------------------
# Trust tiers
# ---------------------------------------------------------------------------


def _chunk(text: str, tier: TrustTier, source: str = "src") -> KnowledgeChunk:
    return KnowledgeChunk(
        chunk_id=f"{source}-{tier.value}-{abs(hash(text)) % 10**8}",
        source_id=source,
        source_path=f"/tmp/{source}",
        tier=tier,
        heading_trail=("Doc",),
        text=text,
    )


def test_transcripts_are_excluded_from_retrieval_by_default():
    base = KnowledgeBase(
        [
            _chunk("float is computed by the engine", TrustTier.CURATED, "skill"),
            _chunk("float float float float float", TrustTier.TRANSCRIPT, "chat"),
        ]
    )
    hits = base.search("float")
    assert [hit.chunk.source_id for hit in hits] == ["skill"]
    assert all(hit.tier is TrustTier.CURATED for hit in hits)


def test_transcripts_surface_only_when_explicitly_requested():
    base = KnowledgeBase(
        [
            _chunk("float is computed by the engine", TrustTier.CURATED, "skill"),
            _chunk("float float float float float", TrustTier.TRANSCRIPT, "chat"),
        ]
    )
    hits = base.search("float", include_transcripts=True)
    assert {hit.chunk.source_id for hit in hits} == {"skill", "chat"}


def test_transcript_weight_is_applied_and_reported():
    base = KnowledgeBase([_chunk("float discussion", TrustTier.TRANSCRIPT, "chat")])

    full = base.search("float", include_transcripts=True, transcript_weight=1.0)
    halved = base.search("float", include_transcripts=True, transcript_weight=0.5)

    assert halved[0].weight == 0.5
    assert halved[0].score == pytest.approx(full[0].score * 0.5)


def test_tiers_are_indexed_separately_so_transcripts_cannot_skew_curated_idf():
    curated = [_chunk("rare term appears once", TrustTier.CURATED, "s")]
    base_alone = KnowledgeBase(curated)
    base_with_noise = KnowledgeBase(
        [*curated, *[_chunk("rare term", TrustTier.TRANSCRIPT, "c") for _ in range(20)]]
    )

    alone = base_alone.search("rare")[0].score
    with_noise = base_with_noise.search("rare")[0].score
    assert alone == pytest.approx(with_noise)


def test_counts_and_sources_are_reported_per_tier():
    base = KnowledgeBase(
        [
            _chunk("a", TrustTier.CURATED, "skill"),
            _chunk("b", TrustTier.TRANSCRIPT, "chat"),
        ]
    )
    assert base.count(TrustTier.CURATED) == 1
    assert base.count(TrustTier.TRANSCRIPT) == 1
    assert base.sources(TrustTier.CURATED) == ("skill",)
    assert base.sources() == ("chat", "skill")


def test_empty_base_searches_cleanly():
    assert KnowledgeBase().search("anything") == []
    assert KnowledgeBase().chunk_count == 0


# ---------------------------------------------------------------------------
# Prompt rendering
# ---------------------------------------------------------------------------


def test_prompt_context_labels_every_passage_with_its_citation(knowledge_base):
    rendered = to_prompt_context(knowledge_base.search("critical path", limit=3))
    assert rendered
    assert rendered.count("[") >= 3
    assert "›" in rendered


def test_transcript_passages_are_marked_as_unreviewed():
    base = KnowledgeBase([_chunk("an abandoned idea", TrustTier.TRANSCRIPT, "chat")])
    rendered = to_prompt_context(base.search("abandoned", include_transcripts=True))
    assert "TRANSCRIPT" in rendered
    assert "unreviewed, may be superseded" in rendered


def test_curated_passages_carry_no_warning_marker():
    base = KnowledgeBase([_chunk("a reviewed statement", TrustTier.CURATED, "skill")])
    rendered = to_prompt_context(base.search("reviewed"))
    assert "unreviewed" not in rendered


def test_prompt_context_truncation_is_announced(knowledge_base):
    rendered = to_prompt_context(knowledge_base.search("schedule", limit=8), max_chars=400)
    assert "TRUNCATED" in rendered
    assert len(rendered) < 1200


def test_prompt_context_of_nothing_is_empty():
    assert to_prompt_context([]) == ""
