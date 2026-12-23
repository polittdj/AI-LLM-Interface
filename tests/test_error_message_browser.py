"""Runtime coverage for the terminal error handlers.

`HANDOFF.md §6.1 A2` recorded the gap these close: the handlers rewritten
in #95 are verified by source assertions only. No test in this repository
submitted a form and intercepted the request, so no test had ever seen
one of these messages rendered. The proof that the gap was real is blunt
— every terminal handler in the tree was rewritten and the suite went
from 1950 passed to 1950 passed, unchanged.

Each of the three failure classes is produced here the way a browser
would actually produce it, using Playwright request interception:

* **transport** — ``route.abort()``. The request never reaches the
  server, which is what a dropped connection looks like to ``fetch``.
* **non-2xx** — ``route.fulfill(status=500)``. The server answered and
  refused.
* **post-success render** — ``route.fulfill(status=2xx)`` *and* a DOM
  primitive made to throw, so the server completes the work and the page
  then fails to redraw. This is the class the handlers used to report as
  a failed request, and the one that matters: telling an analyst a CUI
  classification change did not happen when the server accepted it with
  200 is the dangerous direction to be wrong in.

The injections are chosen to be surgical rather than convenient. The
success path in ``upload.js`` ends in ``appendChild``; its error path
writes ``textContent`` only, so breaking ``appendChild`` breaks exactly
the render and leaves the message able to display. The success path in
``classification_toggle.js`` calls ``window.setTimeout`` after its DOM
write and its catch does not, so breaking ``setTimeout`` lands in the
post-success branch without disturbing the branch under test.
"""

from __future__ import annotations

import pathlib
import socket
import threading
from collections.abc import Callable, Iterator

import pytest
from flask import Flask

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Page, Route  # noqa: E402

pytestmark = pytest.mark.browser


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def live_servers(
    tmp_path_factory: pytest.TempPathFactory, build_app: Callable[..., Flask]
) -> Iterator[dict[bool, str]]:
    """Two Flask servers on free local ports, with CUI safe mode off.

    One per kind of launch, keyed by whether the legacy schedule pages
    are on. ``classification_toggle.js`` and ``upload.js`` run on those
    pages. The chat composer is tested on what a stock launch serves,
    which has none of them (operator ruling 2026-12-22).

    Safe mode disables the unclassified radio, which would make the
    classification tests unable to reach the handler they are about to
    intercept.
    """
    from werkzeug.serving import make_server

    from app.config import Config

    upload_root = pathlib.Path(tmp_path_factory.mktemp("uploads"))
    original_cui_safe = Config.CUI_SAFE_MODE
    original_upload_root = Config.UPLOAD_ROOT
    Config.CUI_SAFE_MODE = False
    Config.UPLOAD_ROOT = upload_root

    running = []
    try:
        urls: dict[bool, str] = {}
        for legacy_dashboard in (False, True):
            app = build_app(legacy_dashboard=legacy_dashboard)
            port = _free_port()
            server = make_server("127.0.0.1", port, app)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            running.append((server, thread))
            urls[legacy_dashboard] = f"http://127.0.0.1:{port}"
        yield urls
    finally:
        for server, thread in running:
            server.shutdown()
            thread.join(timeout=5)
        Config.CUI_SAFE_MODE = original_cui_safe
        Config.UPLOAD_ROOT = original_upload_root


@pytest.fixture()
def live_server(request: pytest.FixtureRequest, live_servers: dict[bool, str]) -> str:
    """This test's server: the legacy pages only for a ``legacy_dashboard`` test."""
    return live_servers[request.node.get_closest_marker("legacy_dashboard") is not None]


@pytest.fixture()
def page(playwright_browser, live_server: str) -> Iterator[Page]:
    context = playwright_browser.new_context()
    page = context.new_page()
    yield page
    context.close()


def _open_dashboard(page: Page, base_url: str) -> None:
    """Upload a schedule through the API, then open its dashboard."""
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
    file_id = upload.json()["file_id"]
    page.goto(f"{base_url}/dashboard/{file_id}")
    page.wait_for_selector("#classification-toggle")


def _open_confirm_modal(page: Page) -> None:
    page.click('input[name="classification"][value="unclassified"]')
    page.wait_for_selector("#classification-confirm-modal:not([hidden])")
    page.fill("#classification-modal-confirm-input", "UNCLASSIFIED")
    page.wait_for_selector("#classification-modal-confirm:not([disabled])")


def _modal_status(page: Page) -> str:
    page.wait_for_function(
        "() => document.getElementById('classification-modal-status')"
        ".textContent.trim() !== 'Updating classification…'"
    )
    return page.inner_text("#classification-modal-status")


# ---------------------------------------------------------------------------
# classification_toggle.js — the CUI-critical handler
# ---------------------------------------------------------------------------


