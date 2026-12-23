"""The general interface, and the two provenance claims it used to make.

Operator ruling 2026-09-22: the chat surface is a general document
analysis interface, not a schedule tool, and the schedule dashboard at
``/`` stays as it is. (That last half was superseded on 2026-12-22: "i
don't want the legacy dashboard." The schedule pages are now off unless
``LEGACY_DASHBOARD_ENABLED`` turns them on, and the last two tests here
pin both sides of that. Everything about the chat surface stands.)

Removing the word was the easy half. The copy it lived in made two
claims that nothing behind it kept:

* the system prompt told the model that float, critical path and
  variance were "computed by the tool's engine" — on a path where
  nothing computes any of them; and
* the empty state promised that every figure was computed by the engine
  and that anything else would be "marked as model-derived" — and
  nothing in the application marks anything.

What this path does compute is :mod:`app.reconcile`, and the new copy
names the label its sections carry. **The tests that matter most here
are the agreement tests.** They read the phrase each surface tells its
reader to look for, then extract a real workbook and a real PDF with a
planted error and assert the computed section carries exactly that
phrase. A test pinning each surface on its own passes identically after
one of them drifts — HANDOFF.md 8.1o.
"""

from __future__ import annotations

import html
import pathlib
import re
from urllib.parse import urlsplit

import openpyxl
import pytest
from flask.testing import FlaskClient

from app.documents.pdf import PdfExtractor
from app.documents.xlsx import XlsxExtractor
from app.routes.chat import SYSTEM_PROMPT

# A planted product break: 450 x 145.00 is 65,250.00, stated 70,000.00.
COST_ROWS = [
    ["Category", "Hours", "Rate", "Extended"],
    ["Sr Engineer", 1200, 185.50, 222600.00],
    ["Technician", 800, 92.25, 73800.00],
    ["Designer", 450, 145.00, 70000.00],
    ["PM", 300, 210.00, 63000.00],
    ["QA", 600, 118.00, 70800.00],
]


def _workbook(path: pathlib.Path) -> pathlib.Path:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "CostVol"
    for row in COST_ROWS:
        sheet.append(row)
    workbook.save(path)
    return path


def _pdf(path: pathlib.Path) -> pathlib.Path:
    pytest.importorskip("pdfplumber")
    pytest.importorskip("reportlab")
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Table

    rows = [[f"{cell:,.2f}" if isinstance(cell, float) else str(cell)
             for cell in row] for row in COST_ROWS]
    SimpleDocTemplate(str(path), pagesize=letter).build([Table(rows)])
    return path


@pytest.fixture(params=["xlsx", "pdf"])
def computed_labels(request, tmp_path: pathlib.Path) -> list[str]:
    """Labels of the sections an extractor emitted as computed arithmetic.

    Found by what the section *says*, not by what it is called — the
    label is the thing under test, so selecting on it would assume the
    answer.
    """
    if request.param == "xlsx":
        document = XlsxExtractor().extract(_workbook(tmp_path / "cost.xlsx"))
    else:
        document = PdfExtractor().extract(_pdf(tmp_path / "cost.pdf"))
    labels = [
        s.label for s in document.sections if "not inferred by a model" in s.text
    ]
    assert labels, f"the planted error produced no computed section ({request.param})"
    return labels


def _visible(client: FlaskClient) -> str:
    """The chat page as an analyst can be shown it: comments stripped.

    The template's comments explain which sentences were removed and
    why, so they necessarily quote them.
    """
    page = client.get("/chat").get_data(as_text=True)
    return html.unescape(re.sub(r"<!--.*?-->", "", page, flags=re.DOTALL))


def _prompt_phrase() -> str:
    match = re.search(r'label begins "([^"]+)"', SYSTEM_PROMPT)
    assert match, "the system prompt no longer names the computed-section label"
    return match.group(1)


def _page_phrase(client: FlaskClient) -> str:
    match = re.search(
        r"Sections\s+headed\s+“(.+?) …”", _visible(client)
    )
    assert match, "the empty state no longer names the computed-section label"
    return match.group(1)


# ---------------------------------------------------------------------------
# Agreement: the label each surface names is the label the engine writes
# ---------------------------------------------------------------------------


def test_the_prompt_names_the_label_a_computed_section_actually_carries(
    computed_labels: list[str],
):
    phrase = _prompt_phrase()
    for label in computed_labels:
        assert label.startswith(phrase), (
            f"the model is told to look for {phrase!r}; the section is {label!r}"
        )


