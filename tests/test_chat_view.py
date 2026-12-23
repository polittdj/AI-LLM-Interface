"""Tests for the chat shell page and its assets.

The load-bearing assertion here is that the page reaches no network on
load. A CDN font or script would break an offline workstation and would
make a liar of the local-only posture the page asserts in its own
banner, so it is checked mechanically rather than by reading the
template.

The second is that the classification is rendered server-side. A badge
populated by a later fetch is briefly wrong, and "briefly wrong" about
which mode an analyst is in is wrong.
"""

from __future__ import annotations

import pathlib
import re

import pytest
from flask.testing import FlaskClient

WEB = pathlib.Path(__file__).resolve().parent.parent / "app" / "web"
TEMPLATE = WEB / "templates" / "chat.html"
CSS = WEB / "static" / "css" / "chat.css"
JS = WEB / "static" / "js" / "chat.js"
REPLY_JS = WEB / "static" / "js" / "reply.js"

_ABSOLUTE_URL = re.compile(r"""["'(]\s*(?:https?:)?//[^"')\s]+""", re.IGNORECASE)
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_DATA_URI = re.compile(r"""data:[^"')\s]+""", re.IGNORECASE)


def _fetchable(source: str) -> str:
    """Drop inline data: URIs before scanning for external origins.

    A data: URI carries its payload in the document, so it is the
    opposite of egress — and an inline SVG legitimately contains
    ``xmlns='http://www.w3.org/2000/svg'``, which is a namespace
    identifier no client ever dereferences. Scanning it would report a
    fetch that cannot happen. :func:`test_the_external_origin_scan_has_teeth`
    guards this exemption from swallowing a real CDN reference.
    """
    return _DATA_URI.sub(" ", source)


def _code_only(source: str) -> str:
    """Strip comments so a check tests the implementation, not the prose.

    Necessary and not merely tidy: these files document *why* they avoid
    ``@import`` and ``innerHTML``, so a naive substring scan matches the
    explanation and reports a violation that does not exist — while
    also passing if the real construct were later added inside a
    comment-free line. Stripping first makes the assertion mean what it
    says.

    Line comments are removed only where the line is entirely a comment,
    which sidesteps having to reason about ``//`` inside a string.
    """
    without_blocks = _BLOCK_COMMENT.sub(" ", source)
    kept = [
        line
        for line in without_blocks.splitlines()
        if not line.strip().startswith(("//", "*"))
    ]
    return "\n".join(kept)


def _squash(text: str) -> str:
    """Collapse whitespace so a template's line wrapping cannot hide a phrase."""
    return re.sub(r"\s+", " ", text)


@pytest.fixture(autouse=True)
def _clean_store():
    from app.chat.conversation import default_store

    default_store().clear_all()
    yield
    default_store().clear_all()


# ---------------------------------------------------------------------------
# No egress on page load
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("asset", [TEMPLATE, CSS, JS, REPLY_JS])
def test_no_asset_references_an_external_origin(asset: pathlib.Path):
    """A CDN reference is egress on page load, before any consent."""
    text = _fetchable(asset.read_text(encoding="utf-8"))
    offenders = _ABSOLUTE_URL.findall(text)
    assert not offenders, f"{asset.name} references external origins: {offenders}"


def test_the_external_origin_scan_has_teeth():
    """The data: exemption must not blind the scan to a real CDN."""
    for smuggled in (
        '<script src="https://cdn.example.com/x.js"></script>',
        '<link href="//fonts.googleapis.com/css?family=Inter">',
        "@import url('https://cdn.example.com/a.css');",
    ):
        assert _ABSOLUTE_URL.findall(_fetchable(smuggled)), (
            f"the scan failed to catch {smuggled!r}"
        )


def test_stylesheet_pulls_no_remote_font():
    css = _code_only(CSS.read_text(encoding="utf-8"))
    assert "@import" not in css
    assert "fonts.googleapis" not in css
    assert "@font-face" not in css, "a webfont would be fetched from somewhere"
    assert "system-ui" in css, "the system stack is what makes a download unnecessary"


def test_page_loads_only_same_origin_assets(client: FlaskClient):
    html = client.get("/chat").get_data(as_text=True)
    for match in re.findall(r'(?:src|href)="([^"]+)"', html):
        assert match.startswith(("/", "#", "data:")), (
            f"asset reference that would leave this machine: {match[:80]}"
        )


# ---------------------------------------------------------------------------
# Shell rendering
# ---------------------------------------------------------------------------


