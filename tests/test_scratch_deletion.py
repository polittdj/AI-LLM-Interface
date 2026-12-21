"""The temporary copy of an upload is deleted, or its survival is reported.

Windows will not delete a file another program holds open, and reading
an ``.mpp`` hands the file to another program. Simulated here by a
deletion that is refused, since Linux refuses nothing of the kind.
"""

from __future__ import annotations

import io
import pathlib
import zipfile

import pytest

from app.documents import mpp as mpp_module
from app.documents import scratch as scratch_module
from app.documents.registry import DocumentRegistry
from app.documents.scratch import ScratchCopyLeftError, delete_scratch
from app.projects.store import ProjectStore
from tests.test_documents_mpp import MPP_BYTES, FakeReader


@pytest.fixture
def held(monkeypatch):
    """Refuse to delete an ``.mpp`` the first ``n`` times; -1 for always."""
    real = pathlib.Path.unlink
    refusals: list[pathlib.Path] = []
    left = {"n": 0}

    def unlink(self, missing_ok=False):
        if self.suffix == ".mpp" and left["n"] != 0:
            left["n"] -= 1
            refusals.append(self)
            raise PermissionError(32, "in use")
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(pathlib.Path, "unlink", unlink)
    monkeypatch.setattr(scratch_module, "_POLL_SECONDS", 0.0)
    monkeypatch.setattr(mpp_module, "default_reader", FakeReader)

    def hold(times: int) -> list[pathlib.Path]:
        left["n"] = times
        if times < 0:
            monkeypatch.setattr(scratch_module, "DELETE_WAIT_SECONDS", 0.0)
        return refusals

    yield hold
    left["n"] = 0
    for path in refusals:
        real(path, missing_ok=True)


def test_a_file_released_late_is_still_deleted(tmp_path, held):
    path = tmp_path / "x.mpp"
    path.write_bytes(MPP_BYTES)
    refusals = held(3)
    delete_scratch(path, "Tank farm.mpp")
    assert len(refusals) == 3
    assert not path.exists()


def test_a_file_never_released_is_reported_with_where_it_is(tmp_path, held):
    path = tmp_path / "x.mpp"
    path.write_bytes(MPP_BYTES)
    held(-1)
    with pytest.raises(ScratchCopyLeftError) as excinfo:
        delete_scratch(path, "Tank farm.mpp")
    assert str(path) in str(excinfo.value)
    assert str(excinfo.value).startswith("Tank farm.mpp was not added")


def test_a_workspace_does_not_keep_quiet_about_it(tmp_path, held):
    store = ProjectStore(tmp_path / "projects")
    project = store.create("Tank farm")
    held(-1)
    with pytest.raises(ScratchCopyLeftError):
        store.add_document(project.project_id, "Tank farm.mpp", MPP_BYTES)
    assert store.list_documents(project.project_id) == ()


def test_a_zip_keeps_its_other_members_and_names_this_one(tmp_path, held):
    path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.mpp", MPP_BYTES)
        archive.writestr("b.xer", "ERMHDR\t19.12\n%T\tTASK\n%F\ttask_id\n%R\t1\n%E\n")
    held(-1)
    document = DocumentRegistry().extract(path)
    assert document.metadata["extracted"] == "1"
    assert any(w.startswith("a.mpp: a.mpp was not added") for w in document.warnings)


def test_chat_answers_422_not_500(tmp_path, held):
    from app import create_app
    from app.config import Config

    class _Config(Config):
        TESTING = True
        UPLOAD_ROOT = tmp_path / "uploads"

    client = create_app(_Config).test_client()
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]
    held(-1)
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(MPP_BYTES), "Tank farm.mpp")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 422
    assert "could not be deleted" in response.get_json()["message"]
