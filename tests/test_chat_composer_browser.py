"""The composer must never die silently.

**This file exists because of a live incident on 2026-09-22.** The
operator reported getting no response of any kind, from a project
workspace and from a plain conversation alike. Their egress log showed
no chat request had reached the gateway in fifty minutes — so the
request was never being made, and the fault was in the browser.

**A theory that did not survive its own mutation test, recorded
because the discipline is the point.** The first suspect was ``send()``
clearing ``sending`` in a ``finally`` whose first statement was
``body.parentElement.classList.remove(...)``: detach the node, the line
throws, ``sending`` stays true, and ``if (sending) return`` swallows
every later attempt in silence. A browser test was written for it and
**passed with the original ordering restored**, which means it never
tested anything. The reason is a DOM detail the theory got wrong:
``body.parentElement`` is the *wrapper* div, and emptying
``#transcript`` detaches the wrapper while leaving the body its child.
It is never null, and the line never threw. The test was deleted; the
ordering was kept as hardening and is claimed as nothing more.

What remains here is the one silent path in this file that is real and
does fail without its fix: a send while an answer is being given. A bare
``return`` is indistinguishable from a broken key, a dead server, and a
tool that has decided to ignore you. It used to be refused out loud;
since 2026-12-23 the message is held, in sight, and sent when the answer
is complete (``tests/test_chat_answering_browser.py`` has the rest).
"""

from __future__ import annotations

import pathlib
import socket
import threading
import time
from collections.abc import Iterator

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Page  # noqa: E402

pytestmark = pytest.mark.browser


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A server whose backend streams slowly enough to interrupt.

    The stub is installed by patching the route's ``select_client``
    directly. The server thread runs in this process, so the patch is
    visible to it — no network, and no real backend.
    """
    import os

    from werkzeug.serving import make_server

    import app.routes.chat as chat_route
    from app import create_app
    from tests._utils import StubAIClient

    class _Slow(StubAIClient):
        def chat(self, messages):
            yield "partial answer… "
            time.sleep(1.5)
            yield "and the rest."

    original_select = chat_route.select_client
    chat_route.select_client = lambda *a, **k: _Slow()

    root = pathlib.Path(tmp_path_factory.mktemp("composer_projects"))
    original_root = os.environ.get("PROJECT_ROOT")
    os.environ["PROJECT_ROOT"] = str(root)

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
        chat_route.select_client = original_select
        if original_root is None:
            os.environ.pop("PROJECT_ROOT", None)
        else:
            os.environ["PROJECT_ROOT"] = original_root


@pytest.fixture()
def page(playwright_browser, live_server: str) -> Iterator[Page]:
    context = playwright_browser.new_context()
    page = context.new_page()
    page.goto(f"{live_server}/chat")
    page.wait_for_selector("#composer")
    yield page
    context.close()


def _ask(page: Page, text: str) -> None:
    page.fill("#composer-input", text)
    page.click("#send")


def test_a_send_arriving_mid_stream_is_held_in_sight(page: Page):
    """Whatever becomes of a message, the analyst sees it."""
    _ask(page, "first question")
    page.wait_for_function(
        "() => document.querySelector('#transcript .turn.assistant .body')"
        "?.textContent.includes('partial')"
    )

    page.fill("#composer-input", "impatient second question")
    page.press("#composer-input", "Enter")
    assert page.text_content("#held-list .held-text") == "impatient second question"
    assert page.input_value("#composer-input") == ""

    page.wait_for_function(
        "() => [...document.querySelectorAll('#transcript .turn.user .body')]"
        ".map((body) => body.textContent).join() === "
        "'first question,impatient second question'"
    )
    page.wait_for_selector("#held", state="hidden")
