"""HTTP tests for project workspaces.

The store's own tests cover the compliance invariants. These cover the
surface: that a malformed identifier is a 404 rather than a traceback,
that an unsupported format tells the analyst which formats do read, and
that a listing never carries the text of the documents it names.
"""

from __future__ import annotations

import io
import pathlib

import pytest
from flask.testing import FlaskClient
from openpyxl import Workbook

from app import create_app
from app.config import Config


def _xlsx(cell_text: str = "float consumed on task 1200") -> bytes:
    workbook = Workbook()
    workbook.active["A1"] = cell_text
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture()
def client(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> FlaskClient:
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "projects"))
    Config.TESTING = True
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _create(client: FlaskClient, name: str = "Claim 14") -> str:
    response = client.post("/projects", json={"name": name})
    assert response.status_code == 201
    return response.get_json()["project_id"]


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


def test_create_defaults_to_the_restrictive_classification(
    client: FlaskClient,
) -> None:
    body = client.post("/projects", json={"name": "Unspecified"}).get_json()
    assert body["classification"] == "cui"


@pytest.mark.parametrize("payload", [{}, {"name": "  "}, {"name": "x" * 201}])
def test_a_bad_name_is_a_400_with_a_reason(
    client: FlaskClient, payload: dict[str, str]
) -> None:
    response = client.post("/projects", json=payload)
    assert response.status_code == 400
    assert response.get_json()["message"]


def test_list_and_read(client: FlaskClient) -> None:
    project_id = _create(client)
    listing = client.get("/projects").get_json()["projects"]
    assert [p["project_id"] for p in listing] == [project_id]

    detail = client.get(f"/projects/{project_id}").get_json()
    assert detail["name"] == "Claim 14"
    assert detail["documents"] == []


def test_rename_and_delete(client: FlaskClient) -> None:
    project_id = _create(client)
    renamed = client.patch(f"/projects/{project_id}", json={"name": "Renamed"})
    assert renamed.status_code == 200
    assert renamed.get_json()["name"] == "Renamed"

    assert client.delete(f"/projects/{project_id}").status_code == 204
    assert client.get(f"/projects/{project_id}").status_code == 404
    assert client.delete(f"/projects/{project_id}").status_code == 404


@pytest.mark.parametrize("bad_id", ["..", "not-hex", "0" * 31, "x" * 32])
def test_a_malformed_identifier_is_a_404_not_a_traceback(
    client: FlaskClient, bad_id: str
) -> None:
    """A crafted id must be refused as absent, never raised."""
    assert client.get(f"/projects/{bad_id}").status_code == 404
    assert client.delete(f"/projects/{bad_id}").status_code == 404


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


def test_add_document_and_read_it_back(client: FlaskClient) -> None:
    project_id = _create(client)
    response = client.post(
        f"/projects/{project_id}/documents",
        data={"file": (io.BytesIO(_xlsx("slippage of 14 days")), "sheet.xlsx")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    document_id = response.get_json()["document_id"]

    detail = client.get(
        f"/projects/{project_id}/documents/{document_id}"
    ).get_json()
    assert "slippage of 14 days" in detail["text"]


def test_a_listing_never_carries_document_text(client: FlaskClient) -> None:
    """The rail names documents; it must not quote them."""
    project_id = _create(client)
    client.post(
        f"/projects/{project_id}/documents",
        data={"file": (io.BytesIO(_xlsx("LEAK-CANARY-7c1d")), "s.xlsx")},
        content_type="multipart/form-data",
    )
    detail = client.get(f"/projects/{project_id}").get_data(as_text=True)
    assert "LEAK-CANARY-7c1d" not in detail
    listing = client.get("/projects").get_data(as_text=True)
    assert "LEAK-CANARY-7c1d" not in listing


def test_document_count_is_reported(client: FlaskClient) -> None:
    project_id = _create(client)
    client.post(
        f"/projects/{project_id}/documents",
        data={"file": (io.BytesIO(_xlsx()), "a.xlsx")},
        content_type="multipart/form-data",
    )
    assert client.get(f"/projects/{project_id}").get_json()["document_count"] == 1


def test_an_unsupported_format_names_the_ones_that_work(
    client: FlaskClient,
) -> None:
    """The analyst's mistake deserves an answer, not a bare 400."""
    project_id = _create(client)
    response = client.post(
        f"/projects/{project_id}/documents",
        data={"file": (io.BytesIO(b"not a document"), "notes.wat")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert ".xlsx" in response.get_json()["message"]


def test_a_missing_or_empty_file_is_refused(client: FlaskClient) -> None:
    project_id = _create(client)
    assert (
        client.post(
            f"/projects/{project_id}/documents",
            data={},
            content_type="multipart/form-data",
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/projects/{project_id}/documents",
            data={"file": (io.BytesIO(b""), "empty.xlsx")},
            content_type="multipart/form-data",
        ).status_code
        == 400
    )


def test_adding_to_an_unknown_project_is_a_404(client: FlaskClient) -> None:
    response = client.post(
        f"/projects/{'0' * 32}/documents",
        data={"file": (io.BytesIO(_xlsx()), "a.xlsx")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 404


def test_delete_document(client: FlaskClient) -> None:
    project_id = _create(client)
    document_id = client.post(
        f"/projects/{project_id}/documents",
        data={"file": (io.BytesIO(_xlsx()), "a.xlsx")},
        content_type="multipart/form-data",
    ).get_json()["document_id"]

    assert (
        client.delete(
            f"/projects/{project_id}/documents/{document_id}"
        ).status_code
        == 204
    )
    assert (
        client.get(f"/projects/{project_id}/documents/{document_id}").status_code
        == 404
    )
