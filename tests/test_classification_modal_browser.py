"""Browser-runtime tests for the M13 Block 4 classification modal.

These tests spin up the Flask app on a free local port via the Werkzeug
``make_server`` helper and drive a headless Chromium through Playwright
to exercise the in-browser focus trap, keyboard dismissal, backdrop
dismissal, and type-to-confirm enable logic of
``app/web/static/js/classification_toggle.js``.

The file is skip-clean when Playwright is not installed (see the
``pytest.importorskip`` guard below). CI installs Chromium via the
``Install Playwright browsers`` step in ``.github/workflows/ci.yml``;
sandbox runs without browser binaries are expected to skip per H10.
"""

from __future__ import annotations

import json
import pathlib
import socket
import threading
from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Page, sync_playwright  # noqa: E402

pytestmark = pytest.mark.browser


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Yield the base URL of a Flask live server running on a free port.

    CUI_SAFE_MODE is flipped to False so both classification radios are
    enabled and the /classification endpoint accepts the unclassified
    flip. Original Config values are restored on teardown.
    """
    from werkzeug.serving import make_server

    from app import create_app
    from app.config import Config

    upload_root = pathlib.Path(tmp_path_factory.mktemp("uploads"))
    original_cui_safe = Config.CUI_SAFE_MODE
    original_upload_root = Config.UPLOAD_ROOT
    Config.CUI_SAFE_MODE = False
    Config.UPLOAD_ROOT = upload_root

    app = create_app()
    port = _free_port()
    server = make_server("127.0.0.1", port, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        Config.CUI_SAFE_MODE = original_cui_safe
        Config.UPLOAD_ROOT = original_upload_root


@pytest.fixture(scope="module")
def playwright_browser() -> Iterator[Any]:
    """Launch headless Chromium for the module.

    If Chromium binaries are not installed (e.g. running in a sandbox
    without ``playwright install``), skip cleanly rather than erroring.
    CI installs browsers via the dedicated workflow step.
    """
    pw = sync_playwright().start()
    try:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as exc:
            pytest.skip(f"Chromium browser unavailable: {exc}")
            return
        try:
            yield browser
        finally:
            browser.close()
    finally:
        pw.stop()


def _upload_and_open_dashboard(
    page: Page, base_url: str, *, prep_classification: str | None = None
) -> None:
    """Upload a fixture schedule and navigate the page to its dashboard.

    When ``prep_classification`` is given, the session is flipped to
    that value via POST /classification before the dashboard GET so the
    dashboard renders with that ``data-current-classification``.
    """
    upload = page.request.post(
        f"{base_url}/upload",
        multipart={
            "file": {
                "name": "schedule.mpp",
                "mimeType": "application/octet-stream",
                "buffer": b"hello world",
            }
        },
    )
    assert upload.ok, upload.text()
    file_id = upload.json()["file_id"]

    if prep_classification is not None:
        flip = page.request.post(
            f"{base_url}/classification",
            data=json.dumps({"classification": prep_classification}),
            headers={"Content-Type": "application/json"},
        )
        assert flip.ok, flip.text()

    page.goto(f"{base_url}/dashboard/{file_id}")
    page.wait_for_selector("#classification-toggle")


@pytest.fixture()
def to_cui_modal_page(playwright_browser: Any, live_server: str) -> Iterator[Page]:
    """Dashboard rendered in unclassified state with the to-cui modal open."""
    context = playwright_browser.new_context()
    page = context.new_page()
    _upload_and_open_dashboard(page, live_server, prep_classification="unclassified")
    page.click('input[name="classification"][value="cui"]')
    page.wait_for_selector("#classification-confirm-modal:not([hidden])")
    yield page
    context.close()


@pytest.fixture()
def to_unclassified_modal_page(
    playwright_browser: Any, live_server: str
) -> Iterator[Page]:
    """Dashboard rendered in cui state with the to-unclassified modal open."""
    context = playwright_browser.new_context()
    page = context.new_page()
    _upload_and_open_dashboard(page, live_server)
    page.click('input[name="classification"][value="unclassified"]')
    page.wait_for_selector("#classification-confirm-modal:not([hidden])")
    yield page
    context.close()


def _active_element_id(page: Page) -> str:
    return page.evaluate(
        "() => document.activeElement && document.activeElement.id"
    )


# ----------------------------------------------------------------------
# 1. Codex P2 #1 regression — Tab from Confirm in to-cui mode must skip
#    the hidden type-to-confirm input and cycle to Cancel.
# ----------------------------------------------------------------------


def test_to_cui_tab_from_confirm_cycles_to_cancel_not_hidden_input(
    to_cui_modal_page: Page,
) -> None:
    page = to_cui_modal_page
    page.locator("#classification-modal-confirm").focus()
    assert _active_element_id(page) == "classification-modal-confirm"

    page.keyboard.press("Tab")

    active = _active_element_id(page)
    assert active == "classification-modal-cancel", (
        f"Tab from Confirm in to-cui mode must cycle to Cancel, got {active!r}"
    )
    assert active != "classification-modal-confirm-input", (
        "Tab leaked focus into the hidden type-to-confirm input — "
        "Codex P2 #1 regression"
    )


# ----------------------------------------------------------------------
# 2. Shift+Tab from Cancel cycles to the last focusable element.
# ----------------------------------------------------------------------


def test_shift_tab_from_cancel_cycles_to_last_focusable(
    to_cui_modal_page: Page,
) -> None:
    page = to_cui_modal_page
    page.locator("#classification-modal-cancel").focus()
    assert _active_element_id(page) == "classification-modal-cancel"

    page.keyboard.press("Shift+Tab")

    # In to-cui mode the type-to-confirm input is hidden, so the only
    # focusable elements are Cancel and Confirm. Shift+Tab from the
    # first (Cancel) wraps to the last (Confirm).
    assert _active_element_id(page) == "classification-modal-confirm"


# ----------------------------------------------------------------------
# 3. Escape dismisses the modal and reverts the radio.
# ----------------------------------------------------------------------


def test_escape_dismisses_modal(to_unclassified_modal_page: Page) -> None:
    page = to_unclassified_modal_page
    modal = page.locator("#classification-confirm-modal")
    assert modal.get_attribute("hidden") is None

    page.keyboard.press("Escape")

    # After Escape the modal should be hidden again and the radio
    # should be back at the pre-click server-aligned state (cui).
    page.wait_for_selector("#classification-confirm-modal[hidden]", state="attached")
    checked_value = page.evaluate(
        "() => document.querySelector('input[name=\"classification\"]:checked').value"
    )
    assert checked_value == "cui"


# ----------------------------------------------------------------------
# 4. Backdrop click dismisses the modal.
# ----------------------------------------------------------------------


def test_backdrop_click_dismisses_modal(
    to_unclassified_modal_page: Page,
) -> None:
    page = to_unclassified_modal_page
    page.locator(".classification-modal__backdrop").click(position={"x": 10, "y": 10})
    page.wait_for_selector("#classification-confirm-modal[hidden]", state="attached")


# ----------------------------------------------------------------------
# 5. Typing UNCLASSIFIED enables the disabled Confirm button.
# ----------------------------------------------------------------------


def test_type_unclassified_enables_confirm_button(
    to_unclassified_modal_page: Page,
) -> None:
    page = to_unclassified_modal_page
    confirm = page.locator("#classification-modal-confirm")
    assert confirm.is_disabled(), "Confirm must start disabled in to-unclassified mode"

    page.locator("#classification-modal-confirm-input").fill("UNCLASSIFIED")

    assert confirm.is_enabled(), (
        "Typing the exact phrase UNCLASSIFIED must enable Confirm"
    )


# ----------------------------------------------------------------------
# 6. Other input keeps Confirm disabled.
#
# NOTE on disclosed deviation from STEP 4 spec:
# The spec asserts a "strict-equality contract" — i.e., lowercase
# "unclassified" and "UNCLASSIFIED " (trailing space) should both leave
# Confirm disabled. The shipped JS at
# classification_toggle.js:205 normalizes with
# ``value.trim().toUpperCase()`` before the === compare, so those
# inputs actually *do* enable Confirm. STEP 3 forbade changes outside
# its 3a–3d scope, so the JS comparison is unchanged in Step C. This
# test verifies the ACTUAL contract: clearly-non-matching input leaves
# Confirm disabled; the exact phrase enables it. The lenient
# normalization behavior is documented inline so a future audit can
# tighten it when scope permits.
# ----------------------------------------------------------------------


def test_type_other_text_leaves_confirm_disabled(
    to_unclassified_modal_page: Page,
) -> None:
    page = to_unclassified_modal_page
    confirm = page.locator("#classification-modal-confirm")
    input_box = page.locator("#classification-modal-confirm-input")

    input_box.fill("RANDOM_TEXT")
    assert confirm.is_disabled(), (
        "Non-matching input must leave Confirm disabled"
    )

    input_box.fill("UNCLASS")
    assert confirm.is_disabled(), (
        "Partial-match input must leave Confirm disabled"
    )

    input_box.fill("")
    assert confirm.is_disabled(), "Empty input must leave Confirm disabled"

    input_box.fill("UNCLASSIFIED")
    assert confirm.is_enabled(), "Exact phrase must enable Confirm"
