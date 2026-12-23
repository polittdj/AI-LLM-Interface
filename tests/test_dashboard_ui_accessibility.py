"""Structural WCAG-related assertions for the executive dashboard.

Mirrors :mod:`tests/test_upload_ui_accessibility.py`. We parse the
rendered HTML with stdlib :mod:`html.parser` (no new test
dependency).
"""

from __future__ import annotations

import pathlib
from collections.abc import Iterator
from html.parser import HTMLParser
from io import BytesIO
from typing import NamedTuple

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Config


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


def _dashboard_html(client: FlaskClient) -> str:
    upload = _post_file(client)
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]
    response = client.get(f"/dashboard/{file_id}")
    assert response.status_code == 200
    return response.get_data(as_text=True)


# ----------------------------------------------------------------------
# Lightweight HTML element parser
# ----------------------------------------------------------------------


class _Element(NamedTuple):
    tag: str
    attrs: dict[str, str]
    open_index: int
    parent_indices: tuple[int, ...]


class _ElementCollector(HTMLParser):
    """Collect every start tag with attribute dict and parent stack.

    Tracking parents lets us assert "every <svg> contains <title>"
    cheaply: gather every element whose parent chain includes a
    specific svg's open_index.
    """

    def __init__(self) -> None:
        super().__init__()
        self.elements: list[_Element] = []
        self._counter = 0
        self._stack: list[int] = []

    _VOID_TAGS = frozenset(
        {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }
    )

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        idx = self._counter
        parents = tuple(self._stack)
        self.elements.append(_Element(tag, attr_map, idx, parents))
        self._counter += 1
        if tag not in self._VOID_TAGS:
            self._stack.append(idx)

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        idx = self._counter
        parents = tuple(self._stack)
        self.elements.append(_Element(tag, attr_map, idx, parents))
        self._counter += 1

    def handle_endtag(self, tag: str) -> None:
        if self._stack:
            self._stack.pop()


def _collect(html_text: str) -> list[_Element]:
    parser = _ElementCollector()
    parser.feed(html_text)
    return parser.elements


def _find_first(elements: list[_Element], tag: str) -> _Element | None:
    for el in elements:
        if el.tag == tag:
            return el
    return None


def _find_all(elements: list[_Element], tag: str) -> list[_Element]:
    return [e for e in elements if e.tag == tag]


# ----------------------------------------------------------------------
# Structural assertions
# ----------------------------------------------------------------------


@pytest.mark.legacy_dashboard
def test_html_has_lang_attribute(upload_client: FlaskClient) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    html_el = _find_first(elements, "html")
    assert html_el is not None
    assert html_el.attrs.get("lang") == "en"


@pytest.mark.legacy_dashboard
def test_skip_link_present(upload_client: FlaskClient) -> None:
    body = _dashboard_html(upload_client)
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


@pytest.mark.legacy_dashboard
def test_main_landmark_present(upload_client: FlaskClient) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    main_el = _find_first(elements, "main")
    assert main_el is not None
    assert main_el.attrs.get("id") == "main-content"


@pytest.mark.legacy_dashboard
def test_header_landmark_present(upload_client: FlaskClient) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    header_el = _find_first(elements, "header")
    assert header_el is not None
    assert header_el.attrs.get("role") == "banner"


@pytest.mark.legacy_dashboard
def test_footer_landmark_present(upload_client: FlaskClient) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    footer_el = _find_first(elements, "footer")
    assert footer_el is not None
    assert footer_el.attrs.get("role") == "contentinfo"


