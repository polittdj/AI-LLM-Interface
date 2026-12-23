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
from app.parsers.exceptions import ProjectTimeoutError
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


def _stored(tmp_path: pathlib.Path) -> list[pathlib.Path]:
    return [p for p in (tmp_path / "uploads").rglob("*") if p.is_file()]


@pytest.mark.legacy_dashboard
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


@pytest.mark.legacy_dashboard
@pytest.mark.parametrize(
    ("method", "path"), [("delete", "/session"), ("post", "/end-session-form")]
)
@pytest.mark.parametrize("damage", ["unreadable", "missing"])
def test_a_damaged_record_does_not_stop_the_wipe(
    client: FlaskClient,
    reader: ParserBackedMetricsProvider,
    tmp_path: pathlib.Path,
    method: str,
    path: str,
    damage: str,
) -> None:
    _view(client, b"one")
    (record,) = [p for p in _stored(tmp_path) if p.suffix == ".json"]
    record.write_text("{") if damage == "unreadable" else record.unlink()

    assert getattr(client, method)(path).status_code < 400

    assert _stored(tmp_path) == []
    assert _held(reader) == set()


@pytest.mark.legacy_dashboard
def test_removing_one_file_drops_only_that_one(
    client: FlaskClient, reader: ParserBackedMetricsProvider
) -> None:
    gone, kept = _view(client, b"one"), _view(client, b"two")

    assert client.delete(f"/session/files/{gone}").status_code == 204

    assert _held(reader) == {kept}


@pytest.mark.legacy_dashboard
@pytest.mark.parametrize(
    ("operation", "method", "path"),
    [
        ("delete_one", "delete", "/session/files/{}"),
        ("delete_session", "delete", "/session"),
        ("delete_session", "post", "/end-session-form"),
    ],
)
def test_a_deletion_that_fails_part_way_still_drops_what_was_read(
    client: FlaskClient,
    reader: ParserBackedMetricsProvider,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    method: str,
    path: str,
) -> None:
    """Windows refuses to remove a file something else has open."""
    file_id = _view(client, b"one")

    def refused(*_args: object, **_kwargs: object) -> None:
        raise PermissionError

    monkeypatch.setattr(FileStore, operation, refused)
    client.application.config["PROPAGATE_EXCEPTIONS"] = False
    assert getattr(client, method)(path.format(file_id)).status_code == 500

    assert _held(reader) == set()


@pytest.mark.legacy_dashboard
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
    assert not provider._reading


def test_a_waiting_reload_shares_the_failure_and_a_later_one_tries_again(
    tmp_path: pathlib.Path,
) -> None:
    """A read that ran out of time took five minutes to do it."""
    schedule, _ = _make_schedule_and_cpm()
    started, finish = threading.Event(), threading.Event()
    reads: list[str] = []

    def fails_once(path: str):
        reads.append(path)
        if len(reads) > 1:
            return schedule
        started.set()
        assert finish.wait(10)
        raise ProjectTimeoutError("Close Project.")

    provider, store = _direct(tmp_path, fails_once)
    file_id = _save(store, b"one")
    errors: list[Exception] = []

    def load() -> None:
        try:
            provider.metrics_for(file_id=file_id, original_filename="x.mpp")
        except ProjectTimeoutError as exc:
            errors.append(exc)

    opened, reloaded = threading.Thread(target=load), threading.Thread(target=load)
    opened.start()
    assert started.wait(10)
    reloaded.start()
    reloaded.join(0.3)
    assert reloaded.is_alive()
    finish.set()
    opened.join(10)
    reloaded.join(10)

    assert (len(errors), len(reads)) == (2, 1)
    provider.metrics_for(file_id=file_id, original_filename="x.mpp")
    assert len(reads) == 2
