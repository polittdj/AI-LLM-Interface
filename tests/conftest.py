"""Shared pytest fixtures for the Schedule Forensics test suite."""

from __future__ import annotations

from collections.abc import Iterator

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
