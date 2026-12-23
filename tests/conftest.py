"""Shared pytest fixtures for the Schedule Forensics test suite."""

from __future__ import annotations

import contextlib
import dataclasses
import os
from collections.abc import Callable, Generator, Iterator, Sequence
from typing import Any

import flask
import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Config

# Per app/config.py Config.resolve_secret_key, the TESTING=True path
# returns an ephemeral SECRET_KEY per app instance. Setting this at
# conftest import time ensures every test that calls create_app() —
# directly or through a fixture — works without setting FLASK_SECRET_KEY
# in the environment. TESTING is read only by resolve_secret_key, so
# flipping it globally has no other behavioral effect on the suite.
Config.TESTING = True


@pytest.fixture(autouse=True)
def _reset_real_provider() -> Iterator[None]:
    """Reset the process-lifetime real-provider singleton around each test.

    ``app.metrics.dashboard.provider._real_provider`` is memoised for the
    process lifetime so its parse-once cache survives across requests. In
    the test suite that memo would otherwise leak a provider (and its
    cache) built under one test's monkeypatched config into the next.
    Clearing it before and after every test keeps provider-resolution
    tests independent without each having to reset the singleton itself.
    """
    import app.metrics.dashboard.provider as _provider_module

    _provider_module._real_provider = None
    yield
    _provider_module._real_provider = None


