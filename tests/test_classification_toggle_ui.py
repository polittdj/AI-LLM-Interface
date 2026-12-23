"""Integration tests for the M13 Block 4 Step B classification toggle.

The Step B JS handler (``app/web/static/js/classification_toggle.js``)
opens a double-confirm modal when the analyst clicks a classification
radio. On Confirm it POSTs to the M12 ``/classification`` endpoint;
on success the page reloads and the cloud-active banner from
``base.html`` reflects the new session classification.

These tests exercise the Python-side surfaces the JS relies on:
the M12 endpoint's accept/reject paths in both directions, the
rendered dashboard's modal markup + script-tag presence, and the
post-POST round-trip where a successful Confirm leaves the dashboard
rendering the cloud-active banner.

The vanilla JS itself runs only in the browser; ``node --check``
validates its syntax. Browser-runtime behavior (focus trap,
type-to-confirm enable, escape-to-dismiss) is asserted through the
markup contract tested here and the a11y suite in
``tests/test_dashboard_ui_accessibility.py``.
"""

from __future__ import annotations

import pathlib
import re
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


def _upload_and_get_dashboard(
    client: FlaskClient, filename: str = "schedule.mpp"
) -> tuple[str, str]:
    upload = _post_file(client, filename=filename)
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]
    response = client.get(f"/dashboard/{file_id}")
    assert response.status_code == 200
    return file_id, response.get_data(as_text=True)


# ----------------------------------------------------------------------
# 1. /classification endpoint accept paths
# ----------------------------------------------------------------------


def test_classification_endpoint_accepts_unclassified_when_not_in_cui_safe_mode(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Config, "CUI_SAFE_MODE", False)
    response = upload_client.post(
        "/classification",
        json={"classification": "unclassified"},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body == {"classification": "unclassified"}
    with upload_client.session_transaction() as flask_session:
        assert flask_session.get("classification") == "unclassified"


def test_classification_endpoint_accepts_cui_when_not_in_cui_safe_mode(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Config, "CUI_SAFE_MODE", False)
    # Seed the session as unclassified first so the POST actually flips state.
    with upload_client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    response = upload_client.post(
        "/classification",
        json={"classification": "cui"},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body == {"classification": "cui"}
    with upload_client.session_transaction() as flask_session:
        assert flask_session.get("classification") == "cui"


# ----------------------------------------------------------------------
# 2. /classification endpoint reject path under CUI safe-mode
# ----------------------------------------------------------------------


def test_classification_endpoint_rejects_unclassified_in_cui_safe_mode(
    upload_client: FlaskClient,
) -> None:
    # Default CUI_SAFE_MODE is True per app/config.py.
    assert Config.is_cui_safe_mode() is True
    response = upload_client.post(
        "/classification",
        json={"classification": "unclassified"},
    )
    assert response.status_code == 409
    body = response.get_json()
    assert body["error"] == "cui_safe_mode_active"
    assert "message" in body
    assert body["message"], "rejection response must include a message"
    with upload_client.session_transaction() as flask_session:
        # Session must NOT have been mutated to unclassified.
        assert flask_session.get("classification", "cui") == "cui"


# ----------------------------------------------------------------------
# 3. Dashboard renders modal markup alongside the toggle section
# ----------------------------------------------------------------------


@pytest.mark.legacy_dashboard
def test_dashboard_renders_with_classification_section_and_modal_markup(
    upload_client: FlaskClient,
) -> None:
    _, body = _upload_and_get_dashboard(upload_client)
    assert 'id="classification-toggle"' in body
    assert 'id="classification-confirm-modal"' in body
    assert 'role="dialog"' in body
    assert 'aria-modal="true"' in body


@pytest.mark.legacy_dashboard
def test_dashboard_renders_classification_modal_hidden_by_default(
    upload_client: FlaskClient,
) -> None:
    _, body = _upload_and_get_dashboard(upload_client)
    modal_match = re.search(
        r'<div[^>]*id="classification-confirm-modal"[^>]*>',
        body,
    )
    assert modal_match is not None, "modal opening tag not found"
    modal_open = modal_match.group(0)
    # ``hidden`` is a boolean HTML attribute. Match either bareword or
    # explicit empty value, both render correctly in browsers.
    assert re.search(r"\bhidden\b", modal_open), (
        f"modal opening tag missing `hidden` attribute: {modal_open!r}"
    )


@pytest.mark.legacy_dashboard
def test_dashboard_renders_modal_with_both_direction_spans(
    upload_client: FlaskClient,
) -> None:
    _, body = _upload_and_get_dashboard(upload_client)
    assert 'data-modal-direction="to-unclassified"' in body
    assert 'data-modal-direction="to-cui"' in body


@pytest.mark.legacy_dashboard
def test_dashboard_renders_classification_toggle_js_script_tag(
    upload_client: FlaskClient,
) -> None:
    _, body = _upload_and_get_dashboard(upload_client)
    script_match = re.search(
        r'<script[^>]*src="[^"]*/js/classification_toggle\.js"[^>]*>',
        body,
    )
    assert script_match is not None, (
        "classification_toggle.js script tag not found in dashboard body"
    )
    script_tag = script_match.group(0)
    assert "defer" in script_tag, f"script tag missing defer attribute: {script_tag!r}"


# ----------------------------------------------------------------------
# 4. Full round-trip: POST /classification then dashboard reflects new banner
# ----------------------------------------------------------------------


@pytest.mark.legacy_dashboard
def test_classification_post_then_dashboard_reflects_new_state(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Config, "CUI_SAFE_MODE", False)
    upload = _post_file(upload_client)
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]

    # Baseline GET — banner from base.html must NOT render under CUI.
    pre_response = upload_client.get(f"/dashboard/{file_id}")
    assert pre_response.status_code == 200
    pre_body = pre_response.get_data(as_text=True)
    assert 'id="cloud-active-banner"' not in pre_body

    flip = upload_client.post(
        "/classification",
        json={"classification": "unclassified"},
    )
    assert flip.status_code == 200

    post_response = upload_client.get(f"/dashboard/{file_id}")
    assert post_response.status_code == 200
    post_body = post_response.get_data(as_text=True)
    # base.html renders the cloud-active banner only when classification
    # is unclassified.
    assert 'id="cloud-active-banner"' in post_body
    assert "CLOUD AI ACTIVE" in post_body
