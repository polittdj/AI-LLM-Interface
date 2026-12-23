"""The question no amount of reading answers.

*Is any element of cost missing?* Retrieval cannot answer it and neither
can a map-reduce pass, because a missing element is in **none** of the
documents — ``HANDOFF.md §8.1x`` recorded that about BM25 and `§8.1ab`
recorded that map-reduce inherits it. Only comparison against a list of
what should be there works.

**The dangerous part of this feature is not the matching, it is the
wording.** "Not found by name" is not "missing": an element may be
present under a name the catalog does not know, priced inside another
element, or in a document the analyst did not load. And the converse is
weaker still — a volume stating *no travel is proposed* contains the
word *travel*. Most of the tests below assert on what the output
**says**, not on what it found, because a correct list under a sentence
that reads as a compliance finding is the failure mode that ends up in
front of a contracting officer.
"""

from __future__ import annotations

import json
import pathlib

import pytest

from app.costelements import (
    CATALOG_PATH_VARIABLE,
    GENERIC_CATALOG,
    Catalog,
    CatalogError,
    CostElement,
    assess,
    catalog_from_mapping,
    load_catalog,
    render,
)

SMALL = Catalog(
    name="Test list",
    elements=(
        CostElement("g_and_a", "G&A", ("general and administrative",)),
        CostElement("fee", "fee", ("profit",)),
        CostElement("fringe", "fringe"),
    ),
)


class TestMatchingIsWholeWord:
    def test_fee_is_not_found_inside_coffee(self) -> None:
        """A checklist reporting false coverage lets a real gap pass."""
        coverage = assess(SMALL, {"a.txt": "coffee and toffee"})
        assert "fee" not in coverage.present_ids

    def test_an_ampersand_term_still_matches(self) -> None:
        r"""``\bG&A\b`` does not mean what it looks like it means.

        ``&`` is not a word character, so a naive word-boundary pattern
        fails on the single most common indirect-rate abbreviation in
        US Government contracting.
        """
        coverage = assess(SMALL, {"a.txt": "G&A rate is 9.2%"})
        assert "g_and_a" in coverage.present_ids

    def test_an_alias_counts(self) -> None:
        """Contractors spell it out; the catalog must not report absence
        because of it."""
        coverage = assess(SMALL, {"a.txt": "General and Administrative 9.2%"})
        assert "g_and_a" in coverage.present_ids

    def test_the_canonical_name_wins_over_an_alias(self) -> None:
        """Found by mutation: nothing pinned which term gets reported.

        ``terms`` lists the canonical name first, so a document using
        both forms is reported under the name the catalog calls it —
        otherwise two documents describing the same element read as two
        different elements in the coverage list.
        """
        coverage = assess(
            SMALL, {"a.txt": "G&A, i.e. General and Administrative, is 9.2%"}
        )
        mention = next(m for m in coverage.mentions if m.element_id == "g_and_a")
        assert mention.term == "G&A"

    def test_matching_ignores_case(self) -> None:
        assert "fringe" in assess(SMALL, {"a.txt": "FRINGE"}).present_ids

    def test_only_the_first_mention_of_an_element_is_kept(self) -> None:
        """Forty mentions of overhead would bury the elements with none."""
        coverage = assess(SMALL, {"a.txt": "fee fee fee fee"})
        assert len([m for m in coverage.mentions if m.element_id == "fee"]) == 1

    def test_the_mention_names_the_document_it_came_from(self) -> None:
        coverage = assess(SMALL, {"VolII.xlsx": "fringe 31%"})
        assert coverage.mentions[0].source == "VolII.xlsx"

    def test_absent_elements_are_listed(self) -> None:
        coverage = assess(SMALL, {"a.txt": "fringe only"})
        assert {e.element_id for e in coverage.absent} == {"g_and_a", "fee"}