def test_chat_page_renders(client: FlaskClient):
    response = client.get("/chat")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="transcript"' in html
    assert 'id="composer"' in html
    assert 'id="conversation-list"' in html
    assert 'id="settings"' in html


def test_classification_is_rendered_server_side_not_fetched(client: FlaskClient):
    """A badge filled in by a later fetch is briefly wrong."""
    html = client.get("/chat").get_data(as_text=True)
    assert 'data-classification="cui"' in html
    assert "badge-cui" in html
    assert re.search(r'id="classification-badge".*?>\s*CUI\s*<', html, re.DOTALL)


def test_classification_change_is_reflected_on_next_render(client: FlaskClient):
    client.post("/classification", json={"classification": "cui"})
    assert 'data-classification="cui"' in client.get("/chat").get_data(as_text=True)


def test_egress_banner_exists_but_starts_hidden(client: FlaskClient):
    """Rendered hidden rather than omitted so the element is always testable."""
    html = client.get("/chat").get_data(as_text=True)
    assert 'id="egress-banner"' in html
    assert re.search(r'id="egress-banner"[^>]*\shidden', html)
    assert 'id="egress-banner-state"' in html
    assert 'id="egress-banner-claim"' in html


def test_the_banner_hardcodes_no_claim_about_what_is_transmitted(
    client: FlaskClient,
):
    """The markup must not assert egress it is in no position to know.

    This template used to carry "Message content and attachment text
    are transmitted off this workstation" as static text, shown
    whenever a gateway was selected and attested — including with no
    credential loaded, when every send is refused and the endpoint
    receives nothing. Measured 2026-09-22 across two processes.

    The sentence is set from JS now, from ``credential_present`` in the
    settings payload. Keeping it out of the markup is what stops it
    being resurrected by someone editing the template alone.
    """
    # Comments stripped: the assertion is about what an analyst can be
    # shown, and the comment explaining this rule necessarily quotes the
    # sentence it bans.
    html = re.sub(r"<!--.*?-->", "", client.get("/chat").get_data(as_text=True),
                  flags=re.DOTALL)
    assert "are transmitted off this" not in html
    assert "REMOTE GATEWAY ACTIVE" not in html


def test_attestation_wording_admits_the_tool_cannot_verify_approval(
    client: FlaskClient,
):
    """Claiming verification the tool cannot perform would be the real defect."""
    html = _squash(client.get("/chat").get_data(as_text=True))
    assert "cannot verify the approval itself" in html
    assert "logs every transmission" in html


def test_the_accepted_upload_types_match_the_document_registry(client: FlaskClient):
    from app.documents.registry import DocumentRegistry

    html = client.get("/chat").get_data(as_text=True)
    accept = re.search(r'accept="([^"]+)"', html).group(1)
    offered = {item.strip() for item in accept.split(",")}

    assert offered == set(DocumentRegistry().supported_extensions), (
        "the file picker and the registry disagree about what can be uploaded"
    )
    assert ".mpp" in offered


# ---------------------------------------------------------------------------
# Script safety
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("script", [JS, REPLY_JS], ids=lambda path: path.name)
def test_script_never_assigns_innerhtml(script: pathlib.Path):
    """Replies and extracted text are untrusted strings."""
    js = _code_only(script.read_text(encoding="utf-8"))
    assert "innerHTML" not in js
    assert "outerHTML" not in js
    assert "insertAdjacentHTML" not in js
    assert "document.write" not in js
    assert "textContent" in js


@pytest.mark.parametrize("script", [JS, REPLY_JS], ids=lambda path: path.name)
def test_script_never_evaluates_a_string(script: pathlib.Path):
    js = _code_only(script.read_text(encoding="utf-8"))
    assert "eval(" not in js
    assert "new Function(" not in js


def test_script_clears_the_key_field_after_saving():
    js = _code_only(JS.read_text(encoding="utf-8"))
    assert 'el.apiKey.value = ""' in js


def test_script_only_sends_a_key_when_one_was_typed():
    """An empty field means 'leave it alone', not 'erase it'."""
    js = _code_only(JS.read_text(encoding="utf-8"))
    assert "if (el.apiKey.value) payload.api_key = el.apiKey.value;" in js


def test_static_assets_are_served(client: FlaskClient):
    assert client.get("/static/css/chat.css").status_code == 200
    assert client.get("/static/js/chat.js").status_code == 200
    assert client.get("/static/js/reply.js").status_code == 200