@pytest.fixture(scope="session", autouse=True)
def _the_suite_has_an_audit_trail_of_its_own(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[None]:
    """No test writes into the trail of whoever runs the suite.

    Tests are refused by the gateway's gate on purpose, and each refusal is
    a line in the audit trail. Its default place is a real folder of the
    user's, and on the operator's computer ``EGRESS_LOG_PATH`` names the
    real one.
    """
    with pytest.MonkeyPatch.context() as patch:
        trail = tmp_path_factory.mktemp("egress") / "ai-transactions.jsonl"
        patch.setenv("EGRESS_LOG_PATH", str(trail))
        yield


# ---------------------------------------------------------------------------
# The legacy schedule pages are off unless a test asks for them
# ---------------------------------------------------------------------------
#
# Operator ruling 2026-12-22: "i don't want the legacy dashboard." A stock
# launch therefore registers no upload page, dashboard or series view
# (``app.LEGACY_DASHBOARD_BLUEPRINTS``), and that is the application every
# test gets unless it carries ``@pytest.mark.legacy_dashboard``.
#
# The switch is an environment variable read when ``create_app()`` runs, and
# the tests turn it on the way an operator would: by setting the variable.
# There are three ways a test reaches an application, and each is covered:
#
# * ``create_app()`` called by the test or by one of its fixtures.
#   ``pytest_runtest_protocol`` below sets the variable for a marked test and
#   removes it for every other, for the whole of the test. A hook and not an
#   autouse fixture because pytest builds module- and session-scoped fixtures
#   before any function-scoped one, so a fixture would set the variable after
#   a module's live server had already been built without it.
# * The shared ``app`` and ``client`` fixtures hand out one of two
#   applications, each built once per session.
# * A fixture that outlives one test, in a module where only some tests are
#   marked, cannot go by "the test being run". It names what it wants:
#   ``build_app(legacy_dashboard=...)``.
#
# Removing the variable for unmarked tests matters as much as setting it: a
# developer who has it exported would otherwise run every chat test against
# an application the operator never sees.

LEGACY_DASHBOARD_ENV = "LEGACY_DASHBOARD_ENABLED"
LEGACY_DASHBOARD_MARKER = "legacy_dashboard"


def _wants_legacy_dashboard(node: pytest.Item) -> bool:
    return node.get_closest_marker(LEGACY_DASHBOARD_MARKER) is not None


def _set_switch(patch: pytest.MonkeyPatch, *, legacy_dashboard: bool) -> None:
    if legacy_dashboard:
        patch.setenv(LEGACY_DASHBOARD_ENV, "1")
    else:
        patch.delenv(LEGACY_DASHBOARD_ENV, raising=False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item) -> Generator[None, object, object]:
    """Run each test under the environment its marker describes."""
    with pytest.MonkeyPatch.context() as patch:
        _set_switch(patch, legacy_dashboard=_wants_legacy_dashboard(item))
        return (yield)


def _build_app(*, legacy_dashboard: bool) -> Flask:
    with pytest.MonkeyPatch.context() as patch:
        _set_switch(patch, legacy_dashboard=legacy_dashboard)
        return create_app()


@pytest.fixture(scope="session")
def build_app() -> Callable[..., Flask]:
    """``build_app(legacy_dashboard=bool)``: ``create_app()`` as that launch runs it.

    For a module- or session-scoped fixture in a module that mixes marked
    and unmarked tests. Anything function-scoped calls ``create_app()``
    and lets the test's marker decide.
    """
    return _build_app


@pytest.fixture(scope="session")
def _app_without_legacy_dashboard() -> Flask:
    return _build_app(legacy_dashboard=False)


@pytest.fixture(scope="session")
def _app_with_legacy_dashboard() -> Flask:
    return _build_app(legacy_dashboard=True)


@pytest.fixture()
def app(request: pytest.FixtureRequest) -> Flask:
    """The shared application: a stock launch, or the legacy pages for a marked test.

    Function-scoped only so that it can read the requesting test's
    marker. Both applications behind it are session-scoped and built at
    most once, the legacy one not at all unless a marked test asks.
    """
    if _wants_legacy_dashboard(request.node):
        return request.getfixturevalue("_app_with_legacy_dashboard")
    return request.getfixturevalue("_app_without_legacy_dashboard")


@pytest.fixture()
def client(app: Flask) -> Iterator[FlaskClient]:
    with app.test_client() as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# ... and no test talks to the other application
# ---------------------------------------------------------------------------
#
# Everything above decides which application a test is *handed*. It cannot
# see which one the test then talks to. A module that mixes marked and
# unmarked tests keeps fixtures of its own to choose between two applications
# or two live servers, and a slip there is one line. Five were tried on
# 2026-12-23: ``build_app(legacy_dashboard=True)`` where ``False`` was meant,
# for one application and for a pair of live servers; a picker that hands the
# legacy application, or the legacy server, to every test; and the marker on a
# chat module. Each left the whole suite green, with chat tests passing
# against an application the operator never runs.
#
# So every request that any Flask application in this process answers while a
# test runs is held against that test's marker:
#
# * not marked: each one was answered by an application without the legacy
#   pages;
# * marked: each one was answered by an application with them, and at least
#   one by a legacy page itself, or the marker is on a test that has no use
#   for it.
#
# A test that makes no request is left alone. So is one that asks for
# ``both_applications``, which is the only way out and is there to be found
# by name.

LEGACY_DASHBOARD_BLUEPRINT_NAMES = frozenset(
    {"ai_analyze", "upload", "upload_view", "dashboard_view", "dashboard_series_view"}
)
"""The legacy pages' blueprints, by name.

Typed here, and held against the blueprints themselves in
``tests/test_legacy_dashboard_switch.py``. Not read from
``app.LEGACY_DASHBOARD_BLUEPRINTS``: that tuple is what those tests test.
"""


@dataclasses.dataclass(frozen=True)
class AnsweredRequest:
    """One request, and what answered it."""

    line: str
    """Method and path, as in ``GET /series``."""
    legacy_application: bool
    """The application that took it has the legacy pages registered."""
    legacy_page: bool
    """It was routed to one of them."""


@contextlib.contextmanager
def requests_answered() -> Iterator[list[AnsweredRequest]]:
    """Every request a Flask application in this process answers while this is open.

    ``request_started`` is sent by the application that takes the request,
    on the thread that handles it and after routing. So a live server's
    requests are seen as well as a test client's, and so is one that ends
    in a 404.
    """
    seen: list[AnsweredRequest] = []

    def note(sender: Flask, **_: object) -> None:
        seen.append(
            AnsweredRequest(
                line=f"{flask.request.method} {flask.request.path}",
                legacy_application=bool(
                    LEGACY_DASHBOARD_BLUEPRINT_NAMES & set(sender.blueprints)
                ),
                legacy_page=flask.request.blueprint in LEGACY_DASHBOARD_BLUEPRINT_NAMES,
            )
        )

    with flask.request_started.connected_to(note):
        yield seen


def held_against_the_marker(
    seen: Sequence[AnsweredRequest], *, legacy_dashboard: bool
) -> list[str]:
    """What is wrong with these requests for a test that is, or is not, marked.

    Empty when nothing is. ``legacy_dashboard`` says whether the test
    carries the marker.
    """
    wrong = [
        f"{request.line} was answered by an application "
        f"{'with' if request.legacy_application else 'without'} the legacy pages"
        for request in seen
        if request.legacy_application is not legacy_dashboard
    ]
    if legacy_dashboard and seen and not wrong and not any(r.legacy_page for r in seen):
        asked = ", ".join(sorted({request.line for request in seen}))
        wrong.append(f"none of its requests reached a legacy page ({asked})")
    return wrong


@pytest.fixture()
def both_applications() -> None:
    """Asked for by a test that talks to both applications on purpose.

    The comparisons in ``tests/test_legacy_dashboard_switch.py`` hold a
    stock launch against one with the legacy pages, request by request, so
    no marker describes them. Asking for this fixture is what exempts a
    test from ``_no_test_talks_to_the_other_application``, and nothing
    else does.
    """


@pytest.fixture(autouse=True)
def _no_test_talks_to_the_other_application(
    request: pytest.FixtureRequest,
) -> Iterator[None]:
    """Fail a test whose requests reached an application its marker does not describe.

    Or, for a marked test, never reached a legacy page: the two rules
    above, as ``held_against_the_marker`` applies them.

    Autouse and function-scoped, so it is set up before the test's other
    function-scoped fixtures and torn down after them: a request made by
    one of those, on the way in or on the way out, counts as the test's.
    One made while a module- or session-scoped fixture is being built or
    torn down is not seen, because that happens outside this one. The
    verdict is given at teardown, which pytest reports as an error beside
    the test's own outcome.
    """
    if "both_applications" in request.fixturenames:
        yield
        return

    marked = _wants_legacy_dashboard(request.node)
    with requests_answered() as seen:
        yield
    wrong = held_against_the_marker(seen, legacy_dashboard=marked)
    if wrong:
        pytest.fail(
            f"{request.node.nodeid} is {'' if marked else 'not '}marked "
            f"{LEGACY_DASHBOARD_MARKER}, and:\n  "
            + "\n  ".join(wrong)
            + "\nA stock launch has no legacy schedule pages (operator ruling "
            "2026-12-22), and a test runs against one unless it carries the marker. "
            "Look at the fixture that chose this test's application or live server, "
            "or at the marker. A test that compares the two applications on purpose "
            "asks for the both_applications fixture.",
            pytrace=False,
        )


# ---------------------------------------------------------------------------
# Chromium for the browser suite
# ---------------------------------------------------------------------------
#
# CI runs ``playwright install --with-deps chromium``, so the build this
# Playwright release pins is present there and the ordinary launch
# succeeds. The development container ships a *different* Chromium build
# than the pinned version wants, the launch raises, and every browser
# test skipped — which is why nothing in this repository had ever
# observed the front end at runtime.
#
# Falling back to the pre-installed binary costs nothing in CI, where the
# first launch never fails, and turns permanent local skips into real
# runs. It is session-scoped because starting Chromium is the expensive
# part and nothing here mutates browser-level state.

_FALLBACK_CHROMIUM = ("/opt/pw-browsers/chromium",)


@pytest.fixture(scope="session")
def playwright_browser() -> Iterator[Any]:
    """Headless Chromium, pinned build first and the container's as fallback.

    Skips — rather than erroring — only when neither can be launched, so
    an environment with no browser at all still runs the rest of the
    suite.
    """
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    pw = sync_playwright().start()
    try:
        browser = None
        attempts: list[str] = []
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as exc:  # noqa: BLE001 - reported below, never swallowed
            attempts.append(f"pinned build: {str(exc).splitlines()[0]}")
            for path in _FALLBACK_CHROMIUM:
                if not os.path.exists(path):
                    attempts.append(f"{path}: not present")
                    continue
                try:
                    browser = pw.chromium.launch(headless=True, executable_path=path)
                    break
                except Exception as fallback_exc:  # noqa: BLE001
                    attempts.append(f"{path}: {str(fallback_exc).splitlines()[0]}")
        if browser is None:
            pytest.skip("no usable Chromium — " + " | ".join(attempts))
        try:
            yield browser
        finally:
            browser.close()
    finally:
        pw.stop()
