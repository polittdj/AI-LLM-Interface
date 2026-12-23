"""The legacy schedule pages are off unless one environment variable says so.

Operator ruling 2026-12-22: "i don't want the legacy dashboard." Earlier
the same day the operator wrote that the dashboard, the DCMA 14-point
metrics and the executive summary were never asked for in this tool,
which is for loading native ``.mpp`` files into the Analyst AI chat.

So ``create_app()`` registers the five blueprints of those pages only
when ``LEGACY_DASHBOARD_ENABLED`` is truthy. Off, which is the default,
their addresses are the application's ordinary 404, ``/`` redirects to
``/chat`` and everything the chat uses is untouched, including
``/static``, which the upload page's blueprint used to own. Nothing was
deleted, so on, every page is what it was.

**What is typed by hand here and what is derived.** The five blueprints
and the six the chat needs are typed: they are the ruling. Every address
and method is read from the two applications' URL maps, so a route added
to a legacy blueprint later is covered without anyone remembering this
file.

**"Not found" has to mean "not routed".** ``/dashboard/<id>`` answers a
404 of its own for a file it does not know, so a status code alone would
pass with the dashboard still registered. Each address is therefore held
against the response the application gives to an address that was never
a route, and against the router itself.

Every application under test here is built the way a launch builds one:
the variable is set or removed, then ``create_app()`` is called with no
arguments. The one application that is not is the oracle in ``_alone``,
a bare Flask the five blueprints are registered on by hand, to learn what
they bring without asking ``create_app()``. ``tests/conftest.py`` builds
applications the same way for the rest of the suite, and the last two
sections test that it does and that no test then talks to the wrong one.
"""

from __future__ import annotations

import ast
import collections
import http.client
import os
import pathlib
import re
import runpy
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Generator, Iterable
from html.parser import HTMLParser
from io import BytesIO
from typing import Any
from urllib.parse import urlsplit
from xml.etree import ElementTree

import pytest
from flask import Blueprint, Flask
from flask.testing import FlaskClient
from werkzeug.exceptions import MethodNotAllowed, NotFound

import app as app_package
from app import LEGACY_DASHBOARD_BLUEPRINTS, create_app
from app.config import Config
from app.routes.ai_analyze import ai_analyze_bp
from app.web.dashboard_series_view import dashboard_series_view_bp
from app.web.dashboard_view import dashboard_view_bp
from app.web.upload_routes import upload_bp
from app.web.upload_view import upload_view_bp
from tests import conftest as suite

ENV = "LEGACY_DASHBOARD_ENABLED"
READER_ENV = "SCHEDULE_PARSER_ENABLED"
ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC = pathlib.Path(app_package.__file__).resolve().parent / "web" / "static"

# The ruling, as blueprints. Imported from where each is defined and not
# from ``app.LEGACY_DASHBOARD_BLUEPRINTS``, which is the thing under test.
LEGACY = (
    ai_analyze_bp,
    upload_bp,
    upload_view_bp,
    dashboard_view_bp,
    dashboard_series_view_bp,
)
LEGACY_NAMES = frozenset(blueprint.name for blueprint in LEGACY)

# What the chat page, its settings drawer and the launcher's probe call.
CHAT_NAMES = frozenset(
    {"health", "classification", "ai_settings", "chat", "projects", "chat_view"}
)

TRUTHY = ["1", "true", "yes", "on", "TRUE", "True", "Yes", "ON", " 1 ", "\ton\n", " yes"]
FALSY = [
    "",
    " ",
    "0",
    "false",
    "no",
    "off",
    "2",
    "01",
    "1.0",
    "-1",
    "y",
    "t",
    "enabled",
    "enable",
    "1 1",
    "on!",
    "yes please",
    "none",
    "null",
]

Rule = tuple[str, frozenset[str], str]


def _launch(value: str | None) -> Flask:
    """``create_app()`` as a launch runs it, with the variable at ``value``.

    ``None`` leaves it unset, which is how the launcher starts the tool.
    """
    with pytest.MonkeyPatch.context() as patch:
        if value is None:
            patch.delenv(ENV, raising=False)
        else:
            patch.setenv(ENV, value)
        return create_app()


@pytest.fixture(scope="module")
def off_app() -> Flask:
    return _launch(None)


@pytest.fixture(scope="module")
def on_app() -> Flask:
    return _launch("1")


def _rules(flask_app: Flask) -> set[Rule]:
    return {
        (rule.rule, frozenset(rule.methods or ()), rule.endpoint)
        for rule in flask_app.url_map.iter_rules()
    }


def _served(rules: Iterable[Rule]) -> set[tuple[str, str]]:
    """Every (address pattern, method) pair, whoever answers it."""
    return {(pattern, method) for pattern, methods, _ in rules for method in methods}


def _owner(endpoint: str) -> str:
    """The blueprint an endpoint belongs to; empty for the application's own."""
    return endpoint.split(".")[0] if "." in endpoint else ""


def _alone(blueprints: Iterable[Blueprint]) -> set[Rule]:
    """The rules these blueprints bring to an application that has nothing else."""
    bare = Flask(__name__, static_folder=None)
    for blueprint in blueprints:
        bare.register_blueprint(blueprint)
    return _rules(bare)


def _address(pattern: str) -> str:
    """A concrete address for a rule: a well-formed file id in every slot.

    Well-formed on purpose. With a malformed id the dashboard answers
    400, and a careless status check would catch a registered dashboard
    by luck. With this one it answers its own 404, which is the case
    these tests have to tell apart from "no such route".
    """
    return re.sub(r"<[^>]+>", "0" * 32, pattern)