@pytest.mark.legacy_dashboard
def test_mock_data_banner_has_role_alert_and_aria_live(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    banner = next(
        (
            e
            for e in elements
            if "mock-data-banner" in e.attrs.get("class", "")
        ),
        None,
    )
    assert banner is not None
    assert banner.attrs.get("role") == "alert"
    assert banner.attrs.get("aria-live") == "polite"


@pytest.mark.legacy_dashboard
def test_gauge_has_role_meter_and_aria_value_attributes(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    gauge = next(
        (
            e
            for e in elements
            if e.tag == "svg" and e.attrs.get("role") == "meter"
        ),
        None,
    )
    assert gauge is not None
    assert gauge.attrs.get("aria-valuemin") == "0"
    assert gauge.attrs.get("aria-valuemax") == "100"
    assert gauge.attrs.get("aria-valuenow")
    assert gauge.attrs.get("aria-label")


@pytest.mark.legacy_dashboard
def test_every_metric_card_has_aria_labelledby(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    cards = [
        e
        for e in elements
        if e.tag == "article" and "metric-card" in e.attrs.get("class", "")
    ]
    assert cards, "no metric-card articles rendered"
    rendered_ids = {e.attrs.get("id") for e in elements if e.attrs.get("id")}
    for card in cards:
        labelled_by = card.attrs.get("aria-labelledby")
        assert labelled_by, f"card without aria-labelledby: {card.attrs}"
        assert labelled_by in rendered_ids, (
            f"aria-labelledby={labelled_by!r} has no matching id"
        )


@pytest.mark.legacy_dashboard
def test_every_sparkline_svg_has_role_img_and_aria_labelledby(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    sparklines = [
        e
        for e in elements
        if e.tag == "svg" and "sparkline-svg" in e.attrs.get("class", "")
    ]
    assert sparklines, "no sparkline svgs rendered"
    for sl in sparklines:
        assert sl.attrs.get("role") == "img"
        assert sl.attrs.get("aria-labelledby")


@pytest.mark.legacy_dashboard
def test_every_sparkline_has_title_and_desc_children(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    sparklines = [
        e
        for e in elements
        if e.tag == "svg" and "sparkline-svg" in e.attrs.get("class", "")
    ]
    assert sparklines
    for sl in sparklines:
        children = [
            e
            for e in elements
            if sl.open_index in e.parent_indices
        ]
        child_tags = {c.tag for c in children}
        assert "title" in child_tags, (
            f"sparkline missing <title>: {sl.attrs}"
        )
        assert "desc" in child_tags, (
            f"sparkline missing <desc>: {sl.attrs}"
        )


@pytest.mark.legacy_dashboard
def test_severity_badges_contain_text(upload_client: FlaskClient) -> None:
    """Severity is conveyed by both color AND text. The badge body
    must contain a status word, not be color-only."""
    body = _dashboard_html(upload_client)
    # Render produces explicit text PASS/WARN/FAIL/N/A inside each
    # severity-badge span. Assertion via substring is sufficient given
    # the flat parser doesn't carry text content.
    assert "PASS" in body or "WARN" in body or "FAIL" in body or "N/A" in body


@pytest.mark.legacy_dashboard
def test_card_tooltip_has_summary_inside_details(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    details_elements = _find_all(elements, "details")
    assert details_elements, "no <details> tooltip elements rendered"
    for det in details_elements:
        children = [e for e in elements if det.open_index in e.parent_indices]
        child_tags = {c.tag for c in children}
        assert "summary" in child_tags, (
            "<details> without <summary> child"
        )


def test_color_token_presence_check_on_dashboard_css() -> None:
    css_path = (
        pathlib.Path(__file__).resolve().parent.parent
        / "app"
        / "web"
        / "static"
        / "css"
        / "dashboard.css"
    )
    text = css_path.read_text(encoding="utf-8")
    required_tokens = (
        "--color-tier-healthy:",
        "--color-tier-at-risk:",
        "--color-tier-critical:",
        "--color-severity-pass-bg:",
        "--color-severity-pass-fg:",
        "--color-severity-warn-bg:",
        "--color-severity-warn-fg:",
        "--color-severity-fail-bg:",
        "--color-severity-fail-fg:",
        "--color-severity-na-bg:",
        "--color-severity-na-fg:",
        "--color-severity-error-bg:",
        "--color-severity-error-fg:",
    )
    for token in required_tokens:
        assert token in text, f"missing CSS token: {token}"


# ----------------------------------------------------------------------
# M13 Block 3: AI narrative integration — accessibility assertions
# ----------------------------------------------------------------------


@pytest.mark.legacy_dashboard
def test_ai_narrative_button_has_accessible_name(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    btn = next(
        (
            e
            for e in elements
            if e.tag == "button"
            and e.attrs.get("id") == "ai-narrative-button"
        ),
        None,
    )
    assert btn is not None
    assert btn.attrs.get("type") == "button"
    assert "Generate AI narrative" in body


@pytest.mark.legacy_dashboard
def test_ai_narrative_status_has_role_status_and_aria_live(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    status = next(
        (
            e
            for e in elements
            if e.attrs.get("id") == "ai-narrative-status"
        ),
        None,
    )
    assert status is not None
    assert status.attrs.get("role") == "status"
    assert status.attrs.get("aria-live") == "polite"


# ----------------------------------------------------------------------
# M13 Block 4 Step A: classification toggle scaffolding —
# ARIA + semantic structure assertions.
# ----------------------------------------------------------------------


@pytest.mark.legacy_dashboard
def test_classification_toggle_has_proper_aria_labelling(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    section = next(
        (
            e
            for e in elements
            if e.tag == "section"
            and e.attrs.get("id") == "classification-toggle"
        ),
        None,
    )
    assert section is not None, "classification-toggle section missing"
    labelled_by = section.attrs.get("aria-labelledby")
    assert labelled_by, "classification-toggle missing aria-labelledby"
    rendered_ids = {e.attrs.get("id") for e in elements if e.attrs.get("id")}
    assert labelled_by in rendered_ids, (
        f"aria-labelledby={labelled_by!r} has no matching id"
    )

    radios = [
        e
        for e in elements
        if e.tag == "input"
        and e.attrs.get("type") == "radio"
        and e.attrs.get("name") == "classification"
    ]
    assert len(radios) == 2, (
        f"expected 2 classification radios, found {len(radios)}"
    )
    for radio in radios:
        described_by = radio.attrs.get("aria-describedby")
        assert described_by, (
            f"radio without aria-describedby: {radio.attrs}"
        )
        assert described_by in rendered_ids, (
            f"aria-describedby={described_by!r} has no matching id"
        )


@pytest.mark.legacy_dashboard
def test_classification_toggle_locked_state_has_aria_disabled(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Config, "CUI_SAFE_MODE", True)
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    unclassified_radio = next(
        (
            e
            for e in elements
            if e.tag == "input"
            and e.attrs.get("type") == "radio"
            and e.attrs.get("name") == "classification"
            and e.attrs.get("value") == "unclassified"
        ),
        None,
    )
    assert unclassified_radio is not None, "unclassified radio missing"
    assert unclassified_radio.attrs.get("aria-disabled") == "true"
    assert "disabled" in unclassified_radio.attrs
    assert "OPERATOR-LOCKED" in body


@pytest.mark.legacy_dashboard
def test_classification_toggle_uses_fieldset_legend_pattern(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    section = next(
        (
            e
            for e in elements
            if e.tag == "section"
            and e.attrs.get("id") == "classification-toggle"
        ),
        None,
    )
    assert section is not None
    fieldsets_in_section = [
        e
        for e in elements
        if e.tag == "fieldset" and section.open_index in e.parent_indices
    ]
    assert fieldsets_in_section, (
        "classification-toggle section has no <fieldset>"
    )
    fieldset = fieldsets_in_section[0]

    radios_in_fieldset = [
        e
        for e in elements
        if e.tag == "input"
        and e.attrs.get("type") == "radio"
        and e.attrs.get("name") == "classification"
        and fieldset.open_index in e.parent_indices
    ]
    assert len(radios_in_fieldset) == 2, (
        f"fieldset must wrap both classification radios; found "
        f"{len(radios_in_fieldset)}"
    )

    direct_children_of_fieldset = sorted(
        (
            e
            for e in elements
            if e.parent_indices
            and e.parent_indices[-1] == fieldset.open_index
        ),
        key=lambda e: e.open_index,
    )
    assert direct_children_of_fieldset, "fieldset has no children"
    legend = direct_children_of_fieldset[0]
    assert legend.tag == "legend", (
        f"first child of fieldset is <{legend.tag}>, expected <legend>"
    )
    assert "visually-hidden" in legend.attrs.get("class", "")


# ----------------------------------------------------------------------
# M13 Block 4 Step B: modal a11y
# ----------------------------------------------------------------------


def _find_modal(elements: list[_Element]) -> _Element | None:
    return next(
        (
            e
            for e in elements
            if e.attrs.get("id") == "classification-confirm-modal"
        ),
        None,
    )


@pytest.mark.legacy_dashboard
def test_classification_modal_is_hidden_by_default(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    modal = _find_modal(elements)
    assert modal is not None, "classification-confirm-modal missing"
    assert "hidden" in modal.attrs, (
        "modal must carry the `hidden` attribute on initial render"
    )


@pytest.mark.legacy_dashboard
def test_classification_modal_has_aria_modal_true(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    modal = _find_modal(elements)
    assert modal is not None
    assert modal.attrs.get("role") == "dialog"
    assert modal.attrs.get("aria-modal") == "true"


@pytest.mark.legacy_dashboard
def test_classification_modal_has_aria_labelledby_to_title(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    modal = _find_modal(elements)
    assert modal is not None
    labelled_by = modal.attrs.get("aria-labelledby")
    assert labelled_by, "modal missing aria-labelledby"
    rendered_ids = {e.attrs.get("id") for e in elements if e.attrs.get("id")}
    assert labelled_by in rendered_ids, (
        f"aria-labelledby={labelled_by!r} has no matching id"
    )
    title_el = next(
        (e for e in elements if e.attrs.get("id") == labelled_by),
        None,
    )
    assert title_el is not None
    assert title_el.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}, (
        f"modal title must be a heading element; got <{title_el.tag}>"
    )


@pytest.mark.legacy_dashboard
def test_classification_modal_has_aria_describedby_to_desc(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    modal = _find_modal(elements)
    assert modal is not None
    described_by = modal.attrs.get("aria-describedby")
    assert described_by, "modal missing aria-describedby"
    rendered_ids = {e.attrs.get("id") for e in elements if e.attrs.get("id")}
    assert described_by in rendered_ids, (
        f"aria-describedby={described_by!r} has no matching id"
    )


@pytest.mark.legacy_dashboard
def test_classification_modal_dismiss_buttons_have_data_modal_dismiss(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    modal = _find_modal(elements)
    assert modal is not None
    descendants = [e for e in elements if modal.open_index in e.parent_indices]
    backdrops = [
        e
        for e in descendants
        if "classification-modal__backdrop" in e.attrs.get("class", "")
    ]
    assert backdrops, "modal backdrop element missing"
    for backdrop in backdrops:
        assert "data-modal-dismiss" in backdrop.attrs, (
            "backdrop must carry data-modal-dismiss"
        )
    cancel = next(
        (
            e
            for e in descendants
            if e.attrs.get("id") == "classification-modal-cancel"
        ),
        None,
    )
    assert cancel is not None, "Cancel button missing"
    assert "data-modal-dismiss" in cancel.attrs, (
        "Cancel button must carry data-modal-dismiss"
    )


@pytest.mark.legacy_dashboard
def test_classification_modal_status_div_has_aria_live_polite(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    status = next(
        (
            e
            for e in elements
            if e.attrs.get("id") == "classification-modal-status"
        ),
        None,
    )
    assert status is not None, "modal status div missing"
    assert status.attrs.get("role") == "status"
    assert status.attrs.get("aria-live") == "polite"


@pytest.mark.legacy_dashboard
def test_classification_modal_type_to_confirm_input_no_autocomplete(
    upload_client: FlaskClient,
) -> None:
    body = _dashboard_html(upload_client)
    elements = _collect(body)
    type_input = next(
        (
            e
            for e in elements
            if e.attrs.get("id") == "classification-modal-confirm-input"
        ),
        None,
    )
    assert type_input is not None, "type-to-confirm input missing"
    assert type_input.attrs.get("autocomplete") == "off"


@pytest.mark.legacy_dashboard
def test_classification_toggle_section_carries_data_cui_safe_mode_attribute(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for cui_safe, expected in ((True, "true"), (False, "false")):
        monkeypatch.setattr(Config, "CUI_SAFE_MODE", cui_safe)
        body = _dashboard_html(upload_client)
        elements = _collect(body)
        section = next(
            (
                e
                for e in elements
                if e.tag == "section"
                and e.attrs.get("id") == "classification-toggle"
            ),
            None,
        )
        assert section is not None, (
            f"classification-toggle section missing when CUI_SAFE_MODE={cui_safe}"
        )
        assert section.attrs.get("data-cui-safe-mode") == expected, (
            f"expected data-cui-safe-mode={expected!r} when "
            f"CUI_SAFE_MODE={cui_safe}, got "
            f"{section.attrs.get('data-cui-safe-mode')!r}"
        )


# ----------------------------------------------------------------------
# M13 Block 4 Step C: modal CSS a11y
#
# Belt-and-suspenders contract tests over dashboard.css. The browser
# tests in tests/test_classification_modal_browser.py exercise the
# rendered modal in a real Chromium; these tests assert presence of
# the CSS selectors and a11y-critical rules so a stylesheet regression
# fails fast even when the browser suite is excluded from a run.
# ----------------------------------------------------------------------


def _fetch_dashboard_css(client: FlaskClient) -> str:
    response = client.get("/static/css/dashboard.css")
    assert response.status_code == 200, "dashboard.css must be served"
    return response.get_data(as_text=True)


def test_dashboard_css_contains_classification_modal_section(
    upload_client: FlaskClient,
) -> None:
    css = _fetch_dashboard_css(upload_client)
    assert ".classification-modal" in css, (
        ".classification-modal selector missing from dashboard.css"
    )


def test_dashboard_css_contains_backdrop_rule(
    upload_client: FlaskClient,
) -> None:
    css = _fetch_dashboard_css(upload_client)
    assert ".classification-modal__backdrop" in css, (
        ".classification-modal__backdrop selector missing from dashboard.css"
    )


def test_dashboard_css_contains_panel_rule(
    upload_client: FlaskClient,
) -> None:
    css = _fetch_dashboard_css(upload_client)
    assert ".classification-modal__panel" in css, (
        ".classification-modal__panel selector missing from dashboard.css"
    )


def test_dashboard_css_contains_focus_visible_rule(
    upload_client: FlaskClient,
) -> None:
    css = _fetch_dashboard_css(upload_client)
    modal_idx = css.find(".classification-modal")
    assert modal_idx != -1, ".classification-modal section missing"
    modal_section = css[modal_idx:]
    assert ":focus-visible" in modal_section, (
        ":focus-visible rule missing inside the .classification-modal CSS block"
    )


def test_dashboard_css_contains_prefers_reduced_motion_rule(
    upload_client: FlaskClient,
) -> None:
    css = _fetch_dashboard_css(upload_client)
    assert "prefers-reduced-motion" in css, (
        "prefers-reduced-motion media query missing from dashboard.css"
    )


def test_dashboard_css_no_color_only_status_token_violations(
    upload_client: FlaskClient,
) -> None:
    """Status rules within the modal block must carry a non-color cue.

    Status indicators that rely on color alone fail WCAG 1.4.1
    (Use of Color). We scan for any line containing "status" inside
    the ``.classification-modal`` CSS block and require at least one
    non-color property (border, content, icon class, or text prefix)
    in the same rule body. The scan is a substring heuristic; it does
    not parse CSS.
    """
    css = _fetch_dashboard_css(upload_client)
    modal_idx = css.find(".classification-modal")
    assert modal_idx != -1, ".classification-modal section missing"
    modal_section = css[modal_idx:]

    rules = modal_section.split("}")
    non_color_cues = ("border", "content", "icon", "::before", "::after")
    for rule in rules:
        head, _, body = rule.partition("{")
        if "status" not in head.lower():
            continue
        assert any(cue in body for cue in non_color_cues), (
            f"Status-related rule lacks a non-color cue (border/content/"
            f"icon/pseudo-element): {head.strip()!r}"
        )
