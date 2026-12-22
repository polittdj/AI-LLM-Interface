"""Route-level tests for :mod:`app.web.upload_routes`.

Uses Flask's test client. UPLOAD_ROOT is overridden per-test via a
fixture pointing at ``tmp_path`` so the suite never writes outside
the pytest tmp tree.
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

# Every test here needs the legacy schedule pages, which a stock launch no
# longer registers (operator ruling 2026-12-22). The marker has
# tests/conftest.py switch them on for each ``create_app()`` below.
pytestmark = pytest.mark.legacy_dashboard


@pytest.fixture()
def upload_app(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Flask:
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(Config, "MAX_UPLOAD_BYTES", 64 * 1024)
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
    field_name: str = "file",
):  # noqa: ANN202
    return client.post(
        "/upload",
        data={field_name: (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


def test_post_upload_201_with_valid_mpp(upload_client: FlaskClient) -> None:
    response = _post_file(upload_client)
    assert response.status_code == 201
    payload = response.get_json()
    assert payload is not None
    assert len(payload["file_id"]) == 32
    assert payload["original_filename"] == "schedule.mpp"
    assert payload["size_bytes"] == len(b"hello world")
    assert payload["upload_timestamp"]


def test_post_upload_400_when_no_file_part(upload_client: FlaskClient) -> None:
    response = upload_client.post(
        "/upload",
        data={"not_file": (BytesIO(b"x"), "schedule.mpp")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    payload = response.get_json()
    assert payload is not None
    assert "error" in payload


def test_post_upload_400_when_filename_empty(upload_client: FlaskClient) -> None:
    response = _post_file(upload_client, filename="")
    assert response.status_code == 400


def test_post_upload_400_when_extension_not_mpp(upload_client: FlaskClient) -> None:
    response = _post_file(upload_client, filename="schedule.xer")
    assert response.status_code == 400


@pytest.mark.parametrize(
    # The backslash is sent escaped. Werkzeug 3.1.9 unescapes quoted
    # pairs in a multipart filename, so a bare backslash before "b" is
    # consumed and the route, correctly, sees no separator. The escaped
    # form delivers one backslash on 3.1.8 and 3.1.9 alike (measured).
    "bad_filename", ["a/b.mpp", "a\\\\b.mpp", "../etc.mpp"]
)
def test_post_upload_400_when_filename_has_path_separator(
    upload_client: FlaskClient, bad_filename: str
) -> None:
    response = _post_file(upload_client, filename=bad_filename)
    assert response.status_code == 400


def test_post_upload_413_when_file_exceeds_max(upload_client: FlaskClient) -> None:
    big = b"a" * (64 * 1024 + 1)
    response = _post_file(upload_client, content=big)
    assert response.status_code == 413
    payload = response.get_json()
    assert payload is not None
    assert payload["error"] == "file exceeds maximum allowed size"


def test_post_upload_persists_file_to_disk_under_session_dir(
    upload_app: Flask, upload_client: FlaskClient
) -> None:
    response = _post_file(upload_client, content=b"persist-me")
    assert response.status_code == 201
    file_id = response.get_json()["file_id"]
    upload_root: pathlib.Path = upload_app.config["UPLOAD_ROOT"]
    matches = list(upload_root.rglob(f"{file_id}.mpp"))
    assert len(matches) == 1
    assert matches[0].read_bytes() == b"persist-me"


def test_get_session_files_empty_initially(upload_client: FlaskClient) -> None:
    response = upload_client.get("/session/files")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload == {"files": []}


def test_get_session_files_returns_uploaded(upload_client: FlaskClient) -> None:
    _post_file(upload_client, content=b"a", filename="a.mpp")
    _post_file(upload_client, content=b"bb", filename="b.mpp")
    response = upload_client.get("/session/files")
    assert response.status_code == 200
    files = response.get_json()["files"]
    assert len(files) == 2
    assert {f["original_filename"] for f in files} == {"a.mpp", "b.mpp"}


def test_delete_one_file_returns_204_and_removes_from_session(
    upload_client: FlaskClient,
) -> None:
    upload_response = _post_file(upload_client)
    file_id = upload_response.get_json()["file_id"]
    delete_response = upload_client.delete(f"/session/files/{file_id}")
    assert delete_response.status_code == 204
    listing = upload_client.get("/session/files").get_json()
    assert listing == {"files": []}


def test_delete_one_file_404_when_not_in_session(
    upload_client: FlaskClient,
) -> None:
    other_file_id = "0" * 32
    response = upload_client.delete(f"/session/files/{other_file_id}")
    assert response.status_code == 404


def test_delete_one_file_400_on_bad_file_id_format(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.delete("/session/files/not-hex")
    assert response.status_code == 400


def test_delete_session_removes_all_files_and_clears_session_keys(
    upload_app: Flask, upload_client: FlaskClient
) -> None:
    _post_file(upload_client, content=b"a", filename="a.mpp")
    _post_file(upload_client, content=b"b", filename="b.mpp")
    response = upload_client.delete("/session")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload == {"deleted_files": 2}
    with upload_client.session_transaction() as sess:
        assert "uploaded_file_ids" not in sess
        assert "session_id" not in sess


def test_two_sessions_isolated(upload_app: Flask) -> None:
    client_a = upload_app.test_client()
    client_b = upload_app.test_client()
    _post_file(client_a, content=b"only-a", filename="a.mpp")
    listing_b = client_b.get("/session/files").get_json()
    assert listing_b == {"files": []}
    listing_a = client_a.get("/session/files").get_json()
    assert len(listing_a["files"]) == 1


def test_classification_key_unaffected_by_upload_routes(
    upload_client: FlaskClient,
) -> None:
    classification_response = upload_client.post(
        "/classification",
        json={"classification": "cui"},
    )
    assert classification_response.status_code == 200
    _post_file(upload_client, content=b"a", filename="a.mpp")
    after = upload_client.get("/classification")
    assert after.status_code == 200
    assert after.get_json() == {"classification": "cui"}