def _answer(flask_app: Flask, method: str, address: str) -> tuple[int, str, bytes]:
    with flask_app.test_client() as client:
        response = client.open(address, method=method)
        try:
            return response.status_code, response.mimetype, response.get_data()
        finally:
            response.close()


def _routed(flask_app: Flask, method: str, address: str) -> str | None:
    """The endpoint the router picks, or ``None`` where no rule has that address."""
    try:
        endpoint, _ = flask_app.url_map.bind("localhost").match(address, method=method)
    except NotFound:
        return None
    except MethodNotAllowed:
        return "(a rule for another method)"
    return endpoint


NEVER_A_ROUTE = "/no-page-was-ever-registered-here"


def _switched_off(on_app: Flask, off_app: Flask) -> list[tuple[str, str]]:
    """Every (address pattern, method) the pages add: on, and not off."""
    return sorted(_served(_rules(on_app)) - _served(_rules(off_app)))


# ---------------------------------------------------------------------------
# The switch itself
# ---------------------------------------------------------------------------


def test_the_five_blueprints_are_the_ones_the_application_switches() -> None:
    """The tuple ``create_app()`` registers from is the ruling, no more, no less."""
    assert len(LEGACY) == 5
    assert len(LEGACY_DASHBOARD_BLUEPRINTS) == len(set(LEGACY_DASHBOARD_BLUEPRINTS))
    assert set(LEGACY_DASHBOARD_BLUEPRINTS) == set(LEGACY)
    assert not LEGACY_NAMES & CHAT_NAMES


def test_unset_the_pages_are_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """How the launcher starts the tool: it sets no such variable."""
    monkeypatch.delenv(ENV, raising=False)
    assert Config.is_legacy_dashboard_enabled() is False
    assert set(create_app().blueprints) == CHAT_NAMES


