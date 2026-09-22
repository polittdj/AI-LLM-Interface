"""Runtime coverage for the project workspace bar.

`HANDOFF.md §5 Trap 3` is why these can exist: the shared
``playwright_browser`` fixture falls back to the container's Chromium,
so a UI change is now observable locally rather than only in CI. A
project selector verified by reading the template is not verified —
the markup can be perfect while nothing populates it, and the two are
indistinguishable from a Python test.

The escalation test is the one that matters. A CUI workspace selected
inside an unclassified session must repaint the badge to CUI and say
why, *before* the analyst sends anything. The server refuses the send
regardless — that is asserted in ``tests/test_project_workspace.py`` —
but a refusal arriving after the question has been typed is a worse
place to learn it, and a badge still reading UNCLASSIFIED while the
gate has moved to CUI is the screen telling the analyst something
untrue about where their material may go.
"""

from __future__ import annotations

import io
import pathlib
import socket
import threading
from collections.abc import Iterator

import pytest
from openpyxl import Workbook

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Page  # noqa: E402

pytestmark = pytest.mark.browser


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _xlsx(cell_text: str) -> bytes:
    workbook = Workbook()
    workbook.active["A1"] = cell_text
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Flask on a free local port, with CUI-safe mode off.

    Safe mode refuses to set a session to ``unclassified``, which is the
    starting state the escalation test needs in order to observe an
    escalation at all.
    """
    import os

    from werkzeug.serving import make_server

    from app import create_app
    from app.config import Config

    root = pathlib.Path(tmp_path_factory.mktemp("projects"))
    original_root = os.environ.get("PROJECT_ROOT")
    original_cui_safe = Config.CUI_SAFE_MODE
    os.environ["PROJECT_ROOT"] = str(root)
    Config.CUI_SAFE_MODE = False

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
        if original_root is None:
            os.environ.pop("PROJECT_ROOT", None)
        else:
            os.environ["PROJECT_ROOT"] = original_root


@pytest.fixture()
def page(playwright_browser, live_server: str) -> Iterator[Page]:
    context = playwright_browser.new_context()
    page = context.new_page()
    yield page
    context.close()


def _create_project(
    page: Page, base_url: str, name: str, classification: str = "cui"
) -> str:
    response = page.request.post(
        f"{base_url}/projects",
        data={"name": name, "classification": classification},
    )
    assert response.ok, response.text()
    return response.json()["project_id"]


def _add_document(page: Page, base_url: str, project_id: str, text: str) -> None:
    response = page.request.post(
        f"{base_url}/projects/{project_id}/documents",
        multipart={
            "file": {
                "name": "exhibit.xlsx",
                "mimeType": (
                    "application/vnd.openxmlformats-officedocument"
                    ".spreadsheetml.sheet"
                ),
                "buffer": _xlsx(text),
            }
        },
    )
    assert response.ok, response.text()


def _open_chat(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/chat")
    page.wait_for_selector("#project-bar")


def _wait_for_option(page: Page, project_id: str) -> None:
    """Wait for an option to be *attached*, not visible.

    An ``<option>`` inside a closed ``<select>`` is never visible, and
    ``wait_for_selector`` defaults to waiting for visibility — so the
    obvious call times out after thirty seconds against a selector that
    is populated correctly. Worth the helper: the failure reads like a
    broken feature and is a broken test.
    """
    page.wait_for_selector(
        f'#project-select option[value="{project_id}"]', state="attached"
    )


def _select_project(page: Page, project_id: str) -> None:
    """Select, and wait for the server round trip rather than the DOM value.

    ``select_option`` sets ``select.value`` **synchronously**, so waiting
    on that value proves nothing — it is already correct before the
    change handler has sent anything at all. A test that waits on it and
    then navigates cancels the in-flight PUT, and the selection is
    silently lost. That is not hypothetical: this file passed in
    isolation and failed the one reload test in the full suite, because
    under load the request lost a race it had been winning.

    The response, then the repaint it drives, are the real signals.
    """
    with page.expect_response(
        lambda response: response.request.method == "PUT"
        and response.url.endswith("/project")
    ):
        page.select_option("#project-select", project_id)

    # The bar repaints from the response body, so the round trip alone
    # is not enough — wait for the paint it causes.
    if project_id:
        page.wait_for_selector("#add-document", state="visible")
    else:
        # state= is not optional here: the default waits for visibility,
        # and an element asserted to be hidden never becomes visible.
        page.wait_for_selector("#add-document", state="hidden")


# ---------------------------------------------------------------------------
# the selector
# ---------------------------------------------------------------------------


def test_the_bar_renders_with_no_project_selected(page: Page, live_server: str):
    _open_chat(page, live_server)
    assert page.input_value("#project-select") == ""
    # The add control is meaningless without a workspace to add to.
    assert page.is_hidden("#add-document")
    assert page.is_hidden("#project-note")


def test_existing_workspaces_appear_in_the_selector(page: Page, live_server: str):
    project_id = _create_project(page, live_server, "Claim 14")
    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    assert "Claim 14" in page.inner_text("#project-select")
    assert "CUI" in page.inner_text("#project-select")


def test_selecting_a_workspace_reveals_the_add_control(page: Page, live_server: str):
    project_id = _create_project(page, live_server, "Claim 15")
    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    _select_project(page, project_id)
    page.wait_for_selector("#add-document:not([hidden])")


def test_the_selection_survives_a_reload(page: Page, live_server: str):
    """It is stored on the conversation, so reopening it must restore it."""
    project_id = _create_project(page, live_server, "Claim 16")
    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    _select_project(page, project_id)

    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    # The rail reopens the conversation, which repaints the bar from the
    # server rather than from anything this page remembered.
    page.click("#conversation-list button")
    page.wait_for_function(
        "id => document.getElementById('project-select').value === id",
        arg=project_id,
    )


# ---------------------------------------------------------------------------
# documents
# ---------------------------------------------------------------------------


def test_workspace_documents_render_and_can_be_removed(
    page: Page, live_server: str
):
    project_id = _create_project(page, live_server, "Claim 17")
    _add_document(page, live_server, project_id, "float consumed on task 1200")

    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    _select_project(page, project_id)

    page.wait_for_selector("#project-documents li")
    assert "exhibit.xlsx" in page.inner_text("#project-documents")

    page.click("#project-documents .drop")
    page.wait_for_function(
        "() => document.querySelectorAll('#project-documents li').length === 0"
    )


def test_a_document_that_extracted_nothing_is_marked_on_screen(
    page: Page, live_server: str
):
    """An analyst must not discover a blank extraction from a thin answer."""
    project_id = _create_project(page, live_server, "Claim 18")
    _add_document(page, live_server, project_id, "")

    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    _select_project(page, project_id)

    page.wait_for_selector("#project-documents li.empty-extraction")
    assert "no text extracted" in page.inner_text("#project-documents")


# ---------------------------------------------------------------------------
# classification escalation — the one that matters
# ---------------------------------------------------------------------------


def test_a_cui_workspace_repaints_an_unclassified_badge(
    page: Page, live_server: str
):
    project_id = _create_project(page, live_server, "Claim 19", "cui")
    assert page.request.post(
        f"{live_server}/classification", data={"classification": "unclassified"}
    ).ok

    _open_chat(page, live_server)
    assert page.inner_text("#classification-badge").strip() == "UNCLASSIFIED"

    _wait_for_option(page, project_id)
    _select_project(page, project_id)

    page.wait_for_function(
        "() => document.getElementById('classification-badge')"
        ".textContent.trim() === 'CUI'"
    )
    page.wait_for_selector("#project-note:not([hidden])")
    note = page.inner_text("#project-note")
    assert "more restrictive" in note
    assert "refused" in note


def test_clearing_the_workspace_restores_the_session_badge(
    page: Page, live_server: str
):
    project_id = _create_project(page, live_server, "Claim 20", "cui")
    assert page.request.post(
        f"{live_server}/classification", data={"classification": "unclassified"}
    ).ok

    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    _select_project(page, project_id)
    page.wait_for_selector("#project-note:not([hidden])")

    _select_project(page, "")
    page.wait_for_function(
        "() => document.getElementById('classification-badge')"
        ".textContent.trim() === 'UNCLASSIFIED'"
    )
    assert page.is_hidden("#project-note")


def test_an_unclassified_workspace_shows_no_escalation_note(
    page: Page, live_server: str
):
    project_id = _create_project(page, live_server, "Claim 21", "unclassified")
    assert page.request.post(
        f"{live_server}/classification", data={"classification": "unclassified"}
    ).ok

    _open_chat(page, live_server)
    _wait_for_option(page, project_id)
    _select_project(page, project_id)
    page.wait_for_selector("#add-document:not([hidden])")
    assert page.is_hidden("#project-note")


# ---------------------------------------------------------------------------
# gateway settings panel — blocking vs advisory
# ---------------------------------------------------------------------------


def _open_settings(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/chat")
    page.wait_for_selector("#open-settings")
    page.click("#open-settings")
    page.wait_for_selector("#gateway-select")


def test_the_shipped_gateway_is_not_labelled_unusable(page: Page, live_server: str):
    """The screen must not refuse on the engine's behalf.

    Until 2026-09-22 this option read "… — not usable for cui" and a
    warning panel below it read "This endpoint cannot receive cui
    content", about the only gateway in the registry — one that
    ``resolve_gateway`` accepts the moment the attestation box is
    ticked. Asserting this from Python would have proved nothing: the
    route could return the right JSON while the option text was built
    from a stale field, and the two are indistinguishable without a
    browser.
    """
    _open_settings(page, live_server)

    labels = page.locator("#gateway-select option").all_text_contents()
    assert any("NASA FAST/LUNA" in text for text in labels)
    assert not any("not usable" in text for text in labels)


def test_paperwork_reads_as_advice_and_blocking_stays_silent(
    page: Page, live_server: str
):
    """Two panels, and only the advisory one appears for this registry.

    ``hidden`` is asserted through the property rather than
    ``wait_for_selector``, which defaults to ``state="visible"`` and
    would spend thirty seconds timing out against markup that is
    behaving exactly as intended — ``NEXT-SESSION-PROMPT.md §1``.
    """
    _open_settings(page, live_server)
    page.select_option("#gateway-select", "nasa-fast-luna")

    advisories = page.locator("#gateway-advisories")
    page.wait_for_function(
        "() => !document.getElementById('gateway-advisories').hidden"
    )

    text = advisories.text_content() or ""
    assert "Usable." in text
    assert "ATO reference" in text
    assert "cannot receive" not in text

    assert page.locator("#gateway-problems").get_attribute("hidden") is not None
