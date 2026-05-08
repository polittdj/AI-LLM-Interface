"""Tests for :mod:`app.web.dashboard_view` — server-rendered dashboard.

Mirror :mod:`tests/test_upload_view.py` fixtures: monkeypatch the
``UPLOAD_ROOT`` to ``tmp_path`` and the ``MAX_UPLOAD_BYTES`` to a
modest value so individual tests run isolated from each other.
"""

from __future__ import annotations

import pathlib
from collections.abc import Iterator
from io import BytesIO

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Config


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


def _upload_and_dashboard(
    client: FlaskClient,
    filename: str = "schedule.mpp",
):  # noqa: ANN202
    upload = _post_file(client, filename=filename)
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]
    response = client.get(f"/dashboard/{file_id}")
    return file_id, response


# ----------------------------------------------------------------------
# Format / membership gates
# ----------------------------------------------------------------------


def test_dashboard_with_bad_file_id_returns_400(
    upload_client: FlaskClient,
) -> None:
    # Use a 32-char string that is not lowercase hex so the route
    # matches but the regex check rejects it.
    response = upload_client.get("/dashboard/" + "z" * 32)
    assert response.status_code == 400


def test_dashboard_with_invalid_format_hex_path_returns_400(
    upload_client: FlaskClient,
) -> None:
    # 31 chars (one short)
    response = upload_client.get("/dashboard/" + "0" * 31)
    assert response.status_code == 400


def test_dashboard_uppercase_hex_returns_400(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/dashboard/" + "A" * 32)
    assert response.status_code == 400


def test_dashboard_unknown_file_id_returns_404(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/dashboard/" + "0" * 32)
    assert response.status_code == 404


# ----------------------------------------------------------------------
# Happy path
# ----------------------------------------------------------------------


def test_dashboard_after_upload_returns_200_html(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/html")


def test_dashboard_body_contains_original_filename(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client, filename="alpha.mpp")
    body = response.get_data(as_text=True)
    assert "alpha.mpp" in body


def test_dashboard_body_contains_mock_data_banner(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert "MOCK DATA" in body
    assert "mock-data-banner" in body


def test_dashboard_body_contains_health_score_numeric_value(
    upload_client: FlaskClient,
) -> None:
    """Three scenarios: score is one of 88, 64, or 38. The body must
    contain whichever value matches the file_id-derived scenario."""
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert any(str(v) in body for v in (88, 64, 38))


def test_dashboard_body_contains_tier_label(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert any(label in body for label in ("Healthy", "At Risk", "Critical"))


def test_dashboard_body_contains_all_dcma_14_card_display_names(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    expected_names = (
        "Logic Density",
        "Leads",
        "Lags",
        "Relationship Types",
        "Hard Constraints",
        "High Float",
        "Negative Float",
        "High Duration",
        "Invalid Dates",
        "Resources",
        "Missed Tasks",
        "Critical Path Test",
        "Critical Path Length Index",
        "Baseline Execution Index",
    )
    for name in expected_names:
        assert name in body, f"missing display_name in dashboard body: {name}"


def test_dashboard_body_contains_executive_summary(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert "Executive summary" in body


def test_dashboard_body_contains_at_least_four_sparklines(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert body.count('class="sparkline-svg"') >= 4


def test_dashboard_body_contains_role_meter_on_gauge(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert 'role="meter"' in body
    assert 'aria-valuemin="0"' in body
    assert 'aria-valuemax="100"' in body


def test_dashboard_each_metric_card_has_unique_card_name_id(
    upload_client: FlaskClient,
) -> None:
    import re

    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    ids = re.findall(r'id="(card-[a-z0-9_]+-name)"', body)
    assert ids, "no card-<slug>-name ids found"
    assert len(ids) == len(set(ids)), f"duplicate card name ids: {ids}"


def test_dashboard_view_blueprint_registered(upload_app: Flask) -> None:
    assert "dashboard_view" in upload_app.blueprints


def test_static_assets_still_served_after_dashboard_blueprint(
    upload_client: FlaskClient,
) -> None:
    css_response = upload_client.get("/static/css/upload.css")
    assert css_response.status_code == 200
    js_response = upload_client.get("/static/js/upload.js")
    assert js_response.status_code == 200
    dashboard_css_response = upload_client.get("/static/css/dashboard.css")
    assert dashboard_css_response.status_code == 200
    dashboard_js_response = upload_client.get("/static/js/dashboard.js")
    assert dashboard_js_response.status_code == 200
