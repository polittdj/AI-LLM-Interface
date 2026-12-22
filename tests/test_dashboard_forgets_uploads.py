"""What the dashboard read from a schedule goes when the schedule does.

The parsed task list is as sensitive as the file
(``cui-compliance-constraints §2c``). Codex raised both halves of this on
#128, the change that turned the reader on.
"""

from __future__ import annotations

import pathlib
import threading
from collections.abc import Iterator
from io import BytesIO

import pytest
from flask.testing import FlaskClient

from app import create_app
from app.config import Config
from app.metrics.dashboard import provider as provider_module
from app.metrics.dashboard.parser_backed_provider import ParserBackedMetricsProvider
from app.storage.file_store import FileStore
from app.web import dashboard_view
from tests.test_metrics_real_provider import _make_schedule_and_cpm

SESSION = "b" * 32


@pytest.fixture()
def reader(monkeypatch: pytest.MonkeyPatch) -> ParserBackedMetricsProvider:
    """The provider the app would hold on a machine with Microsoft Project."""
    schedule, _ = _make_schedule_and_cpm()
    real = ParserBackedMetricsProvider(parse_fn=lambda _path: schedule)
    monkeypatch.setattr(provider_module, "_real_provider", real)
    monkeypatch.setattr(dashboard_view, "get_active_provider", lambda: real)
    return real


@pytest.fixture()
def client(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FlaskClient]:
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "uploads")
    with create_app().test_client() as test_client:
        yield test_client


def _view(client: FlaskClient, content: bytes) -> str:
    uploaded = client.post(
        "/upload",
        data={"file": (BytesIO(content), "x.mpp")},
        content_type="multipart/form-data",
    )
    file_id = uploaded.get_json()["file_id"]
    assert client.get(f"/dashboard/{file_id}").status_code == 200
    return file_id


def _held(reader: ParserBackedMetricsProvider) -> set[str]:
    return {key[0] for key in (*reader._parse_cache, *reader._reading)}


@pytest.mark.parametrize(
    ("method", "path"), [("delete", "/session"), ("post", "/end-session-form")]
)
def test_ending_the_session_drops_what_was_read(
    client: FlaskClient, reader: ParserBackedMetricsProvider, method: str, path: str
) -> None:
    files = {_view(client, b"one"), _view(client, b"two")}
    assert _held(reader) == files

    getattr(client, method)(path)

    assert _held(reader) == set()


def test_removing_one_file_drops_only_that_one(
    client: FlaskClient, reader: ParserBackedMetricsProvider
) -> None:
    gone, kept = _view(client, b"one"), _view(client, b"two")

    assert client.delete(f"/session/files/{gone}").status_code == 204

    assert _held(reader) == {kept}


def test_deleting_works_where_no_schedule_was_ever_read(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(provider_module, "_real_provider", None)
    assert client.delete("/session").status_code == 200


def _direct(tmp_path: pathlib.Path, parse_fn) -> tuple[ParserBackedMetricsProvider, FileStore]:
    store = FileStore(tmp_path)
    return (
        ParserBackedMetricsProvider(
            file_store=store, session_id_getter=lambda: SESSION, parse_fn=parse_fn
        ),
        store,
    )


def _save(store: FileStore, content: bytes) -> str:
    return store.save(
        session_id=SESSION, original_filename="x.mpp", file_bytes=content
    ).file_id


def test_a_read_that_outlives_its_file_is_not_kept(tmp_path: pathlib.Path) -> None:
    """A read takes minutes, and the session can end during it."""
    schedule, _ = _make_schedule_and_cpm()

    def ended_meanwhile(_path: str):
        store.delete_session(SESSION)
        provider.forget([file_id])
        return schedule

    provider, store = _direct(tmp_path, ended_meanwhile)
    file_id = _save(store, b"one")
    provider.metrics_for(file_id=file_id, original_filename="x.mpp")

    assert not provider._parse_cache


def test_reloading_a_page_that_is_still_loading_starts_one_read(
    tmp_path: pathlib.Path,
) -> None:
    schedule, _ = _make_schedule_and_cpm()
    started, finish = threading.Event(), threading.Event()
    reads: list[str] = []

    def slow(path: str):
        reads.append(path)
        if path.endswith(f"{first}.mpp"):
            started.set()
            assert finish.wait(10)
        return schedule

    provider, store = _direct(tmp_path, slow)
    first, other = _save(store, b"one"), _save(store, b"two")
    answers: list[object] = []

    def load(file_id: str) -> threading.Thread:
        thread = threading.Thread(
            target=lambda: answers.append(
                provider.metrics_for(file_id=file_id, original_filename="x.mpp")
            )
        )
        thread.start()
        return thread

    opened = load(first)
    assert started.wait(10)
    reloaded = load(first)
    # Another schedule is not held up behind this one.
    elsewhere = load(other)
    elsewhere.join(10)
    assert not elsewhere.is_alive()
    reloaded.join(0.3)
    assert reloaded.is_alive()

    finish.set()
    opened.join(10)
    reloaded.join(10)
    assert len(answers) == 3
    assert [pathlib.Path(p).stem for p in reads] == [first, other]
