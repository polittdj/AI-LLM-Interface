"""Shared pytest fixtures for the Schedule Forensics test suite."""

from __future__ import annotations

import os
from collections.abc import Iterator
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


@pytest.fixture(scope="session")
def app() -> Flask:
    return create_app()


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
