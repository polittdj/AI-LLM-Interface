"""Tests for :mod:`app.web.upload_view` — server-rendered HTML.

These tests exercise the GET / landing page and the no-JS-friendly
POST /end-session-form endpoint. The Block 1 JSON API is exercised
in tests/test_upload_routes.py and is not re-tested here; this
module asserts only the UI-surface behavior.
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
from app.web.upload_view import upload_view_bp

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


# ---------------------------------------------------------------------
# GET /
# ---------------------------------------------------------------------


def test_get_index_returns_200_with_html(upload_client: FlaskClient) -> None:
    response = upload_client.get("/")
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/html")


def test_get_index_renders_privacy_notice_text(upload_client: FlaskClient) -> None:
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert "Before you upload" in body
    assert "stay on this workstation only" in body
    assert "not sent to any cloud service" in body.lower() or (
        "not\n" in body and "cloud" in body
    ) or "not sent" in body.lower()
    assert "End Session" in body or "End session" in body


def test_get_index_renders_empty_state_when_no_files(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert "No files uploaded yet." in body
    assert 'id="file-list-empty"' in body


def test_get_index_renders_each_uploaded_file_row(
    upload_client: FlaskClient,
) -> None:
    upload_response = _post_file(
        upload_client, filename="alpha.mpp", content=b"alpha-bytes"
    )
    assert upload_response.status_code == 201
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert "alpha.mpp" in body
    assert "11 bytes" in body  # len(b"alpha-bytes") == 11
    assert 'data-file-id="' in body


def test_get_index_passes_max_upload_mb_to_template(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    # Fixture set MAX_UPLOAD_BYTES to 7 MiB
    assert "7 MB" in body


def test_get_index_renders_full_chrome(upload_client: FlaskClient) -> None:
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert "<!DOCTYPE html>" in body
    assert '<html lang="en">' in body
    assert 'id="main-content"' in body
    assert 'role="banner"' in body
    assert 'role="contentinfo"' in body
    assert "/static/css/upload.css" in body
    assert "/static/js/upload.js" in body


# ---------------------------------------------------------------------
# POST /end-session-form
# ---------------------------------------------------------------------


def test_post_end_session_form_redirects_to_index(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.post("/end-session-form")
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/")


def test_post_end_session_form_deletes_all_session_files(
    upload_client: FlaskClient,
) -> None:
    _post_file(upload_client, filename="a.mpp", content=b"aaa")
    _post_file(upload_client, filename="b.mpp", content=b"bbb")
    listing_before = upload_client.get("/session/files").get_json()
    assert len(listing_before["files"]) == 2

    end_response = upload_client.post("/end-session-form")
    assert end_response.status_code == 303

    follow = upload_client.get("/")
    body = follow.get_data(as_text=True)
    assert "No files uploaded yet." in body
    assert "a.mpp" not in body
    assert "b.mpp" not in body


def test_post_end_session_form_clears_session_keys(
    upload_client: FlaskClient,
) -> None:
    _post_file(upload_client, filename="a.mpp", content=b"aaa")
    with upload_client.session_transaction() as sess:
        assert "session_id" in sess
        assert "uploaded_file_ids" in sess

    upload_client.post("/end-session-form")

    with upload_client.session_transaction() as sess:
        assert "session_id" not in sess
        assert "uploaded_file_ids" not in sess


def test_post_end_session_form_accepts_form_encoded_body(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.post(
        "/end-session-form",
        data={},
        content_type="application/x-www-form-urlencoded",
    )
    assert response.status_code == 303


# ---------------------------------------------------------------------
# Static asset routes
# ---------------------------------------------------------------------


def test_application_registered_with_static_url_path(
    upload_app: Flask, upload_client: FlaskClient
) -> None:
    """``/static`` belongs to the application, not to this blueprint.

    Until 2026-12-22 this pinned ``upload_view`` as the owner. The chat
    page's own stylesheet and script live under ``/static`` and this
    blueprint is no longer always registered, so the application serves
    the folder itself. One rule, not two: a second one left behind on the
    blueprint could only show up here, where the blueprint is registered.
    """
    assert "upload_view" in upload_app.blueprints
    owners = [
        rule.endpoint
        for rule in upload_app.url_map.iter_rules()
        if rule.rule.startswith("/static")
    ]
    assert owners == ["static"], "exactly one rule, and it is the application's"
    assert upload_view_bp.static_folder is None

    # The page that links the stylesheet, from the same application: the
    # stylesheet alone is served with this blueprint or without it.
    page = upload_client.get("/")
    assert page.status_code == 200
    assert 'href="/static/css/upload.css"' in page.get_data(as_text=True)

    response = upload_client.get("/static/css/upload.css")
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/css")


def test_application_registered_with_js_static(upload_client: FlaskClient) -> None:
    # The upload page first, and that it asks for this script. Fetching the
    # script alone passed against an application without the page
    # (review, 2026-12-23).
    page = upload_client.get("/")
    assert page.status_code == 200
    assert 'src="/static/js/upload.js"' in page.get_data(as_text=True)

    response = upload_client.get("/static/js/upload.js")
    assert response.status_code == 200
    content_type = response.headers["Content-Type"]
    # Some Werkzeug versions advertise application/javascript, others
    # text/javascript. Both are JS; assert either.
    assert "javascript" in content_type


def test_blueprint_registered_in_app(upload_app: Flask) -> None:
    assert "upload_view" in upload_app.blueprints


def test_blueprints_registered_alongside_block1_surfaces(upload_app: Flask) -> None:
    expected = {"health", "classification", "ai_analyze", "upload", "upload_view"}
    assert expected.issubset(set(upload_app.blueprints.keys()))


# ---------------------------------------------------------------------
# No-JS submit attributes
# ---------------------------------------------------------------------


def test_index_form_has_no_js_post_attributes(upload_client: FlaskClient) -> None:
    """Verify the upload form is a real multipart form posting to /upload.

    Without JS the form must submit directly to the JSON /upload
    endpoint via standard browser form encoding.
    """
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert 'method="post"' in body
    assert 'action="/upload"' in body
    assert 'enctype="multipart/form-data"' in body


def test_end_session_form_has_no_js_post_attributes(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert 'action="/end-session-form"' in body


# ---------------------------------------------------------------------
# Analyze button (M13 Block 2)
# ---------------------------------------------------------------------


def test_index_renders_analyze_link_per_file(
    upload_client: FlaskClient,
) -> None:
    upload = _post_file(
        upload_client, filename="alpha.mpp", content=b"alpha-bytes"
    )
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]

    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert f'href="/dashboard/{file_id}"' in body
    assert "Analyze" in body


def test_index_analyze_link_aria_label_includes_filename(
    upload_client: FlaskClient,
) -> None:
    _post_file(
        upload_client,
        filename="schedule_v3.mpp",
        content=b"abc-bytes",
    )
    response = upload_client.get("/")
    body = response.get_data(as_text=True)
    assert 'aria-label="Analyze schedule_v3.mpp"' in body
