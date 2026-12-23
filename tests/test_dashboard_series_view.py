"""Tests for :mod:`app.web.dashboard_series_view` — multi-file series.

Mirrors :mod:`tests/test_dashboard_view.py` fixtures: monkeypatch the
``UPLOAD_ROOT`` to ``tmp_path`` and ``MAX_UPLOAD_BYTES`` to a modest
value so each test runs isolated.

The mock-backed E2E path works because B1 added
``MockMetricsProvider.metrics_for_many``; the failure/undated path —
which the mock can never emit — is driven through a stub provider whose
``metrics_for_many`` returns a hand-built series.
"""

from __future__ import annotations

import pathlib
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from io import BytesIO

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Config
from app.contracts.dashboard_series import DashboardSeries, ScheduleSnapshot
from app.metrics.dashboard.mock_provider import MockMetricsProvider

# Every test here needs the legacy schedule pages, which a stock launch no
# longer registers (operator ruling 2026-12-22). The marker has
# tests/conftest.py switch them on for each ``create_app()`` below.
pytestmark = pytest.mark.legacy_dashboard


@pytest.fixture()
def upload_app(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Flask:
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(Config, "MAX_UPLOAD_BYTES", 7 * 1024 * 1024)
    return create_app()


@pytest.fixture()
def upload_client(upload_app: Flask) -> Iterator[FlaskClient]:
    with upload_app.test_client() as test_client:
        yield test_client


def _post_file(
    client: FlaskClient,
    *,
    filename: str = "schedule.mpp",
    content: bytes = b"hello world",
):  # noqa: ANN202
    return client.post(
        "/upload",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


_NO_STATUS_DATE_WARNING = (
    "This schedule reports no status date; its snapshot is ordered last "
    "in the series."
)


class _StubSeriesProvider:
    """Minimal provider whose ``metrics_for_many`` returns a fixed series.

    The series route only calls ``metrics_for_many``; the other Protocol
    methods are present for shape parity but are never exercised here.
    """

    def __init__(self, series: DashboardSeries) -> None:
        self._series = series

    def is_available(self) -> bool:
        return False

    def metrics_for(self, *, file_id: str, original_filename: str):  # noqa: ANN201
        raise NotImplementedError

    def metrics_for_many(
        self, files: Sequence[tuple[str, str]]
    ) -> DashboardSeries:
        return self._series


def _mixed_series() -> DashboardSeries:
    """One dated success, one undated success, one failure — ordered."""
    mock = MockMetricsProvider()
    success_dated = ScheduleSnapshot(
        file_id="a" * 32,
        original_filename="success_dated.mpp",
        status_date=datetime(2024, 1, 1, tzinfo=UTC),
        metrics=mock.metrics_for(
            file_id="a" * 32, original_filename="success_dated.mpp"
        ),
        error=None,
        ordering_warning=None,
    )
    undated_success = ScheduleSnapshot(
        file_id="b" * 32,
        original_filename="undated_ok.mpp",
        status_date=None,
        metrics=mock.metrics_for(
            file_id="b" * 32, original_filename="undated_ok.mpp"
        ),
        error=None,
        ordering_warning=_NO_STATUS_DATE_WARNING,
    )
    failure = ScheduleSnapshot(
        file_id="c" * 32,
        original_filename="broken.mpp",
        status_date=None,
        metrics=None,
        error="The schedule could not be parsed or analysed (ValueError).",
        ordering_warning=_NO_STATUS_DATE_WARNING,
    )
    return DashboardSeries(
        snapshots=(success_dated, undated_success, failure),
        generated_at=datetime(2024, 6, 1, 12, 0, tzinfo=UTC),
        file_count=3,
        warnings=(
            "1 file(s) failed to parse or analyse and were ordered last; "
            "see each snapshot's error.",
        ),
    )


# ----------------------------------------------------------------------
# Blueprint registration / routing
# ----------------------------------------------------------------------


def test_series_view_blueprint_registered(upload_app: Flask) -> None:
    assert "dashboard_series_view" in upload_app.blueprints


def test_series_route_does_not_collide_with_dashboard(upload_app: Flask) -> None:
    rules = {rule.rule for rule in upload_app.url_map.iter_rules()}
    assert "/series" in rules
    assert "/dashboard/<file_id>" in rules


# ----------------------------------------------------------------------
# E2E (mock-backed): upload >= 2 files and render the series
# ----------------------------------------------------------------------


def test_series_route_renders_each_uploaded_file_and_cards(
    upload_client: FlaskClient,
) -> None:
    assert _post_file(upload_client, filename="alpha.mpp").status_code == 201
    assert _post_file(upload_client, filename="beta.mpp").status_code == 201

    response = upload_client.get("/series")
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/html")

    body = response.get_data(as_text=True)
    # Every uploaded filename appears in its snapshot panel.
    assert "alpha.mpp" in body
    assert "beta.mpp" in body
    # One health gauge per success snapshot (both files succeed under
    # the mock provider).
    assert body.count('role="meter"') == 2
    # DCMA card markup is rendered per snapshot.
    assert 'class="metric-card-grid"' in body
    assert "Logic Density" in body


def test_series_route_single_file_still_renders(
    upload_client: FlaskClient,
) -> None:
    # The route must not require >1 file — a single upload still renders
    # a one-snapshot series rather than 500ing.
    assert _post_file(upload_client, filename="solo.mpp").status_code == 201
    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "solo.mpp" in body
    assert body.count('role="meter"') == 1


# ----------------------------------------------------------------------
# Empty series: no uploads must not 500
# ----------------------------------------------------------------------


def test_series_route_empty_state_no_files(upload_client: FlaskClient) -> None:
    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "No files to analyze yet" in body
    # No snapshot panels and no gauges in the empty state.
    assert 'role="meter"' not in body


# ----------------------------------------------------------------------
# Failure / undated rendering via a stub provider
# ----------------------------------------------------------------------


def test_series_route_renders_success_failure_and_undated(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = _StubSeriesProvider(_mixed_series())
    monkeypatch.setattr(
        "app.web.dashboard_series_view.get_active_provider",
        lambda: stub,
    )

    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)

    # Success snapshots render DCMA cards + gauges (the two non-failure
    # snapshots, one dated and one undated).
    assert body.count('role="meter"') == 2
    assert "Logic Density" in body
    assert "success_dated.mpp" in body
    assert "undated_ok.mpp" in body

    # Failure snapshot renders an error card with the sanitised reason.
    assert "broken.mpp" in body
    assert 'class="snapshot-error"' in body
    assert "Analysis failed" in body
    assert "could not be parsed or analysed (ValueError)" in body

    # Undated snapshots show the "undated" label and the ordering note.
    assert "undated" in body
    assert "its snapshot is ordered last" in body

    # The dated snapshot shows its status date.
    assert "2024-01-01" in body

    # Batch-level warning is surfaced.
    assert "failed to parse or analyse" in body


def test_series_template_renders_error_card_only_for_failures(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exactly one error card for the single failure snapshot."""
    stub = _StubSeriesProvider(_mixed_series())
    monkeypatch.setattr(
        "app.web.dashboard_series_view.get_active_provider",
        lambda: stub,
    )
    body = upload_client.get("/series").get_data(as_text=True)
    assert body.count('class="snapshot-error"') == 1


# ----------------------------------------------------------------------
# Landing entry point: "View Series" link gating
# ----------------------------------------------------------------------


def test_landing_shows_series_link_with_two_files(
    upload_client: FlaskClient,
) -> None:
    _post_file(upload_client, filename="alpha.mpp")
    _post_file(upload_client, filename="beta.mpp")
    body = upload_client.get("/").get_data(as_text=True)
    assert "View Series" in body
    assert 'href="/series"' in body


def test_landing_hides_series_link_with_one_file(
    upload_client: FlaskClient,
) -> None:
    _post_file(upload_client, filename="solo.mpp")
    body = upload_client.get("/").get_data(as_text=True)
    assert "View Series" not in body


def test_landing_hides_series_link_with_no_files(
    upload_client: FlaskClient,
) -> None:
    body = upload_client.get("/").get_data(as_text=True)
    assert "View Series" not in body


# ----------------------------------------------------------------------
# Regression: PART 1 is a pure move — the single-file dashboard still
# renders its gauge and sparklines through the shared helpers.
# ----------------------------------------------------------------------


def test_single_file_dashboard_still_renders_after_helper_move(
    upload_client: FlaskClient,
) -> None:
    upload = _post_file(upload_client, filename="regression.mpp")
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]
    response = upload_client.get(f"/dashboard/{file_id}")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert 'role="meter"' in body
    assert body.count('class="sparkline-svg"') >= 4
    assert "regression.mpp" in body
