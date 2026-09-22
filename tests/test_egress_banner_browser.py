"""The banner must not claim an egress path the tool cannot use.

**Reproduced across two real OS processes, 2026-09-22.** The credential
store is a module-global `InMemoryCredentialStore`; it dies with the
interpreter while the signed Flask session cookie replays intact —
`FLASK_SECRET_KEY` is stable by construction, since `create_app()`
raises rather than minting one. So after a restart the browser returns
with its gateway selection, its model and its attestation flag, and no
credential.

In that state `applyEgressBanner` rendered, at first paint:

    REMOTE GATEWAY ACTIVE. nasa-fast-luna — https://proxy.fast.luna.nasa.gov.
    Message content and attachment text are transmitted off this workstation.

...while every send was refused 409 and the endpoint had received
nothing. It was gated on `selected_gateway_id && operator_attested`,
both cookie-resident, neither consulting the store. The *honest*
indicator — "No key saved for this gateway" — was correct the whole
time and lives inside a `hidden` drawer. The false one was on screen.

That is `HANDOFF.md §8.1o`'s drift with the sign reversed: **a false
assurance that CUI is leaving, rather than a false refusal.** For a
tool whose CUI defence is that the analyst can see what leaves, that is
the worse of the two directions, and it is the reason this is asserted
in a browser rather than by reading the source.

**Mutation-tested**: restore the two-term `active` condition and both
tests go red.
"""

from __future__ import annotations

import pathlib
import socket
import threading
from collections.abc import Iterator

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Page  # noqa: E402

pytestmark = pytest.mark.browser

_GATEWAY = "nasa-fast-luna"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    import os

    from werkzeug.serving import make_server

    from app import create_app

    root = pathlib.Path(tmp_path_factory.mktemp("banner_projects"))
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


_CONFIGURE = """
async ([gateway, key]) => {
  const body = { gateway_id: gateway, operator_attested: true };
  if (key !== null) body.api_key = key;
  const r = await fetch('/ai-settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return { status: r.status, body: await r.json() };
}
"""

_STATE = """
async () => {
  const r = await fetch('/ai-settings');
  return await r.json();
}
"""


def test_the_banner_does_not_claim_egress_without_a_credential(page: Page):
    """The operator's exact state: selected, attested, no key."""
    result = page.evaluate(_CONFIGURE, [_GATEWAY, None])
    assert result["status"] == 200, result

    page.reload()
    page.wait_for_selector("#composer")

    state = page.evaluate(_STATE)
    # No skip. A skipped test is a test that did not run, and the whole
    # point of this file is that this exact state renders wrongly.
    assert state["selected_gateway_id"] == _GATEWAY
    assert state["operator_attested"] is True
    assert state["credential_present"] is False

    banner = page.locator("#egress-banner")
    assert not banner.is_hidden(), "a selected-but-unusable gateway showed nothing"

    text = banner.inner_text()
    assert "NOT USABLE" in text
    assert "nothing is being transmitted" in text
    # The sentence that was false. It must not be on screen in this state.
    assert "are transmitted off this" not in text
    assert "not-ready" in (banner.get_attribute("class") or "")


def test_the_banner_does_claim_egress_once_a_credential_is_loaded(page: Page):
    """Negative control. Without it, deleting the banner passes the test above."""
    result = page.evaluate(_CONFIGURE, [_GATEWAY, "sk-live-abcdef123456"])
    assert result["status"] == 200, result

    page.reload()
    page.wait_for_selector("#composer")

    state = page.evaluate(_STATE)
    assert state["credential_present"] is True
    assert state["operator_attested"] is True

    text = page.locator("#egress-banner").inner_text()
    assert "REMOTE GATEWAY ACTIVE" in text
    assert "are transmitted off this" in text
    assert "NOT USABLE" not in text