def test_the_page_names_the_label_a_computed_section_actually_carries(
    client: FlaskClient, computed_labels: list[str]
):
    phrase = _page_phrase(client)
    for label in computed_labels:
        assert label.startswith(phrase), (
            f"the analyst is told to look for {phrase!r}; the section is {label!r}"
        )


# ---------------------------------------------------------------------------
# The system prompt
# ---------------------------------------------------------------------------


def test_the_system_prompt_is_not_schedule_specific():
    assert "schedul" not in SYSTEM_PROMPT.lower()


def test_the_system_prompt_claims_no_computation_this_path_lacks():
    """Nothing on the chat path computes float or a critical path.

    The schedule engine serves the dashboard; an attached ``.xer``
    reaches the model as rendered tables. Telling the model otherwise
    tells it a figure was checked when nothing checked it.
    """
    lowered = SYSTEM_PROMPT.lower()
    for claim in ("critical path", "float", "engine"):
        assert claim not in lowered, f"the prompt still claims {claim!r} is computed"


def test_the_system_prompt_forbids_passing_a_reading_off_as_a_computation():
    squashed = re.sub(r"\s+", " ", SYSTEM_PROMPT)
    assert "never describe it as computed or verified" in squashed
    assert "not present rather than estimating it" in squashed


def test_the_system_prompt_does_not_overstate_what_was_computed():
    """The reconciliation header says these are the checks that FIRED.

    A model told to treat that section as proof of correctness would
    turn "no rule fired" into "the sheet is right", which is the
    opposite of what the section says.
    """
    squashed = re.sub(r"\s+", " ", SYSTEM_PROMPT)
    assert "do not present it as proof the source is correct" in squashed


def test_the_system_prompt_says_a_missing_section_is_not_a_clean_bill():
    """A reconciliation section exists only when a rule fired.

    A model left to infer would report "the tool found no arithmetic
    errors" for every sheet no rule could check — unreadable formulas,
    fewer than three numeric columns, numbers stored as text.
    """
    squashed = re.sub(r"\s+", " ", SYSTEM_PROMPT)
    assert "means no rule fired, not that the figures are correct" in squashed


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def test_the_chat_page_is_named_analyst_ai(client: FlaskClient):
    page = _visible(client)
    assert "<title>Analyst AI</title>" in page
    assert '<span class="wordmark">Analyst AI</span>' in page


def test_the_chat_page_does_not_mention_schedules(client: FlaskClient):
    """Title, wordmark, empty state and placeholder alike."""
    assert "schedul" not in _visible(client).lower()


def test_the_empty_state_makes_neither_former_claim(client: FlaskClient):
    """Both sentences were promises no code kept."""
    page = re.sub(r"\s+", " ", _visible(client))
    assert "computed by the engine" not in page
    assert "model-derived" not in page


def test_the_empty_state_says_a_missing_section_is_not_a_clean_bill(
    client: FlaskClient,
):
    """The analyst's half of the same rule the prompt states."""
    page = re.sub(r"\s+", " ", _visible(client))
    assert "No such section means no rule fired, not that the figures are right" in page


def test_the_bare_address_opens_the_chat(client: FlaskClient):
    """Operator ruling 2026-12-22: "i don't want the legacy dashboard."

    Until then this pinned the other half of the 2026-09-22 ruling: ``/``
    answered 200 with the upload page titled "Schedule Forensics Tool".
    On a stock launch that page is no longer registered, and the address
    the launcher prints sends the browser to the chat instead.
    """
    response = client.get("/")
    assert response.status_code == 302
    assert urlsplit(response.headers["Location"]).path == "/chat"
    assert "Schedule Forensics Tool" not in response.get_data(as_text=True)

    landed = client.get("/", follow_redirects=True)
    assert landed.status_code == 200
    assert landed.request.path == "/chat"
    assert "<title>Analyst AI</title>" in landed.get_data(as_text=True)


@pytest.mark.legacy_dashboard
def test_the_dashboard_keeps_its_schedule_identity(client: FlaskClient):
    """Switched on, the dashboard is what the 2026-09-22 ruling left it.

    Operator ruling 2026-12-22: "i don't want the legacy dashboard." The
    schedule pages answer only where ``LEGACY_DASHBOARD_ENABLED`` is set,
    which is what the marker does for this test. There ``/`` is still
    the upload page, under the name the rename never reached.
    """
    response = client.get("/")
    assert response.status_code == 200
    assert "Schedule Forensics Tool" in response.get_data(as_text=True)