@pytest.mark.legacy_dashboard
def test_classification_transport_failure_says_nothing_changed(
    page: Page, live_server: str
) -> None:
    """Nothing reached the server, so nothing happened. Say so."""
    _open_dashboard(page, live_server)
    page.route("**/classification", lambda route: route.abort())
    _open_confirm_modal(page)
    page.click("#classification-modal-confirm")

    status = _modal_status(page)
    assert "Could not reach the server" in status
    assert "was not changed" in status


@pytest.mark.legacy_dashboard
def test_classification_server_refusal_names_the_status(
    page: Page, live_server: str
) -> None:
    """The server answered. Calling that a network fault is a lie."""
    _open_dashboard(page, live_server)
    page.route(
        "**/classification",
        lambda route: route.fulfill(
            status=500, content_type="application/json", body="{}"
        ),
    )
    _open_confirm_modal(page)
    page.click("#classification-modal-confirm")

    status = _modal_status(page)
    assert "500" in status, f"the status code is the useful part: {status!r}"
    assert "was not changed" in status
    assert "Could not reach the server" not in status


@pytest.mark.legacy_dashboard
def test_classification_render_fault_admits_the_change_happened(
    page: Page, live_server: str
) -> None:
    """The regression that motivated all of this.

    The server accepted the classification change with 200. The page then
    failed to redraw. Before #95 the analyst was told "Network or server
    error", i.e. that their CUI classification had not changed when it
    had.
    """
    _open_dashboard(page, live_server)
    page.route(
        "**/classification",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body='{"classification": "unclassified"}',
        ),
    )
    # setTimeout is called after the success branch's DOM write and never
    # by the catch, so this lands squarely in the post-success class.
    page.evaluate(
        "() => { window.setTimeout = () => { throw new Error('render fault'); }; }"
    )
    _open_confirm_modal(page)
    page.click("#classification-modal-confirm")

    status = _modal_status(page)
    assert "WAS changed on the server" in status, (
        f"a 200 reported as a failure is the defect this closes: {status!r}"
    )
    assert "Reload" in status
    assert "was not changed" not in status


# ---------------------------------------------------------------------------
# upload.js
# ---------------------------------------------------------------------------


def _upload_a_file(page: Page) -> None:
    page.set_input_files(
        "#file-input",
        files=[
            {
                "name": "schedule.mpp",
                "mimeType": "application/octet-stream",
                "buffer": b"hello world",
            }
        ],
    )


def _upload_status(page: Page) -> str:
    page.wait_for_function(
        "() => { const el = document.getElementById('upload-status');"
        " return el && el.textContent.trim() && "
        "!el.textContent.startsWith('Uploading'); }"
    )
    return page.inner_text("#upload-status")


@pytest.mark.legacy_dashboard
def test_upload_transport_failure_says_the_server_was_not_reached(
    page: Page, live_server: str
) -> None:
    page.goto(f"{live_server}/")
    page.wait_for_selector("#file-input", state="attached")
    page.route("**/upload", lambda route: route.abort())
    _upload_a_file(page)

    status = _upload_status(page)
    assert "could not reach the server" in status.lower()


@pytest.mark.legacy_dashboard
def test_upload_render_fault_does_not_claim_the_upload_failed(
    page: Page, live_server: str
) -> None:
    """A 201 means the file is on the server.

    Reporting that as a failed upload makes the analyst retry, which
    uploads a duplicate.
    """
    page.goto(f"{live_server}/")
    page.wait_for_selector("#file-input", state="attached")

    def _created(route: Route) -> None:
        route.fulfill(
            status=201,
            content_type="application/json",
            body='{"file_id": "abc123", "original_filename": "schedule.mpp",'
            ' "size_bytes": 11}',
        )

    page.route("**/upload", _created)
    # The success path ends in appendChild; setStatus writes textContent
    # only, so the message can still be displayed after this.
    page.evaluate(
        "() => { Element.prototype.appendChild = function () {"
        " throw new Error('render fault'); }; }"
    )
    _upload_a_file(page)

    status = _upload_status(page)
    assert "completed on the server" in status.lower(), (
        f"the file is stored; this must not read as a failure: {status!r}"
    )
    assert "Reload" in status


# ---------------------------------------------------------------------------
# chat.js — the composer that used to stay dead
# ---------------------------------------------------------------------------


def test_chat_transport_failure_reports_and_frees_the_composer(
    page: Page, live_server: str
) -> None:
    """The worst of the family, because it was silent.

    ``send()`` disables the composer before its fetch, and the
    ``finally`` that re-enables it guards only the stream read loop,
    which a rejected fetch never reaches. A dropped connection therefore
    rendered the analyst's message, showed no error at all, and left the
    composer dead until the page was reloaded.
    """
    page.goto(f"{live_server}/chat")
    page.wait_for_selector("#composer-input")
    page.route("**/chat/conversations/*/messages", lambda route: route.abort())

    page.fill("#composer-input", "does the float on task 1200 hold?")
    page.click("#send")

    page.wait_for_selector(".turn.error")
    assert "was not reached" in page.inner_text(".turn.error")
    assert not page.is_disabled("#send"), (
        "the composer must be usable again; a wedged input box means a reload"
    )