class TestTheWordingCannotBeMistakenForAVerdict:
    @pytest.fixture
    def text(self) -> str:
        return render(assess(SMALL, {"a.txt": "fringe 31%"}))

    def test_absence_is_framed_as_a_question_not_a_finding(self, text) -> None:
        assert "NOT FOUND BY NAME" in text
        assert "questions to ask, not findings" in text

    def test_it_names_the_three_innocent_explanations(self, text) -> None:
        """Each is a real reason an element is absent from this list and
        present in the proposal."""
        assert "under a name this list does not know" in text
        assert "priced inside another element" in text
        assert "does not hold" in text

    def test_presence_is_not_claimed_to_mean_priced(self, text) -> None:
        """The converse trap: 'no travel is proposed' contains 'travel'."""
        assert "NOT that it is priced, complete or correct" in text
        assert "no travel is proposed contains the word travel" in text

    def test_a_catalog_with_no_authority_says_so_loudly(self, text) -> None:
        assert "carries no authority" in text
        assert "not a regulation" in text
        assert "nothing below is a compliance finding" in text

    def test_an_authoritative_catalog_attributes_rather_than_asserts(self) -> None:
        """The tool reports what the operator attributed it to. It never
        vouches for the citation itself."""
        catalog = Catalog(
            name="Operator list",
            elements=SMALL.elements,
            authority="FAR 15.408 Table 15-2 (operator-supplied)",
        )
        text = render(assess(catalog, {"a.txt": "fringe"}))
        assert "the operator attributes to" in text
        assert "FAR 15.408 Table 15-2 (operator-supplied)" in text
        assert "carries no authority" not in text


class TestTheShippedCatalogClaimsNothing:
    def test_the_generic_catalog_is_not_authoritative(self) -> None:
        """No regulatory catalog ships with this tool, by decision.

        A fabricated regulatory citation in front of a contracting
        officer is the worst output this application could produce.
        """
        assert GENERIC_CATALOG.is_authoritative is False
        assert GENERIC_CATALOG.authority == ""

    def test_it_still_carries_enough_to_be_useful(self) -> None:
        ids = {e.element_id for e in GENERIC_CATALOG.elements}
        assert {"direct_labor", "overhead", "g_and_a", "fee"} <= ids

    def test_whitespace_authority_does_not_count_as_authority(self) -> None:
        assert Catalog(name="x", elements=(), authority="   ").is_authoritative is False