@pytest.mark.parametrize("value", TRUTHY)
def test_a_truthy_value_switches_every_page_on(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """The predicate and what ``create_app()`` then registers, together."""
    monkeypatch.setenv(ENV, value)
    assert Config.is_legacy_dashboard_enabled() is True
    assert set(create_app().blueprints) == CHAT_NAMES | LEGACY_NAMES


@pytest.mark.parametrize("value", FALSY)
def test_anything_else_leaves_every_page_off(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Including ``0`` and ``off``, and a value that merely is not empty."""
    monkeypatch.setenv(ENV, value)
    assert Config.is_legacy_dashboard_enabled() is False
    assert set(create_app().blueprints) == CHAT_NAMES


@pytest.mark.parametrize("value", TRUTHY + FALSY)
def test_both_dashboard_switches_read_a_value_the_same_way(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """The documents tell the operator to set two variables for real figures.

    A value one of them accepted and the other refused would give a
    dashboard that is on and still showing mock data, with nothing to
    say why.
    """
    monkeypatch.setenv(ENV, value)
    monkeypatch.setenv(READER_ENV, value)
    assert Config.is_legacy_dashboard_enabled() is Config.is_real_parser_enabled()


@pytest.mark.parametrize("reader", [None, "1", "true", "yes", "on"])
@pytest.mark.parametrize("dashboard", [None, "1"])
def test_each_switch_switches_only_its_own_thing(
    monkeypatch: pytest.MonkeyPatch,
    off_app: Flask,
    on_app: Flask,
    dashboard: str | None,
    reader: str | None,
) -> None:
    """``SCHEDULE_PARSER_ENABLED`` is not a second way to switch the pages on.

    The test above gives both variables one value, so it never has one
    set and the other not. An application that registered the pages for
    either variable passed the whole suite (review, 2026-12-23). The
    reader's is the nearer of the two to hand: from #128 until this
    ruling the launcher gave it to the server on every start where it was
    not set already, and its own comment said to set it to 0 beforehand
    to get the sample figures back.

    Nor does the dashboard's switch turn the reader on: the documents
    say real figures need both.
    """
    for name, value in ((ENV, dashboard), (READER_ENV, reader)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)

    assert Config.is_legacy_dashboard_enabled() is (dashboard is not None)
    assert Config.is_real_parser_enabled() is (reader is not None)

    built = create_app()
    expected = on_app if dashboard is not None else off_app
    assert set(built.blueprints) == set(expected.blueprints)
    assert _rules(built) == _rules(expected)


@pytest.mark.usefixtures("both_applications")
def test_the_switch_is_read_when_the_application_is_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not on each request: a running server keeps the pages it started with."""
    monkeypatch.delenv(ENV, raising=False)
    started_off = create_app()
    monkeypatch.setenv(ENV, "1")
    started_on = create_app()

    assert _answer(started_off, "GET", "/series") == _answer(
        started_off, "GET", NEVER_A_ROUTE
    )
    monkeypatch.delenv(ENV)
    assert _answer(started_on, "GET", "/series")[0] == 200


# ---------------------------------------------------------------------------
# Off: the pages are not there
# ---------------------------------------------------------------------------


def test_switched_off_no_endpoint_belongs_to_a_legacy_blueprint(off_app: Flask) -> None:
    assert set(off_app.blueprints) == CHAT_NAMES

    endpoints = [rule.endpoint for rule in off_app.url_map.iter_rules()]
    assert endpoints, "an application with no rules would pass everything below"
    assert [e for e in endpoints if _owner(e) in LEGACY_NAMES] == []

    # Nor is a legacy view reachable under some other endpoint name.
    legacy_modules = {blueprint.import_name for blueprint in LEGACY}
    assert [
        endpoint
        for endpoint, view in off_app.view_functions.items()
        if getattr(view, "__module__", None) in legacy_modules
    ] == []


def test_the_two_applications_differ_by_the_legacy_rules_and_the_root(
    on_app: Flask, off_app: Flask
) -> None:
    """Exactly that. Nothing the chat uses moved, and nothing else appeared."""
    on, off = _rules(on_app), _rules(off_app)
    legacy = _alone(LEGACY)
    assert legacy, "the five blueprints define no rules at all"

    assert on - off == legacy

    only_off = off - on
    assert len(only_off) == 1, only_off
    ((pattern, methods, endpoint),) = only_off
    assert pattern == "/"
    assert _owner(endpoint) == "", "the redirect is the application's own"
    # The same methods the upload page had there, so ``/`` is not stricter
    # or looser about anything else than it was.
    assert {m for p, ms, _ in legacy if p == "/" for m in ms} == set(methods)

    assert {_owner(endpoint) for _, _, endpoint in legacy} == LEGACY_NAMES
    assert {_owner(endpoint) for _, _, endpoint in on & off} == CHAT_NAMES | {""}


def test_switched_off_every_legacy_address_is_an_ordinary_404(
    on_app: Flask, off_app: Flask
) -> None:
    """For each method each one accepts when on.

    Checked three ways, because a 404 can come from a handler: the
    router has no rule for it, the status is 404, and the whole response
    is the one this application gives to an address that never existed.
    """
    switched_off = _switched_off(on_app, off_app)
    everything_legacy = _served(_alone(LEGACY))
    root = {pair for pair in everything_legacy if pair[0] == "/"}
    assert root, "the upload page is no longer at /"
    assert switched_off, "nothing to check: the two applications serve the same addresses"
    assert set(switched_off) == everything_legacy - root
    assert _routed(off_app, "GET", NEVER_A_ROUTE) is None

    wrong = []
    for pattern, method in switched_off:
        address = _address(pattern)
        assert _routed(on_app, method, address) is not None, (method, address)
        routed = _routed(off_app, method, address)
        answer = _answer(off_app, method, address)
        ordinary = _answer(off_app, method, NEVER_A_ROUTE)
        if routed is not None or answer[0] != 404 or answer != ordinary:
            wrong.append((method, address, routed, answer[0], answer[2][:60]))
    assert wrong == []


def test_switched_off_the_bare_address_opens_the_chat(off_app: Flask) -> None:
    with off_app.test_client() as client:
        response = client.get("/")
        assert response.status_code == 302, "temporary: the pages can be switched back on"
        target = urlsplit(response.headers["Location"])
        assert (target.path, target.query, target.fragment) == ("/chat", "", "")
        assert _routed(off_app, "GET", target.path) == "chat_view.chat_page"

        landed = client.get("/", follow_redirects=True)
        assert landed.status_code == 200
        assert landed.request.path == "/chat"
        assert "<title>Analyst AI</title>" in landed.get_data(as_text=True)


def test_the_bare_address_and_the_launcher_open_the_same_page(off_app: Flask) -> None:
    """The launcher prints the bare address and opens the chat itself.

    Two ways in, for an analyst who closes the tab and types what the
    window says. They have to arrive at one page.
    """
    launcher = (ROOT / "scripts" / "Start-AnalystAI.ps1").read_text(encoding="utf-8")
    assert 'Write-Host "Starting on http://127.0.0.1:$Port ' in launcher
    opened = re.findall(r'Start-Process "http://127\.0\.0\.1:\$Port(/[^"]*)"', launcher)
    assert len(opened) == 1, opened

    with off_app.test_client() as client:
        redirected = urlsplit(client.get("/").headers["Location"]).path
    assert redirected == opened[0]


# ---------------------------------------------------------------------------
# Off: the chat is whole
# ---------------------------------------------------------------------------


class _FetchedOnLoad(HTMLParser):
    """What a browser requests in order to draw a page."""

    def __init__(self) -> None:
        super().__init__()
        self.stylesheets: list[str] = []
        self.scripts: list[str] = []
        self.others: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "link":
            kinds = (attributes.get("rel") or "").lower().split()
            target = self.stylesheets if "stylesheet" in kinds else self.others
            target.append(attributes.get("href") or "")
        elif tag == "script" and "src" in attributes:
            self.scripts.append(attributes["src"] or "")
        elif "src" in attributes:
            self.others.append(attributes["src"] or "")


def test_switched_off_the_chat_page_gets_everything_it_links(off_app: Flask) -> None:
    """Its stylesheet and script were served by the upload page's blueprint."""
    status, _, page = _answer(off_app, "GET", "/chat")
    assert status == 200

    found = _FetchedOnLoad()
    found.feed(page.decode("utf-8"))
    assert found.stylesheets, "the chat page links no stylesheet"
    assert found.scripts, "the chat page loads no script"

    # A data: URI is carried in the page itself, so there is nothing to fetch.
    fetched = [
        address
        for address in found.stylesheets + found.scripts + found.others
        if not address.startswith("data:")
    ]
    for address in fetched:
        assert address.startswith("/"), address
        status, _, body = _answer(off_app, "GET", address)
        assert status == 200, address
        assert body, f"{address} is empty"


@pytest.mark.usefixtures("both_applications")
def test_static_files_are_the_same_bytes_off_and_on(on_app: Flask, off_app: Flask) -> None:
    """Every file in the folder, at the address it always had."""
    files = sorted(path for path in STATIC.rglob("*") if path.is_file())
    assert len(files) >= 2, f"nothing to serve under {STATIC}"

    def fetch(flask_app: Flask, address: str) -> tuple[int, bytes, dict[str, str]]:
        with flask_app.test_client() as client:
            response = client.get(address)
            try:
                headers = {k: v for k, v in response.headers.items() if k != "Date"}
                return response.status_code, response.get_data(), headers
            finally:
                response.close()

    for path in files:
        address = "/static/" + path.relative_to(STATIC).as_posix()
        from_on, from_off = fetch(on_app, address), fetch(off_app, address)
        assert from_on[0] == from_off[0] == 200, address
        assert from_on[1] == from_off[1] == path.read_bytes(), address
        assert from_on[2] == from_off[2], address
        assert from_off[2]["Content-Length"] == str(path.stat().st_size), address


@pytest.mark.parametrize("switch", [None, "1"], ids=["off", "on"])
def test_static_has_one_rule_and_it_is_the_applications(switch: str | None) -> None:
    """Not the upload blueprint's any more, and not both."""
    flask_app = _launch(switch)
    static_rules = [
        (rule.rule, rule.endpoint)
        for rule in flask_app.url_map.iter_rules()
        if rule.rule.startswith("/static")
    ]
    assert static_rules == [("/static/<path:filename>", "static")]
    assert pathlib.Path(flask_app.static_folder or "").resolve() == STATIC
    assert all(blueprint.static_folder is None for blueprint in LEGACY)


@pytest.mark.usefixtures("both_applications")
def test_the_chat_answers_the_same_off_and_on(
    on_app: Flask,
    off_app: Flask,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every address the two share that needs no argument, byte for byte.

    The chat page among them: switching the legacy pages on or off must
    not change a character of it.
    """
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "projects"))
    shared = sorted(
        (pattern, endpoint)
        for pattern, methods, endpoint in _rules(on_app) & _rules(off_app)
        if "GET" in methods and "<" not in pattern
    )
    assert ("/chat", "chat_view.chat_page") in shared, shared
    # Each of the six blueprints the chat needs has such an address, so
    # none of them goes unasked.
    assert {_owner(endpoint) for _, endpoint in shared} == CHAT_NAMES, shared

    for address, _ in shared:
        from_off = _answer(off_app, "GET", address)
        assert from_off[0] == 200, address
        assert from_off == _answer(on_app, "GET", address), address


# ---------------------------------------------------------------------------
# On: every page is what it was
# ---------------------------------------------------------------------------


def test_switched_on_every_legacy_address_is_routed_to_its_blueprint(
    on_app: Flask, off_app: Flask
) -> None:
    assert set(on_app.blueprints) == CHAT_NAMES | LEGACY_NAMES

    switched_off = _switched_off(on_app, off_app)
    assert switched_off
    for pattern, method in switched_off:
        endpoint = _routed(on_app, method, _address(pattern))
        assert endpoint is not None and _owner(endpoint) in LEGACY_NAMES, (method, pattern)

    reached = {_owner(_routed(on_app, m, _address(p)) or "") for p, m in switched_off}
    assert reached == LEGACY_NAMES, "a legacy blueprint with no address of its own"


@pytest.mark.legacy_dashboard
def test_switched_on_the_bare_address_is_the_upload_page(on_app: Flask) -> None:
    assert _routed(on_app, "GET", "/") == "upload_view.index"
    with on_app.test_client() as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Location" not in response.headers
        page = response.get_data(as_text=True)
    assert "<title>Upload schedule files &middot; Schedule Forensics Tool</title>" in page
    assert 'action="/upload"' in page
    assert 'action="/end-session-form"' in page


# ---------------------------------------------------------------------------
# What the operator is told
# ---------------------------------------------------------------------------


def test_the_documents_name_the_variables_the_application_reads() -> None:
    """A switch spelled differently in the README switches nothing."""
    config_source = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
    read_by_the_application = set(
        re.findall(r'environ\.get\(\s*"([A-Z_]+_ENABLED)"', config_source)
    )
    assert read_by_the_application == {ENV, "SCHEDULE_PARSER_ENABLED"}

    for document in ("README.md", "docs/DESKTOP-INSTALL.md"):
        text = (ROOT / document).read_text(encoding="utf-8")
        named = set(re.findall(r"\b[A-Z][A-Z_]*_ENABLED\b", text))
        assert named == read_by_the_application, f"{document} names {sorted(named)}"


SWITCHES = {
    ENV: Config.is_legacy_dashboard_enabled,
    READER_ENV: Config.is_real_parser_enabled,
}


def _values_told(document: str, text: str) -> dict[str, list[str]]:
    """Every value a document tells the operator to give either switch.

    Three ways of writing one are read: ``NAME=value`` in a sentence,
    ``$env:NAME = "value"`` in a PowerShell snippet, and ``set to `value```
    in the row of a table whose first cell is the name.
    """
    names = "|".join(SWITCHES)
    told: dict[str, list[str]] = {name: [] for name in SWITCHES}
    for name, value in re.findall(rf"\b({names})=([^\s`|,;:)]+)", text):
        told[name].append(value.rstrip("."))
    for name, value in re.findall(rf"\$env:({names})\s*=\s*[\"']([^\"']*)[\"']", text):
        told[name].append(value)
    for name, rest in re.findall(rf"(?m)^\|\s*`({names})`\s*\|(.*)$", text):
        in_the_row = re.findall(r"[Ss]et to `([^`]*)`", rest)
        assert in_the_row, f"{document}: the table row for {name} gives no value this test reads"
        told[name].extend(in_the_row)
    return told


@pytest.mark.parametrize(
    "document", ["README.md", "docs/DESKTOP-INSTALL.md", "scripts/Start-AnalystAI.ps1"]
)
def test_the_documents_give_each_switch_a_value_the_application_accepts(document: str) -> None:
    """A switch set to a value the application ignores switches nothing.

    The test above holds the documents to the variables' names only.
    With every ``1`` in them changed to ``enabled`` it still passed, and
    ``enabled`` leaves the pages off (review, 2026-12-23).
    """
    text = (ROOT / document).read_text(encoding="utf-8")
    told = _values_told(document, text)

    for name, is_enabled in SWITCHES.items():
        if name not in text:
            continue
        assert told[name], f"{document} names {name} and gives it no value this test reads"
        for value in told[name]:
            with pytest.MonkeyPatch.context() as patch:
                patch.setenv(name, value)
                assert is_enabled() is True, (
                    f"{document} says {name}={value}, which the application reads as off"
                )
    assert any(told.values()), f"{document} names neither switch"


def _upload(client: FlaskClient, filename: str) -> Any:
    return client.post(
        "/upload",
        data={"file": (BytesIO(b"hello world"), filename)},
        content_type="multipart/form-data",
    )


@pytest.mark.legacy_dashboard
@pytest.mark.parametrize(
    ("method", "address", "answer"),
    [("DELETE", "/session", 200), ("POST", "/end-session-form", 303)],
)
def test_end_session_cannot_remove_what_an_earlier_run_left(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    address: str,
    answer: int,
) -> None:
    """What the documents tell the operator to delete by hand, and why.

    A run is ``create_app()`` under the session key the launcher makes
    for it, a new one each time unless ``FLASK_SECRET_KEY`` is set on the
    account. The browser keeps its cookie from the earlier run; the new
    key does not open it, so the later run starts an empty session, lists
    nothing and End Session, either form of it, removes nothing.

    The last lines are what makes this a test of the key and not of an
    upload that was never stored: under the first key again, the same
    cookie finds the file and End Session removes it.
    """
    uploads = tmp_path / "uploads"
    monkeypatch.setattr(Config, "UPLOAD_ROOT", uploads)

    def run(key: str) -> Flask:
        monkeypatch.setenv("FLASK_SECRET_KEY", key)
        return create_app()

    def stored() -> list[str]:
        return sorted(str(p.relative_to(uploads)) for p in uploads.rglob("*") if p.is_file())

    earlier = run("a" * 64)
    cookie_name = earlier.config["SESSION_COOKIE_NAME"]
    with earlier.test_client() as browser:
        assert _upload(browser, "Programme.mpp").status_code == 201
        cookie = browser.get_cookie(cookie_name)
    assert cookie is not None
    left = stored()
    assert len([name for name in left if name.endswith(".mpp")]) == 1, left

    def same_browser(flask_app: Flask) -> FlaskClient:
        client = flask_app.test_client()
        client.set_cookie(cookie_name, cookie.value)
        return client

    with same_browser(run("b" * 64)) as browser:
        page = browser.get("/")
        assert page.status_code == 200
        assert "Programme.mpp" not in page.get_data(as_text=True)
        assert browser.get("/session/files").get_json() == {"files": []}
        assert browser.open(address, method=method).status_code == answer
    assert stored() == left, "End Session on a later run removed an earlier run's file"

    with same_browser(run("a" * 64)) as browser:
        assert "Programme.mpp" in browser.get("/").get_data(as_text=True)
        assert browser.open(address, method=method).status_code == answer
    assert stored() == []


def test_the_documents_say_where_a_left_upload_is_and_that_only_a_person_can_remove_it(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The folder the documents name is the one the application writes to.

    ``app/config.py`` is run on its own under a known environment and its
    answer is held against the two documents: with ``UPLOAD_ROOT`` unset
    the folder is under the temporary folder, which Python takes from
    ``TEMP`` where ``TMPDIR`` is not set, as on Windows; with it set, it
    is that folder. Run on its own so that the ``Config`` every other
    test uses is not replaced.
    """
    temp = tmp_path / "Temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", None)  # gettempdir() remembers its first answer
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setenv("TEMP", str(temp))

    def configured() -> pathlib.Path:
        return runpy.run_path(str(ROOT / "app" / "config.py"))["Config"].UPLOAD_ROOT

    monkeypatch.delenv("UPLOAD_ROOT", raising=False)
    default = configured()
    assert default.parent == temp
    monkeypatch.setenv("UPLOAD_ROOT", str(tmp_path / "chosen"))
    assert configured() == tmp_path / "chosen"

    for document in ("README.md", "docs/DESKTOP-INSTALL.md"):
        text = (ROOT / document).read_text(encoding="utf-8")
        # One paragraph has to say all of it. "by hand" alone is also how
        # the README says to start the tool without the launcher.
        about_the_folder = [
            " ".join(paragraph.split())
            for paragraph in text.split("\n\n")
            if f"`%TEMP%\\{default.name}`" in paragraph
        ]
        assert len(about_the_folder) == 1, (document, about_the_folder)
        assert "`UPLOAD_ROOT`" in about_the_folder[0], document
        assert "delete it by hand" in about_the_folder[0].lower(), document
        assert "with the pages on or off" in about_the_folder[0], document


SHARED_WITH_THE_CHAT = "schedules, for the chat and for the legacy dashboard"
THE_DASHBOARDS_ONLY = "the legacy schedule dashboard (off by default)"


def _layout(readme: str) -> dict[str, list[str]]:
    """The packages under ``app/`` in the README's project layout, by heading."""
    block = readme.split("## Project layout", 1)[1].split("```", 2)[1]
    groups: dict[str, list[str]] = {}
    heading = ""
    for line in block.split("\napp/\n", 1)[1].splitlines():
        if line and not line.startswith(" "):
            break  # docs/ and archive/ follow
        if title := re.fullmatch(r"\s*-- (.+) --", line):
            heading = title.group(1)
        elif package := re.match(r"  ([a-z_]+)/", line):
            groups.setdefault(heading, []).append(package.group(1))
    return groups


def _source_of(module: str) -> pathlib.Path | None:
    """The file a dotted name under ``app`` is defined in, package or module."""
    stem = ROOT.joinpath(*module.split("."))
    for candidate in (stem / "__init__.py", stem.with_suffix(".py")):
        if candidate.is_file():
            return candidate
    return None


def _named_in_import_statements(module: str) -> set[str]:
    """Every dotted name under ``app`` that the module's import statements give.

    All of them, inside functions and under ``TYPE_CHECKING`` as well.
    ``from a import b`` gives ``a`` and ``a.b``, since ``b`` may be a module.
    """
    path = _source_of(module)
    assert path is not None, module
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    named: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            named.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package.split(".")
            base = base[: len(base) - (node.level - 1)] if node.level else []
            target = ".".join([*base, *([node.module] if node.module else [])])
            named.add(target)
            named.update(f"{target}.{alias.name}" for alias in node.names)
    return {name for name in named if name.startswith("app.")}


def _imported_from(starts: Iterable[str]) -> dict[str, str]:
    """Every module under ``app`` that import statements lead to from ``starts``.

    Each with the module that named it. ``app/__init__.py`` is never
    entered: it imports every blueprint, the legacy ones too, whatever
    the switch says, so through it everything leads to everything. A
    package's own ``__init__`` is entered when one of its modules is, as
    Python would.
    """
    reached: dict[str, str] = {}
    waiting = collections.deque((start, "") for start in sorted(starts))
    while waiting:
        module, named_by = waiting.popleft()
        if module in reached or _source_of(module) is None:
            continue
        reached[module] = named_by
        parent = module.rpartition(".")[0]
        if parent != "app":
            waiting.append((parent, module))
        waiting.extend((name, module) for name in sorted(_named_in_import_statements(module)))
    return reached


def _packages_of(reached: dict[str, str]) -> dict[str, str]:
    """Each package under ``app/`` that was reached, with how it was reached."""
    found: dict[str, str] = {}
    for module in sorted(reached):
        package = module.split(".")[1]
        if (ROOT / "app" / package).is_dir() and package not in found:
            hops = [module]
            while reached[hops[-1]]:
                hops.append(reached[hops[-1]])
            found[package] = " <- ".join(hops)
    return found


def test_the_readme_gives_the_dashboard_only_packages_the_chat_never_imports(
    off_app: Flask,
) -> None:
    """``engine/`` stood under "the legacy schedule dashboard" (review, 2026-12-23).

    The chat's schedule text is built with the engine's duration
    arithmetic and the reader check runs its CPM, so a reader who took
    the heading at its word and removed the package with the dashboard
    would have broken reading ``.mpp`` in the chat.

    Derived, not typed: the start is the modules of the blueprints a
    stock launch registers, and every module the README tells the
    operator to run with ``-m``; from there, import statements. A
    package under the dashboard's heading must not be reached. One under
    the shared heading must be reached from the stock blueprints alone
    and from the legacy ones. That also shows the walk goes further than
    where it starts: no stock blueprint is defined in one of them.
    """
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    layout = _layout(readme)
    assert layout.get(SHARED_WITH_THE_CHAT) and layout.get(THE_DASHBOARDS_ONLY), list(layout)
    for package in (name for names in layout.values() for name in names):
        assert (ROOT / "app" / package).is_dir(), f"the README lists app/{package}/"

    run_by_hand = set(re.findall(r"-m (app(?:\.[a-z_]+)+)", readme))
    assert run_by_hand, "the README no longer says how to start the tool"
    registered = {blueprint.import_name for blueprint in off_app.blueprints.values()}
    assert len(registered) == len(CHAT_NAMES)

    without_the_pages = _packages_of(_imported_from(registered | run_by_hand))
    by_the_chat = _packages_of(_imported_from(registered))
    by_the_pages = _packages_of(_imported_from(blueprint.import_name for blueprint in LEGACY))

    not_only_the_dashboards = {
        package: without_the_pages[package]
        for package in layout[THE_DASHBOARDS_ONLY]
        if package in without_the_pages
    }
    assert not_only_the_dashboards == {}
    started_in = {module.split(".")[1] for module in registered}
    for package in layout[SHARED_WITH_THE_CHAT]:
        assert package not in started_in, f"a stock blueprint is defined in app/{package}/"
        assert package in by_the_chat, f"the chat does not import app/{package}/"
        assert package in by_the_pages, f"the dashboard does not import app/{package}/"


# ---------------------------------------------------------------------------
# The rest of the suite: tests/conftest.py
# ---------------------------------------------------------------------------


def test_the_marker_is_registered(request: pytest.FixtureRequest) -> None:
    """Unregistered, it still works and every marked test warns instead."""
    registered = [line.split(":")[0] for line in request.config.getini("markers")]
    assert suite.LEGACY_DASHBOARD_MARKER == "legacy_dashboard"
    assert registered.count("legacy_dashboard") == 1


def test_an_unmarked_test_gets_a_stock_launch(app: Flask) -> None:
    """This test carries no marker, so nothing here may have the pages."""
    assert ENV not in os.environ
    assert set(app.blueprints) == CHAT_NAMES
    assert set(create_app().blueprints) == CHAT_NAMES


@pytest.mark.legacy_dashboard
def test_a_marked_test_gets_the_pages_from_every_source(
    app: Flask, client: FlaskClient
) -> None:
    """The shared fixtures, and an application the test builds itself."""
    assert Config.is_legacy_dashboard_enabled() is True
    assert set(app.blueprints) == CHAT_NAMES | LEGACY_NAMES
    assert client.application is app
    assert client.get("/series").status_code == 200
    assert set(create_app().blueprints) == CHAT_NAMES | LEGACY_NAMES


def test_the_shared_application_is_the_session_wide_one(
    app: Flask, client: FlaskClient, request: pytest.FixtureRequest
) -> None:
    """``app`` is function-scoped only to read the marker. It builds nothing."""
    assert client.application is app
    assert request.getfixturevalue("_app_without_legacy_dashboard") is app


def _run_under_the_hook(node: pytest.Item, body: Callable[[], Any]) -> Any:
    """Drive ``pytest_runtest_protocol`` by hand around ``body``."""
    assert node.config.pluginmanager.is_registered(suite), "not the conftest pytest loaded"
    protocol: Generator[None, object, object] = suite.pytest_runtest_protocol(node)
    next(protocol)
    seen = body()
    with pytest.raises(StopIteration):
        protocol.send(None)
    return seen


def test_an_exported_variable_does_not_reach_an_unmarked_test(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A developer with the switch exported still runs the chat tests without it.

    Otherwise every chat assertion on that machine would be made against
    an application the operator never sees, and all of them would pass.
    """
    assert request.node.get_closest_marker(suite.LEGACY_DASHBOARD_MARKER) is None
    monkeypatch.setenv(ENV, "1")

    value, built = _run_under_the_hook(
        request.node, lambda: (os.environ.get(ENV), create_app())
    )

    assert value is None
    assert set(built.blueprints) == CHAT_NAMES
    assert os.environ.get(ENV) == "1", "the hook must put back what it found"


@pytest.mark.legacy_dashboard
def test_the_marker_is_what_sets_the_variable(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Started from a shell without it, a marked test still gets the pages."""
    monkeypatch.delenv(ENV, raising=False)
    assert set(create_app().blueprints) == CHAT_NAMES

    built = _run_under_the_hook(request.node, create_app)

    assert set(built.blueprints) == CHAT_NAMES | LEGACY_NAMES
    assert ENV not in os.environ, "the hook must put back what it found"


@pytest.mark.parametrize("exported", [None, "1", "0"])
def test_build_app_builds_what_it_is_asked_for(
    build_app: Callable[..., Flask], monkeypatch: pytest.MonkeyPatch, exported: str | None
) -> None:
    """Whatever the test is marked with and whatever the shell exported."""
    if exported is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, exported)

    assert set(build_app(legacy_dashboard=False).blueprints) == CHAT_NAMES
    assert set(build_app(legacy_dashboard=True).blueprints) == CHAT_NAMES | LEGACY_NAMES
    assert os.environ.get(ENV) == exported


# ---------------------------------------------------------------------------
# The rest of the suite: no test talks to the other application
# ---------------------------------------------------------------------------
#
# The marker decides which application a test is handed. These test the
# check in ``tests/conftest.py`` that the test then talks to that one.
# Every test here that makes a request to the other application on purpose
# asks for ``both_applications``, or the check would stop it.


def test_the_check_knows_the_legacy_pages_by_the_names_they_have() -> None:
    """A blueprint renamed and not renamed there would be a page it cannot see."""
    assert suite.LEGACY_DASHBOARD_BLUEPRINT_NAMES == LEGACY_NAMES


@pytest.mark.usefixtures("both_applications")
def test_what_answered_each_request_is_seen(on_app: Flask, off_app: Flask) -> None:
    """Which application, and whether a legacy page, in the order asked."""
    with suite.requests_answered() as seen:
        _answer(off_app, "GET", "/chat")
        _answer(off_app, "GET", "/series")  # a 404 here: still a request it took
        _answer(on_app, "GET", "/chat")
        _answer(on_app, "GET", "/series")
        _answer(on_app, "GET", "/static/css/chat.css")
        _answer(on_app, "POST", "/end-session-form")
    _answer(on_app, "GET", "/series")  # after it closed: nobody is listening

    assert seen == [
        suite.AnsweredRequest("GET /chat", legacy_application=False, legacy_page=False),
        suite.AnsweredRequest("GET /series", legacy_application=False, legacy_page=False),
        suite.AnsweredRequest("GET /chat", legacy_application=True, legacy_page=False),
        suite.AnsweredRequest("GET /series", legacy_application=True, legacy_page=True),
        suite.AnsweredRequest(
            "GET /static/css/chat.css", legacy_application=True, legacy_page=False
        ),
        suite.AnsweredRequest(
            "POST /end-session-form", legacy_application=True, legacy_page=True
        ),
    ]


@pytest.mark.usefixtures("both_applications")
@pytest.mark.parametrize("legacy_dashboard", [False, True], ids=["off", "on"])
def test_a_live_servers_request_is_seen_as_well(
    build_app: Callable[..., Flask], legacy_dashboard: bool
) -> None:
    """The browser tests talk to a server on another thread, not to a test client.

    Two of the five slips were of that kind: a picker that gave every
    test the legacy server, and a pair of servers both built with the
    pages.
    """
    from werkzeug.serving import make_server

    server = make_server("127.0.0.1", 0, build_app(legacy_dashboard=legacy_dashboard))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with suite.requests_answered() as seen:
            connection = http.client.HTTPConnection(
                "127.0.0.1", server.socket.getsockname()[1], timeout=30
            )
            try:
                connection.request("GET", "/health")
                response = connection.getresponse()
                response.read()
            finally:
                connection.close()
    finally:
        server.shutdown()
        thread.join(timeout=30)
        server.server_close()

    assert response.status == 200
    assert seen == [
        suite.AnsweredRequest(
            "GET /health", legacy_application=legacy_dashboard, legacy_page=False
        )
    ]


_STOCK = (False, False)
_LEGACY_APPLICATION = (True, False)
_LEGACY_PAGE = (True, True)


@pytest.mark.parametrize(
    ("marked", "answered_by", "complaints"),
    [
        # A test that makes no request is left alone.
        (False, [], 0),
        (True, [], 0),
        # Not marked: a stock launch, every time.
        (False, [_STOCK, _STOCK], 0),
        (False, [_STOCK, _LEGACY_APPLICATION], 1),
        (False, [_LEGACY_APPLICATION, _LEGACY_PAGE], 2),
        # Marked: the legacy application every time, and a legacy page at least once.
        (True, [_LEGACY_PAGE], 0),
        (True, [_LEGACY_APPLICATION, _LEGACY_PAGE, _LEGACY_APPLICATION], 0),
        (True, [_LEGACY_APPLICATION, _LEGACY_APPLICATION], 1),
        (True, [_STOCK], 1),
        (True, [_STOCK, _LEGACY_PAGE], 1),
    ],
)
def test_requests_are_held_against_the_marker(
    marked: bool, answered_by: list[tuple[bool, bool]], complaints: int
) -> None:
    seen = [
        suite.AnsweredRequest(f"GET /{number}", legacy_application=app, legacy_page=page)
        for number, (app, page) in enumerate(answered_by)
    ]
    wrong = suite.held_against_the_marker(seen, legacy_dashboard=marked)
    assert len(wrong) == complaints, wrong
    # Each complaint names a request, so the test that slipped can be found.
    assert all("GET /" in complaint for complaint in wrong), wrong


_SEVEN_TESTS = '''
import pytest


def test_ok_a_stock_launch_for_a_test_without_the_marker(client):
    assert client.get("/chat").status_code == 200


@pytest.mark.legacy_dashboard
def test_ok_the_legacy_pages_for_a_test_with_it(client):
    assert client.get("/chat").status_code == 200
    assert client.get("/series").status_code == 200


def test_ok_both_on_purpose(build_app, both_applications):
    for legacy_dashboard in (False, True):
        app = build_app(legacy_dashboard=legacy_dashboard)
        assert app.test_client().get("/chat").status_code == 200


@pytest.mark.legacy_dashboard
def test_ok_no_request_at_all(app):
    assert "upload_view" in app.blueprints


def test_slip_not_marked_and_on_the_legacy_application(build_app):
    app = build_app(legacy_dashboard=True)
    assert app.test_client().get("/chat").status_code == 200


@pytest.mark.legacy_dashboard
def test_slip_marked_and_on_a_stock_launch(build_app):
    app = build_app(legacy_dashboard=False)
    assert app.test_client().get("/chat").status_code == 200


@pytest.mark.legacy_dashboard
def test_slip_marked_and_never_at_a_legacy_page(client):
    assert client.get("/chat").status_code == 200
'''


def test_a_test_that_talks_to_the_other_application_does_not_pass(
    tmp_path: pathlib.Path,
) -> None:
    """The whole check, through pytest itself and this suite's own conftest.

    Seven small tests are written to a folder outside the repository and
    run in a second pytest. Every one of them passes on its own
    assertions. Three are slips of the kinds found on 2026-12-23, and
    those three have to come out as errors while the other four come out
    clean. The tests above cannot show that: they call the two helpers,
    and would go on passing with the fixture that uses them removed.
    """
    (tmp_path / "test_seven.py").write_text(_SEVEN_TESTS, encoding="utf-8")
    report = tmp_path / "report.xml"
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-c",
            str(ROOT / "pyproject.toml"),
            "-p",
            "tests.conftest",
            f"--junitxml={report}",
            str(tmp_path / "test_seven.py"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert report.is_file(), run.stdout + run.stderr

    outcome: dict[str, list[str]] = {}
    for case in ElementTree.parse(report).getroot().iter("testcase"):
        outcome[case.get("name", "")] = [
            f"{child.tag}: {child.get('message', '')} {child.text or ''}"
            for child in case
            if child.tag in ("error", "failure", "skipped")
        ]

    # What each slip has to be told. The words matter: a fixture these
    # tests ask for going missing is an error as well, at setup, and would
    # otherwise pass for the check.
    told = {
        "test_slip_not_marked_and_on_the_legacy_application": (
            "GET /chat was answered by an application with the legacy pages"
        ),
        "test_slip_marked_and_on_a_stock_launch": (
            "GET /chat was answered by an application without the legacy pages"
        ),
        "test_slip_marked_and_never_at_a_legacy_page": (
            "none of its requests reached a legacy page (GET /chat)"
        ),
    }
    names = set(re.findall(r"^def (test_\w+)", _SEVEN_TESTS, flags=re.MULTILINE))
    assert len(names) == 7
    assert set(outcome) == names, run.stdout + run.stderr
    assert {name for name in names if not name.startswith("test_ok_")} == set(told)
    for name in sorted(names):
        problems = outcome[name]
        if name in told:
            assert len(problems) == 1, (name, problems)
            assert problems[0].startswith("error: failed on teardown"), (name, problems)
            assert told[name] in problems[0], (name, problems)
        else:
            assert problems == [], (name, problems)


def test_the_check_runs_for_every_test(request: pytest.FixtureRequest) -> None:
    """Nothing here asked for it, and it is in this test's fixtures all the same."""
    assert "_no_test_talks_to_the_other_application" in request.fixturenames
    assert "both_applications" not in request.fixturenames


def test_only_this_module_asks_to_talk_to_both_applications() -> None:
    """The way out of the check is for comparing the two applications.

    Only this module does that. Asked for anywhere else, it would be a
    quiet way to stop the check for a test, or with ``pytestmark`` for a
    whole module, so a second file that names it has to be added here by
    whoever means it.
    """
    naming_it = sorted(
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "tests").rglob("*.py")
        if "both_applications" in path.read_text(encoding="utf-8")
    )
    assert naming_it == ["tests/conftest.py", "tests/test_legacy_dashboard_switch.py"]
