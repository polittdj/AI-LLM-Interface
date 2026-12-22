"""Unit tests for ``app.metrics.dashboard.parser_backed_provider``.

The provider is exercised end-to-end without Flask or COM: a real
:class:`FileStore` on ``tmp_path`` supplies the upload record and the
on-disk bytes, a stub ``parse_fn`` returns the synthetic
:class:`Schedule` reused from :mod:`tests.test_metrics_real_provider`
(no real :func:`parse_mpp` — COM is unavailable here), and the real
:func:`compute_cpm` + :func:`build_dashboard_metrics` run for real.

``is_available`` is False in this sandbox (non-Windows), so
:func:`get_active_provider` stays on the mock provider by default; the
flag-on path is exercised via monkeypatch.
"""

from __future__ import annotations

import pathlib
import sys
import uuid

import pytest

from app.config import Config
from app.contracts.dashboard_metrics import DashboardMetrics
from app.metrics.dashboard.mock_provider import MockMetricsProvider
from app.metrics.dashboard.parser_backed_provider import ParserBackedMetricsProvider
from app.metrics.dashboard.provider import get_active_provider
from app.storage.file_store import FileStore
from tests.test_metrics_real_provider import _make_schedule_and_cpm


def _persist_dummy_mpp(file_store: FileStore, session_id: str) -> str:
    """Persist dummy bytes via FileStore's real ``save()`` API; return file_id.

    Uses the same keyword-only persistence call the ``/upload`` route uses
    (``save(session_id=..., original_filename=..., file_bytes=...)``), so the
    on-disk layout matches exactly what the provider resolves against.
    """
    record = file_store.save(
        session_id=session_id,
        original_filename="schedule.mpp",
        file_bytes=b"dummy-mpp-bytes",
    )
    return record.file_id


def _parse_must_not_be_called(path: str):
    raise AssertionError(f"parse_fn must not be called; got {path!r}")


def test_is_available_returns_bool_and_false_off_windows() -> None:
    """is_available() returns a bool; False in this (non-Windows) sandbox."""
    available = ParserBackedMetricsProvider().is_available()
    assert isinstance(available, bool)
    if sys.platform != "win32":
        assert available is False


def test_metrics_for_happy_path_runs_full_pipeline(tmp_path: pathlib.Path) -> None:
    """Happy path: stub parse -> real CPM -> real builder = valid metrics.

    The on-disk file lands via FileStore.save exactly where the provider's
    path resolution looks; reaching parse_fn proves both the existence check
    and the path mirror are correct.
    """
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    file_id = _persist_dummy_mpp(file_store, session_id)
    schedule, _ = _make_schedule_and_cpm()

    seen_paths: list[str] = []

    def _stub_parse(path: str):
        seen_paths.append(path)
        return schedule

    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_stub_parse,
        # compute_fn / build_fn left as real defaults — they run for real.
    )
    metrics = provider.metrics_for(
        file_id=file_id, original_filename="schedule.mpp"
    )

    assert isinstance(metrics, DashboardMetrics)
    assert metrics.parser_available is True
    assert metrics.mock_scenario is None
    assert len(metrics.cards) == 14
    assert metrics.file_id == file_id
    assert metrics.original_filename == "schedule.mpp"
    # The provider resolved exactly FileStore's on-disk path for this upload:
    # <upload_root>/<session_id>/<file_id>.mpp.
    expected_path = str(tmp_path / session_id / f"{file_id}.mpp")
    assert seen_paths == [expected_path]


def test_reloading_the_dashboard_does_not_read_the_file_again(
    tmp_path: pathlib.Path,
) -> None:
    """Each read starts Microsoft Project; the timeline shares the result."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    file_id = _persist_dummy_mpp(file_store, session_id)
    schedule, _ = _make_schedule_and_cpm()
    reads: list[str] = []

    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=lambda path: reads.append(path) or schedule,
    )
    first = provider.metrics_for(file_id=file_id, original_filename="schedule.mpp")
    assert provider.metrics_for(
        file_id=file_id, original_filename="schedule.mpp"
    ) == first
    provider.metrics_for_many([(file_id, "schedule.mpp")])

    assert len(reads) == 1


def test_metrics_for_unknown_file_id_raises_not_found(
    tmp_path: pathlib.Path,
) -> None:
    """A well-formed file_id with no matching record raises FileNotFoundError."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    _persist_dummy_mpp(file_store, session_id)  # a *different* file exists

    unknown_file_id = uuid.uuid4().hex  # well-formed, but never persisted
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_parse_must_not_be_called,
    )
    with pytest.raises(FileNotFoundError):
        provider.metrics_for(
            file_id=unknown_file_id, original_filename="schedule.mpp"
        )


def test_metrics_for_malformed_file_id_raises_value_error(
    tmp_path: pathlib.Path,
) -> None:
    """A malformed file_id raises ValueError before any store/parse work."""
    provider = ParserBackedMetricsProvider(
        file_store=FileStore(tmp_path),
        session_id_getter=lambda: uuid.uuid4().hex,
        parse_fn=_parse_must_not_be_called,
    )
    with pytest.raises(ValueError, match="32-character lowercase hex"):
        provider.metrics_for(file_id="not-a-valid-id", original_filename="x.mpp")


def test_get_active_provider_returns_mock_when_flag_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Flag unset (default OFF) -> MockMetricsProvider, exactly as before."""
    monkeypatch.delenv("SCHEDULE_PARSER_ENABLED", raising=False)
    assert Config.is_real_parser_enabled() is False
    assert isinstance(get_active_provider(), MockMetricsProvider)


def test_get_active_provider_returns_parser_backed_when_flag_on_and_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Flag ON and is_available() True -> ParserBackedMetricsProvider."""
    monkeypatch.setattr(Config, "is_real_parser_enabled", lambda: True)
    monkeypatch.setattr(
        ParserBackedMetricsProvider, "is_available", lambda self: True
    )
    assert isinstance(get_active_provider(), ParserBackedMetricsProvider)


def test_get_active_provider_memoises_real_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real provider is reused across calls so its parse cache persists.

    A fresh instance per call would reset the instance-level parse-once
    cache every request, defeating its stated purpose; the resolver must
    return the SAME instance.
    """
    import app.metrics.dashboard.provider as provider_module

    monkeypatch.setattr(Config, "is_real_parser_enabled", lambda: True)
    monkeypatch.setattr(
        ParserBackedMetricsProvider, "is_available", lambda self: True
    )
    # Start from a clean singleton; auto-reverted after the test.
    monkeypatch.setattr(provider_module, "_real_provider", None)

    first = get_active_provider()
    second = get_active_provider()

    assert isinstance(first, ParserBackedMetricsProvider)
    assert first is second  # same instance -> cache survives across calls