class TestOperatorCatalogs:
    def test_a_valid_file_is_loaded(self, tmp_path: pathlib.Path) -> None:
        path = tmp_path / "c.json"
        path.write_text(json.dumps({
            "name": "Ours", "authority": "Agency handbook 4.2",
            "elements": [{"id": "x", "name": "Widget cost", "aliases": ["widgets"]}],
        }))
        catalog = load_catalog(str(path))
        assert catalog.name == "Ours"
        assert catalog.is_authoritative
        assert catalog.elements[0].terms == ("Widget cost", "widgets")

    def test_no_path_falls_back_to_the_generic_list(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(CATALOG_PATH_VARIABLE, raising=False)
        assert load_catalog() is GENERIC_CATALOG

    def test_a_missing_file_raises_rather_than_falling_back(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Silently reverting would check against the wrong list while
        the operator believed theirs was in force — and say so in good
        faith."""
        with pytest.raises(CatalogError, match="could not be read"):
            load_catalog(str(tmp_path / "absent.json"))

    def test_malformed_json_raises(self, tmp_path: pathlib.Path) -> None:
        path = tmp_path / "c.json"
        path.write_text("{not json")
        with pytest.raises(CatalogError, match="not valid JSON"):
            load_catalog(str(path))

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ([], "must contain a JSON object"),
            ({"elements": [{"name": "a"}]}, "must carry a 'name'"),
            ({"name": "n"}, "non-empty 'elements'"),
            ({"name": "n", "elements": []}, "non-empty 'elements'"),
            ({"name": "n", "elements": ["x"]}, "is not an object"),
            ({"name": "n", "elements": [{}]}, "has no 'name'"),
            ({"name": "n", "elements": [{"name": "a", "aliases": "b"}]}, "must be a list"),
        ],
    )
    def test_ambiguous_catalogs_are_refused(self, payload, message: str) -> None:
        with pytest.raises(CatalogError, match=message):
            catalog_from_mapping(payload)


class TestItReachesTheModelAndKeepsTheSilenceFix:
    """Wiring, and the regression writing it caused.

    ``§6.8``: an engine with no caller is a defect this repository has
    already recorded once. Coverage is emitted with the workspace block
    in ``app/projects/retrieval.py``.

    Adding it re-broke something. ``§8.1v`` closed a silence where a
    workspace that matched nothing was omitted without comment, and the
    model answered as though the workspace had been searched and found
    empty. The declaration fired when ``render_context`` returned ``""``
    — which coverage made impossible, because there is now always
    something to say. The test below is the one that caught it.
    """

    def test_coverage_reaches_the_prompt(self, client, monkeypatch) -> None:
        from tests.test_project_workspace import (
            _add_file,
            _capture_classification,
            _conversation,
            _project,
            _xlsx,
        )

        captured = _capture_classification(monkeypatch)
        project_id = _project(client)
        _add_file(client, project_id, _xlsx("Overhead 112 percent applied"), "cost.xlsx")
        cid = _conversation(client)
        client.put(f"/chat/conversations/{cid}/project", json={"project_id": project_id})
        client.post(
            f"/chat/conversations/{cid}/messages", json={"content": "overhead?"}
        ).get_data()

        joined = "\n".join(m["content"] for m in captured["wire"])
        assert "Cost-element coverage" in joined
        assert "NOT FOUND BY NAME" in joined

    def test_the_no_match_declaration_survives_coverage(
        self, client, monkeypatch
    ) -> None:
        """THE regression. Coverage must not silence §8.1v's fix."""
        from tests.test_project_workspace import (
            _add_file,
            _capture_classification,
            _conversation,
            _project,
            _xlsx,
        )

        captured = _capture_classification(monkeypatch)
        project_id = _project(client)
        _add_file(client, project_id, _xlsx("Overhead 112 percent applied"), "cost.xlsx")
        cid = _conversation(client)
        client.put(f"/chat/conversations/{cid}/project", json={"project_id": project_id})
        client.post(
            f"/chat/conversations/{cid}/messages",
            json={"content": "what is the turbopump bearing clearance?"},
        ).get_data()

        joined = "\n".join(m["content"] for m in captured["wire"])
        assert "retrieval matched no passage" in joined
        assert "Cost-element coverage" in joined

    def test_one_definition_of_that_declaration(self) -> None:
        """Two copies of the sentence would drift — §8.1o."""
        from app.chat.conversation import NO_RETRIEVAL_MATCH_DECLARATION
        from app.projects import retrieval

        assert (
            retrieval.NO_RETRIEVAL_MATCH_DECLARATION
            is NO_RETRIEVAL_MATCH_DECLARATION
        )

    def test_a_broken_operator_catalog_is_reported_not_swallowed(
        self, client, monkeypatch
    ) -> None:
        from tests.test_project_workspace import (
            _add_file,
            _capture_classification,
            _conversation,
            _project,
            _xlsx,
        )

        monkeypatch.setenv(CATALOG_PATH_VARIABLE, "/nonexistent/catalog.json")
        captured = _capture_classification(monkeypatch)
        project_id = _project(client)
        _add_file(client, project_id, _xlsx("Overhead 112 percent applied"), "cost.xlsx")
        cid = _conversation(client)
        client.put(f"/chat/conversations/{cid}/project", json={"project_id": project_id})
        response = client.post(
            f"/chat/conversations/{cid}/messages", json={"content": "overhead?"}
        )
        response.get_data()

        assert response.status_code == 200
        joined = "\n".join(m["content"] for m in captured["wire"])
        assert "coverage was not checked" in joined
        assert "No conclusion about missing elements" in joined
