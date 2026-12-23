"""Structural WCAG-related assertions for the upload landing page.

Block 1b ships these as a safety net against drift; full axe-core
integration is a deferred infrastructure block. We parse the rendered
HTML with stdlib :mod:`html.parser` (no new test dependency).
"""

from __future__ import annotations

import pathlib
import re
from collections.abc import Iterator
from html.parser import HTMLParser
from io import BytesIO
from typing import NamedTuple

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Config

# ---------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------


@pytest.fixture()
def upload_app(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Flask:
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(Config, "MAX_UPLOAD_BYTES", 8 * 1024 * 1024)
    return create_app()


@pytest.fixture()
def upload_client(upload_app: Flask) -> Iterator[FlaskClient]:
    with upload_app.test_client() as test_client:
        yield test_client


def _post_file(
    client: FlaskClient,
    *,
    filename: str = "schedule.mpp",
    content: bytes = b"hello world",
):  # noqa: ANN202
    return client.post(
        "/upload",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


def _index_html(client: FlaskClient) -> str:
    response = client.get("/")
    assert response.status_code == 200
    return response.get_data(as_text=True)


# ---------------------------------------------------------------------
# Lightweight HTML element parser
# ---------------------------------------------------------------------


class _Element(NamedTuple):
    tag: str
    attrs: dict[str, str]
    open_index: int


class _ElementCollector(HTMLParser):
    """Collect every start tag with its attribute dict.

    We don't build a full DOM — flat list of elements is sufficient
    for the structural checks below.
    """

    def __init__(self) -> None:
        super().__init__()
        self.elements: list[_Element] = []
        self._counter = 0

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        self.elements.append(_Element(tag, attr_map, self._counter))
        self._counter += 1

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        self.handle_starttag(tag, attrs)


def _collect(html_text: str) -> list[_Element]:
    parser = _ElementCollector()
    parser.feed(html_text)
    return parser.elements


def _find_all(elements: list[_Element], tag: str) -> list[_Element]:
    return [e for e in elements if e.tag == tag]


def _find_first(elements: list[_Element], tag: str) -> _Element | None:
    for el in elements:
        if el.tag == tag:
            return el
    return None


# ---------------------------------------------------------------------
# Structural assertions
# ---------------------------------------------------------------------


@pytest.mark.legacy_dashboard
def test_html_has_lang_attribute(upload_client: FlaskClient) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    html_el = _find_first(elements, "html")
    assert html_el is not None
    assert html_el.attrs.get("lang") == "en"


@pytest.mark.legacy_dashboard
def test_skip_link_present_and_first_focusable(
    upload_client: FlaskClient,
) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    skip_link = next(
        (
            e
            for e in elements
            if e.tag == "a" and "skip-link" in e.attrs.get("class", "")
        ),
        None,
    )
    assert skip_link is not None
    assert skip_link.attrs.get("href") == "#main-content"

    # Skip link must precede every other interactive element so it
    # is the first thing focusable on Tab.
    interactive_tags = {"button", "input", "select", "textarea"}
    interactive = [e for e in elements if e.tag in interactive_tags]
    other_anchors = [
        e
        for e in elements
        if e.tag == "a" and "skip-link" not in e.attrs.get("class", "")
    ]
    first_other = min(
        (e.open_index for e in interactive + other_anchors),
        default=None,
    )
    if first_other is not None:
        assert skip_link.open_index < first_other


@pytest.mark.legacy_dashboard
def test_main_landmark_present(upload_client: FlaskClient) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    main_el = _find_first(elements, "main")
    assert main_el is not None
    assert main_el.attrs.get("id") == "main-content"


@pytest.mark.legacy_dashboard
def test_header_landmark_present(upload_client: FlaskClient) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    header_el = _find_first(elements, "header")
    assert header_el is not None
    assert header_el.attrs.get("role") == "banner"


@pytest.mark.legacy_dashboard
def test_footer_landmark_present(upload_client: FlaskClient) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    footer_el = _find_first(elements, "footer")
    assert footer_el is not None
    assert footer_el.attrs.get("role") == "contentinfo"


@pytest.mark.legacy_dashboard
def test_privacy_notice_has_role_alert(upload_client: FlaskClient) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    notice = next(
        (
            e
            for e in elements
            if e.tag == "section"
            and "privacy-notice" in e.attrs.get("class", "")
        ),
        None,
    )
    assert notice is not None
    assert notice.attrs.get("role") == "alert"
    assert notice.attrs.get("aria-live") == "polite"


@pytest.mark.legacy_dashboard
def test_upload_status_has_role_status_and_aria_live(
    upload_client: FlaskClient,
) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    status_el = next(
        (e for e in elements if e.attrs.get("id") == "upload-status"),
        None,
    )
    assert status_el is not None
    assert status_el.attrs.get("role") == "status"
    assert status_el.attrs.get("aria-live") == "polite"


@pytest.mark.legacy_dashboard
def test_every_form_input_has_label(upload_client: FlaskClient) -> None:
    """Every <input> must have a programmatic accessible name.

    Accept any of: matching <label for=...>, aria-label, aria-labelledby.
    Hidden / submit inputs are exempt because they don't accept text.
    """
    body = _index_html(upload_client)
    elements = _collect(body)
    inputs = _find_all(elements, "input")
    label_fors = {
        e.attrs.get("for")
        for e in elements
        if e.tag == "label" and e.attrs.get("for")
    }
    for inp in inputs:
        if inp.attrs.get("type") in {"hidden", "submit", "button"}:
            continue
        input_id = inp.attrs.get("id")
        has_label = bool(input_id) and input_id in label_fors
        has_aria_label = bool(inp.attrs.get("aria-label"))
        has_aria_labelledby = bool(inp.attrs.get("aria-labelledby"))
        assert has_label or has_aria_label or has_aria_labelledby, (
            f"<input> without accessible name: {inp.attrs}"
        )


@pytest.mark.legacy_dashboard
def test_remove_buttons_have_aria_label(upload_client: FlaskClient) -> None:
    _post_file(upload_client, filename="schedule.mpp", content=b"hello")
    body = _index_html(upload_client)
    elements = _collect(body)
    remove_buttons = [
        e
        for e in elements
        if e.tag == "button"
        and "btn-danger-small" in e.attrs.get("class", "")
    ]
    assert remove_buttons, "no .btn-danger-small button rendered"
    for btn in remove_buttons:
        aria = btn.attrs.get("aria-label", "")
        assert aria.startswith("Remove "), (
            f"button without descriptive aria-label: {btn.attrs}"
        )


@pytest.mark.legacy_dashboard
def test_noscript_block_present(upload_client: FlaskClient) -> None:
    body = _index_html(upload_client)
    assert "<noscript>" in body
    assert "JavaScript is disabled" in body


@pytest.mark.legacy_dashboard
def test_no_inline_style_attributes_on_interactive_elements(
    upload_client: FlaskClient,
) -> None:
    """Defensive guard against drift toward inline-styled controls.

    Inline ``style`` attributes are tolerated on the M12 banner div
    (legacy carry-over from base.html) but MUST NOT appear on any
    upload-page interactive element. CSS isolation forces every
    visual change through upload.css.
    """
    body = _index_html(upload_client)
    elements = _collect(body)
    interactive_tags = {"button", "a", "input", "form"}
    for el in elements:
        if el.tag not in interactive_tags:
            continue
        # Ignore the M12 banner div if any exception slips into this
        # bucket.
        if "cloud-active-banner" in el.attrs.get("id", ""):
            continue
        if "cloud-active-banner" in el.attrs.get("class", ""):
            continue
        assert "style" not in el.attrs, (
            f"inline style attribute on interactive {el.tag}: {el.attrs}"
        )


def test_color_contrast_assertions_via_token_check() -> None:
    """Structural sanity-check on the CSS token table.

    Asserts the documented contrast-pair tokens are present in
    upload.css. This is not a real contrast checker — it merely
    verifies the documented design tokens haven't drifted out of
    the file.
    """
    css_path = (
        pathlib.Path(__file__).resolve().parent.parent
        / "app"
        / "web"
        / "static"
        / "css"
        / "upload.css"
    )
    text = css_path.read_text(encoding="utf-8")
    required_tokens = (
        "--color-bg: #ffffff",
        "--color-fg: #1a1a1a",
        "--color-primary-bg: #0050a0",
        "--color-primary-fg: #ffffff",
        "--color-danger-bg: #b00020",
        "--color-danger-fg: #ffffff",
    )
    for token in required_tokens:
        assert token in text, f"missing CSS token: {token}"
    # Focus indicator must be defined.
    assert re.search(r"outline:\s*2px\s+solid", text)
    # Visually hidden helper must exist.
    assert ".visually-hidden" in text


@pytest.mark.legacy_dashboard
def test_dropzone_describedby_resolves(upload_client: FlaskClient) -> None:
    body = _index_html(upload_client)
    elements = _collect(body)
    dropzone = next(
        (e for e in elements if e.attrs.get("id") == "dropzone"), None
    )
    assert dropzone is not None
    described_by = dropzone.attrs.get("aria-describedby")
    assert described_by
    target = next(
        (e for e in elements if e.attrs.get("id") == described_by), None
    )
    assert target is not None
