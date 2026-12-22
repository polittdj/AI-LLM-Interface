"""Shared pytest fixtures for the Schedule Forensics test suite."""

from __future__ import annotations

import os
from collections.abc import Callable, Generator, Iterator
from typing import Any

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
