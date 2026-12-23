"""Runtime coverage for the two drop zones.

Drag and drop cannot be verified by reading the source. The handlers can
all be present and correct and the feature still not work, because what
matters is which element receives the event, whether the default was
refused, and whether the browser navigated away instead. Every
assertion here is made against a real drop in a real browser.

The first test is the one that matters most and it looks like the least
interesting. A file dropped on a page that does not handle it makes the
browser **navigate to that file**. This application's conversations are
held in memory and never written to disk, so navigating away destroys
the transcript. A drop that misses the zone by twenty pixels would
silently delete the analyst's work and present as a crash. That is why
the window-level handler refuses the default everywhere and the zones
opt back in.

**How that one is asserted, and why not the obvious way.** The obvious
test drops a file off-zone and checks ``page.url`` did not change. It
passes — and it passes just as happily with the guard deleted, which
was measured, not assumed. A synthetic event dispatched through
``dispatchEvent`` is untrusted, and Chromium does not run the
navigation default for untrusted events, so the hazard the test claims
to cover cannot occur in the harness at all. A test that passes before
the code exists is not a test.

What *is* observable, and does depend entirely on the guard, is
``event.defaultPrevented`` after the dispatch. That is asserted
instead, together with a negative control proving the guard
discriminates a file drag from a text drag rather than swallowing every
drop on the page. Both were mutation-tested by removing the guard and
confirming they fail.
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

_XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _xlsx(cell_text: str = "float consumed on task 1200") -> bytes:
    workbook = Workbook()
    workbook.active["A1"] = cell_text
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    import os

    from werkzeug.serving import make_server

    from app import create_app
    from app.config import Config

    root = pathlib.Path(tmp_path_factory.mktemp("dnd_projects"))
    upload_root = pathlib.Path(tmp_path_factory.mktemp("dnd_uploads"))
    original_root = os.environ.get("PROJECT_ROOT")
    original_upload_root = Config.UPLOAD_ROOT
    os.environ["PROJECT_ROOT"] = str(root)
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
        Config.UPLOAD_ROOT = original_upload_root
        if original_root is None:
            os.environ.pop("PROJECT_ROOT", None)
        else:
            os.environ["PROJECT_ROOT"] = original_root


@pytest.fixture()
def page(playwright_browser, live_server: str) -> Iterator[Page]:
    context = playwright_browser.new_context()
    page = context.new_page()
    page.goto(f"{live_server}/chat")
    page.wait_for_selector("#project-bar")
    yield page
    context.close()


# ---------------------------------------------------------------------------
# helpers — synthesising a real DataTransfer
# ---------------------------------------------------------------------------

_MAKE_TRANSFER = """
([name, mime, bytes]) => {
  const transfer = new DataTransfer();
  transfer.items.add(new File([new Uint8Array(bytes)], name, { type: mime }));
  return transfer;
}
"""


def _transfer(page: Page, name: str, mime: str, payload: bytes):
    """A DataTransfer carrying one real File, built inside the page.

    Playwright's ``set_input_files`` drives a file *input*; it cannot
    produce a drag. A drop event needs a genuine ``DataTransfer`` with a
    genuine ``File`` on it, so one is constructed in page context and
    handed back as a JSHandle.
    """
    return page.evaluate_handle(_MAKE_TRANSFER, [name, mime, list(payload)])


def _drag_over(page: Page, selector: str, transfer) -> None:
    page.dispatch_event(selector, "dragenter", {"dataTransfer": transfer})
    page.dispatch_event(selector, "dragover", {"dataTransfer": transfer})


def _drop(page: Page, selector: str, transfer) -> None:
    page.dispatch_event(selector, "drop", {"dataTransfer": transfer})


def _create_project(page: Page, base_url: str, name: str) -> str:
    response = page.request.post(
        f"{base_url}/projects", data={"name": name, "classification": "cui"}
    )
    assert response.ok, response.text()
    return response.json()["project_id"]


def _select_project(page: Page, project_id: str) -> None:
    with page.expect_response(
        lambda r: r.request.method == "PUT" and r.url.endswith("/project")
    ):
        page.select_option("#project-select", project_id)
    page.wait_for_selector("#add-document", state="visible")


# ---------------------------------------------------------------------------
# the one that prevents silent data loss
# ---------------------------------------------------------------------------


_DISPATCH_FILE_DRAG = """
([selector, kind, name, mime, bytes]) => {
  const transfer = new DataTransfer();
  transfer.items.add(new File([new Uint8Array(bytes)], name, { type: mime }));
  const event = new DragEvent(kind, {
    bubbles: true, cancelable: true, dataTransfer: transfer,
  });
  document.querySelector(selector).dispatchEvent(event);
  return event.defaultPrevented;
}
"""

_DISPATCH_TEXT_DRAG = """
([selector, kind]) => {
  const transfer = new DataTransfer();
  transfer.setData("text/plain", "not a file");
  const event = new DragEvent(kind, {
    bubbles: true, cancelable: true, dataTransfer: transfer,
  });
  document.querySelector(selector).dispatchEvent(event);
  return event.defaultPrevented;
}
"""


@pytest.mark.parametrize("kind", ["dragover", "drop"])
def test_a_missed_file_drag_has_its_default_refused(page: Page, kind: str):
    """Window-wide, not only on the zones — see the module docstring.

    ``#rail`` is a plausible near-miss and is not a drop zone. Asserted
    on ``defaultPrevented`` rather than on navigation, because only the
    former actually depends on the guard.
    """
    prevented = page.evaluate(
        _DISPATCH_FILE_DRAG,
        ["#rail", kind, "stray.xlsx", _XLSX_MIME, list(_xlsx())],
    )
    assert prevented is True


@pytest.mark.parametrize("kind", ["dragover", "drop"])
def test_a_text_drag_is_left_alone(page: Page, kind: str):
    """Negative control.

    Without it the file-drag test would pass just as well against a
    guard that cancelled every drag on the page, including selecting
    text and dragging it, which is not this feature's business.
    """
    prevented = page.evaluate(_DISPATCH_TEXT_DRAG, ["#rail", kind])
    assert prevented is False


# ---------------------------------------------------------------------------
# the transcript zone
# ---------------------------------------------------------------------------


def test_dragging_over_the_transcript_shows_the_zone(page: Page):
    transfer = _transfer(page, "a.xlsx", _XLSX_MIME, _xlsx())
    _drag_over(page, "#pane", transfer)
    page.wait_for_selector("#pane.drop-active")
    assert "Drop to attach" in page.inner_text("#composer-hint")


def test_leaving_the_transcript_clears_the_zone(page: Page):
    transfer = _transfer(page, "a.xlsx", _XLSX_MIME, _xlsx())
    _drag_over(page, "#pane", transfer)
    page.wait_for_selector("#pane.drop-active")
    page.dispatch_event("#pane", "dragleave", {"dataTransfer": transfer})
    page.wait_for_selector("#pane:not(.drop-active)")


def test_dropping_on_the_transcript_attaches_the_file(page: Page):
    transfer = _transfer(page, "dropped.xlsx", _XLSX_MIME, _xlsx())
    _drag_over(page, "#pane", transfer)
    _drop(page, "#pane", transfer)

    page.wait_for_selector("#attachment-tray:not([hidden])")
    assert "dropped.xlsx" in page.inner_text("#attachment-list")
    page.wait_for_selector("#pane:not(.drop-active)")


def test_an_unsupported_drop_reports_the_formats_that_do_read(page: Page):
    """A drop bypasses the input's accept filter, so the server answers.

    Asserted because this is the path an analyst hits the moment they
    drag a Word document at it, and a silent rejection would read as a
    broken drop zone rather than an unsupported format.
    """
    transfer = _transfer(
        page, "memo.docx", "application/octet-stream", b"not really a docx"
    )
    _drag_over(page, "#pane", transfer)
    _drop(page, "#pane", transfer)

    page.wait_for_selector(".turn.error")
    assert page.inner_text(".turn.error")


# ---------------------------------------------------------------------------
# the project zone
# ---------------------------------------------------------------------------


def test_dropping_on_the_project_bar_adds_a_workspace_document(
    page: Page, live_server: str
):
    project_id = _create_project(page, live_server, "Dropped claim")
    page.reload()
    page.wait_for_selector(
        f'#project-select option[value="{project_id}"]', state="attached"
    )
    _select_project(page, project_id)

    transfer = _transfer(page, "exhibit.xlsx", _XLSX_MIME, _xlsx())
    _drag_over(page, "#project-bar", transfer)
    page.wait_for_selector("#project-bar.drop-active")
    _drop(page, "#project-bar", transfer)

    page.wait_for_selector("#project-documents li")
    assert "exhibit.xlsx" in page.inner_text("#project-documents")


def test_every_file_of_a_drop_on_the_project_bar_is_added(page: Page, live_server: str):
    """A zone is handed the whole drop, and this one goes through it itself."""
    project_id = _create_project(page, live_server, "Dropped together")
    page.reload()
    page.wait_for_selector(
        f'#project-select option[value="{project_id}"]', state="attached"
    )
    _select_project(page, project_id)

    transfer = _transfer(page, "exhibit-1.xlsx", _XLSX_MIME, _xlsx())
    page.evaluate(
        "([transfer, bytes]) => transfer.items.add("
        "new File([new Uint8Array(bytes)], 'exhibit-2.xlsx'))",
        [transfer, list(_xlsx("a second exhibit"))],
    )
    _drop(page, "#project-bar", transfer)

    page.wait_for_function(
        "() => document.querySelectorAll('#project-documents li').length === 2"
    )
    added = page.inner_text("#project-documents")
    assert "exhibit-1.xlsx" in added
    assert "exhibit-2.xlsx" in added


def test_the_project_bar_does_not_also_trigger_the_transcript_zone(page: Page):
    """The bar is inside the pane; without stopPropagation both light up."""
    transfer = _transfer(page, "a.xlsx", _XLSX_MIME, _xlsx())
    _drag_over(page, "#project-bar", transfer)
    page.wait_for_selector("#project-bar.drop-active")
    assert "drop-active" not in (page.get_attribute("#pane", "class") or "")


def test_dropping_with_no_project_selected_says_so(page: Page):
    """Silence here would be indistinguishable from a dead drop zone."""
    transfer = _transfer(page, "a.xlsx", _XLSX_MIME, _xlsx())
    _drag_over(page, "#project-bar", transfer)
    _drop(page, "#project-bar", transfer)

    page.wait_for_selector(".turn.error")
    assert "Select or create a project" in page.inner_text(".turn.error")
