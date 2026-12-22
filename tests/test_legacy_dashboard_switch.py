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

Every application here is built the way a launch builds one: the
variable is set or removed, then ``create_app()`` is called with no
arguments. ``tests/conftest.py`` does the same for the rest of the
suite, and the last section tests that it does.
"""

from __future__ import annotations

import os
import pathlib
import re
from collections.abc import Callable, Generator, Iterable
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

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
    monkeypatch.setenv("SCHEDULE_PARSER_ENABLED", value)
    assert Config.is_legacy_dashboard_enabled() is Config.is_real_parser_enabled()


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
