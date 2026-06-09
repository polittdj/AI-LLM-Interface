"""Unit tests for ``ParserBackedMetricsProvider.metrics_for_many``.

Mirrors :mod:`tests.test_parser_backed_provider`: a real
:class:`FileStore` on ``tmp_path`` supplies the upload records and the
on-disk bytes, a stub ``parse_fn`` returns a synthetic :class:`Schedule`
(no real :func:`parse_mpp` — COM is unavailable here), and the real
:func:`compute_cpm` + :func:`build_dashboard_metrics` run for real. No
Flask request context, no COM, no MS Project.
"""

from __future__ import annotations

import pathlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from app.metrics.dashboard.parser_backed_provider import (
    _MAX_PARSE_CACHE_ENTRIES,
    ParserBackedMetricsProvider,
)
from app.models.schedule import Schedule
from app.storage.file_store import FileStore
from tests.test_metrics_real_provider import _make_schedule_and_cpm


def _persist(
    file_store: FileStore,
    session_id: str,
    original_filename: str = "schedule.mpp",
) -> str:
    """Persist dummy bytes via FileStore.save; return the new file_id."""
    record = file_store.save(
        session_id=session_id,
        original_filename=original_filename,
        file_bytes=b"dummy-mpp-bytes",
    )
    return record.file_id


def _schedule_with_status(status_date: datetime | None) -> Schedule:
    """Synthetic schedule whose status_date is set to ``status_date``."""
    schedule, _ = _make_schedule_and_cpm()
    return schedule.model_copy(update={"status_date": status_date})


def _make_parse_stub(
    status_by_file_id: dict[str, datetime | None],
    *,
    calls: list[str] | None = None,
) -> Callable[[str], Schedule]:
    """Build a stub parse_fn that returns a schedule keyed off the path.

    The path is ``<root>/<session>/<file_id>.mpp``; the stub recovers the
    file_id from the stem and returns a schedule carrying that file's
    configured status_date.
    """

    def _parse(path: str) -> Schedule:
        if calls is not None:
            calls.append(path)
        file_id = pathlib.Path(path).stem
        return _schedule_with_status(status_by_file_id[file_id])

    return _parse


def _parse_must_not_be_called(path: str) -> Schedule:
    raise AssertionError(f"parse_fn must not be called; got {path!r}")


def test_empty_files_returns_empty_series(tmp_path: pathlib.Path) -> None:
    """An empty file list yields an empty, valid series."""
    provider = ParserBackedMetricsProvider(
        file_store=FileStore(tmp_path),
        session_id_getter=lambda: uuid.uuid4().hex,
        parse_fn=_parse_must_not_be_called,
    )
    series = provider.metrics_for_many([])
    assert series.file_count == 0
    assert series.snapshots == ()
    assert series.warnings == ()
    assert series.generated_at.tzinfo is not None


def test_orders_snapshots_by_status_date(tmp_path: pathlib.Path) -> None:
    """Out-of-order stubs come back earliest-first."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_mar = _persist(file_store, session_id)
    fid_jan = _persist(file_store, session_id)
    fid_feb = _persist(file_store, session_id)
    status = {
        fid_mar: datetime(2024, 3, 1, tzinfo=UTC),
        fid_jan: datetime(2024, 1, 1, tzinfo=UTC),
        fid_feb: datetime(2024, 2, 1, tzinfo=UTC),
    }
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status),
    )

    series = provider.metrics_for_many(
        [(fid_mar, "mar.mpp"), (fid_jan, "jan.mpp"), (fid_feb, "feb.mpp")]
    )

    assert [s.file_id for s in series.snapshots] == [fid_jan, fid_feb, fid_mar]
    assert series.file_count == 3
    assert all(s.metrics is not None for s in series.snapshots)
    assert series.generated_at.tzinfo is not None


def test_deterministic_tie_break_for_equal_status_date(
    tmp_path: pathlib.Path,
) -> None:
    """Equal status_date breaks by original_filename then file_id."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    same = datetime(2024, 1, 1, tzinfo=UTC)
    fid_1 = _persist(file_store, session_id)
    fid_2 = _persist(file_store, session_id)
    fid_3 = _persist(file_store, session_id)
    status = {fid_1: same, fid_2: same, fid_3: same}
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status),
    )

    # Two share "dup.mpp" (tie-break falls to file_id); "aaa.mpp" sorts
    # ahead of both on original_filename.
    files = [
        (fid_1, "dup.mpp"),
        (fid_2, "aaa.mpp"),
        (fid_3, "dup.mpp"),
    ]
    series = provider.metrics_for_many(files)

    ordered = [(s.original_filename, s.file_id) for s in series.snapshots]
    assert ordered == sorted(
        [("dup.mpp", fid_1), ("aaa.mpp", fid_2), ("dup.mpp", fid_3)]
    )


def test_none_status_date_ordered_last_with_warning(
    tmp_path: pathlib.Path,
) -> None:
    """A None-status_date snapshot is ordered last and flagged."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_dated = _persist(file_store, session_id)
    fid_none = _persist(file_store, session_id)
    status = {
        fid_dated: datetime(2024, 1, 1, tzinfo=UTC),
        fid_none: None,
    }
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status),
    )

    series = provider.metrics_for_many(
        [(fid_none, "none.mpp"), (fid_dated, "dated.mpp")]
    )

    last = series.snapshots[-1]
    assert last.file_id == fid_none
    assert last.status_date is None
    assert last.metrics is not None  # parsed fine, just no status date
    assert last.error is None
    assert last.ordering_warning is not None
    assert series.warnings  # at least one batch warning present


def test_per_file_metrics_map_to_correct_file_id(
    tmp_path: pathlib.Path,
) -> None:
    """Each snapshot's metrics carry the matching file_id / filename."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_1 = _persist(file_store, session_id)
    fid_2 = _persist(file_store, session_id)
    status = {
        fid_1: datetime(2024, 1, 1, tzinfo=UTC),
        fid_2: datetime(2024, 2, 1, tzinfo=UTC),
    }
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status),
    )

    series = provider.metrics_for_many(
        [(fid_1, "one.mpp"), (fid_2, "two.mpp")]
    )

    by_id = {s.file_id: s for s in series.snapshots}
    assert by_id[fid_1].metrics is not None
    assert by_id[fid_1].metrics.file_id == fid_1
    assert by_id[fid_1].metrics.original_filename == "one.mpp"
    assert by_id[fid_2].metrics is not None
    assert by_id[fid_2].metrics.file_id == fid_2
    assert by_id[fid_2].metrics.original_filename == "two.mpp"


def test_cache_parses_each_file_once_across_two_calls(
    tmp_path: pathlib.Path,
) -> None:
    """Two metrics_for_many calls parse each file exactly once (not 2x)."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_1 = _persist(file_store, session_id)
    fid_2 = _persist(file_store, session_id)
    status = {
        fid_1: datetime(2024, 1, 1, tzinfo=UTC),
        fid_2: datetime(2024, 2, 1, tzinfo=UTC),
    }
    calls: list[str] = []
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status, calls=calls),
    )
    files = [(fid_1, "one.mpp"), (fid_2, "two.mpp")]

    provider.metrics_for_many(files)
    provider.metrics_for_many(files)

    # Two files, parsed once each — the cache prevents a second parse.
    assert len(calls) == 2


def test_failure_isolation_one_file_raises(tmp_path: pathlib.Path) -> None:
    """A raising parse_fn for one file fails only that snapshot."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_ok = _persist(file_store, session_id)
    fid_bad = _persist(file_store, session_id)
    status = {fid_ok: datetime(2024, 1, 1, tzinfo=UTC)}
    bad_path = str(tmp_path / session_id / f"{fid_bad}.mpp")

    def _parse(path: str) -> Schedule:
        if path == bad_path:
            raise RuntimeError("synthetic parse failure")
        return _schedule_with_status(status[pathlib.Path(path).stem])

    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_parse,
    )

    series = provider.metrics_for_many(
        [(fid_ok, "ok.mpp"), (fid_bad, "bad.mpp")]
    )

    assert series.file_count == 2
    by_id = {s.file_id: s for s in series.snapshots}

    bad = by_id[fid_bad]
    assert bad.metrics is None
    assert bad.error is not None
    # CUI-safe: the surfaced reason carries the exception CATEGORY only,
    # never the raw message (which could embed the .mpp path or CUI).
    assert "could not be parsed or analysed" in bad.error
    assert "RuntimeError" in bad.error
    assert "synthetic parse failure" not in bad.error
    assert bad.status_date is None
    assert bad.ordering_warning is not None
    assert series.snapshots[-1].file_id == fid_bad  # ordered last

    ok = by_id[fid_ok]
    assert ok.metrics is not None
    assert ok.error is None
    assert ok.status_date == datetime(2024, 1, 1, tzinfo=UTC)

    assert any("failed to parse" in w for w in series.warnings)


def test_missing_on_disk_file_error_is_path_free(tmp_path: pathlib.Path) -> None:
    """A missing .mpp yields a neutral error that never leaks the path (CUI)."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid = _persist(file_store, session_id)
    # Remove the bytes on disk but keep the sidecar record -> mpp_path absent.
    (tmp_path / session_id / f"{fid}.mpp").unlink()

    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_parse_must_not_be_called,
    )

    series = provider.metrics_for_many([(fid, "secret-name.mpp")])
    snap = series.snapshots[0]
    assert snap.metrics is None
    assert snap.error == "The uploaded file could not be located in local storage."
    # The absolute on-disk path, the session id, and the file_id must NOT
    # appear in the surfaced error string.
    assert str(tmp_path) not in snap.error
    assert session_id not in snap.error
    assert fid not in snap.error


def test_naive_status_date_is_isolated_not_a_batch_abort(
    tmp_path: pathlib.Path,
) -> None:
    """A tz-naive status_date fails only its own snapshot, not the batch.

    Simulates a misbehaving parser: model_copy bypasses Schedule's
    tz-aware validator, so the schedule carries a naive status_date. The
    snapshot-level validator rejects it and per-file isolation turns it
    into a failure snapshot while the sibling file still succeeds.
    """
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_naive = _persist(file_store, session_id)
    fid_ok = _persist(file_store, session_id)
    status = {
        fid_naive: datetime(2024, 1, 1),  # naive -> rejected at snapshot
        fid_ok: datetime(2024, 2, 1, tzinfo=UTC),
    }
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status),
    )

    series = provider.metrics_for_many(
        [(fid_naive, "naive.mpp"), (fid_ok, "ok.mpp")]
    )

    assert series.file_count == 2  # batch survived
    by_id = {s.file_id: s for s in series.snapshots}
    assert by_id[fid_naive].metrics is None  # isolated failure
    assert by_id[fid_naive].error is not None
    assert by_id[fid_ok].metrics is not None  # sibling unaffected
    assert by_id[fid_ok].status_date == datetime(2024, 2, 1, tzinfo=UTC)


def test_failed_file_not_double_counted_in_warnings(
    tmp_path: pathlib.Path,
) -> None:
    """A failure is reported once (as failed), not also as 'no status date'."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_bad = _persist(file_store, session_id)

    def _parse(path: str) -> Schedule:
        raise RuntimeError("boom")

    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_parse,
    )

    series = provider.metrics_for_many([(fid_bad, "bad.mpp")])
    assert any("failed to parse" in w for w in series.warnings)
    # The failure must NOT also be counted by the undated advisory.
    assert not any("reported no status date" in w for w in series.warnings)


def test_cache_hit_rebuilds_on_changed_display_name(
    tmp_path: pathlib.Path,
) -> None:
    """Re-analysing the same bytes under a new display name is not stale."""
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid = _persist(file_store, session_id)
    status = {fid: datetime(2024, 1, 1, tzinfo=UTC)}
    calls: list[str] = []
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status, calls=calls),
    )

    first = provider.metrics_for_many([(fid, "first.mpp")])
    second = provider.metrics_for_many([(fid, "second.mpp")])

    assert first.snapshots[0].metrics.original_filename == "first.mpp"
    # The metrics carry the CURRENT name, never the cached/stale one.
    assert second.snapshots[0].original_filename == "second.mpp"
    assert second.snapshots[0].metrics.original_filename == "second.mpp"
    assert len(calls) == 2  # name change forced a rebuild (cache miss)


def test_parse_cache_is_bounded_and_evicts_oldest(
    tmp_path: pathlib.Path,
) -> None:
    """Driving > _MAX_PARSE_CACHE_ENTRIES distinct files caps the cache.

    The provider is a process-lifetime singleton, so its parse-once cache
    must not grow without bound. After analysing more distinct files than
    the cap, the cache holds exactly _MAX_PARSE_CACHE_ENTRIES entries and
    the earliest-inserted (least-recently-used) files have been evicted
    while the most recent are retained.
    """
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    base = datetime(2024, 1, 1, tzinfo=UTC)

    overflow = 5
    count = _MAX_PARSE_CACHE_ENTRIES + overflow
    files: list[tuple[str, str]] = []
    status: dict[str, datetime | None] = {}
    for index in range(count):
        fid = _persist(file_store, session_id)
        files.append((fid, f"f{index}.mpp"))
        status[fid] = base + timedelta(days=index)

    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status),
    )

    series = provider.metrics_for_many(files)

    assert series.file_count == count  # every file is still snapshotted
    # The cache is capped: it never exceeds the bound and lands exactly on it.
    assert len(provider._parse_cache) <= _MAX_PARSE_CACHE_ENTRIES
    assert len(provider._parse_cache) == _MAX_PARSE_CACHE_ENTRIES

    cached_file_ids = {key[0] for key in provider._parse_cache}
    # The first `overflow` inserted (oldest) were evicted; the rest remain.
    for fid, _ in files[:overflow]:
        assert fid not in cached_file_ids
    for fid, _ in files[overflow:]:
        assert fid in cached_file_ids


def test_parse_cache_lru_retains_recently_accessed_entry(
    tmp_path: pathlib.Path,
) -> None:
    """A re-accessed (cache-hit) entry survives eviction over colder ones.

    Fill the cache to exactly the cap, re-access the oldest entry (a cache
    hit promotes it to most-recently-used), then insert one new file. The
    single eviction that follows must drop the now-oldest *unaccessed*
    entry, never the one just re-accessed.
    """
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    base = datetime(2024, 1, 1, tzinfo=UTC)

    files: list[tuple[str, str]] = []
    status: dict[str, datetime | None] = {}
    for index in range(_MAX_PARSE_CACHE_ENTRIES):
        fid = _persist(file_store, session_id)
        files.append((fid, f"f{index}.mpp"))
        status[fid] = base + timedelta(days=index)

    # One extra file, added later to push the cache one over the cap.
    extra_fid = _persist(file_store, session_id)
    extra_file = (extra_fid, "extra.mpp")
    status[extra_fid] = base + timedelta(days=_MAX_PARSE_CACHE_ENTRIES)

    calls: list[str] = []
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status, calls=calls),
    )

    # Fill the cache to exactly the cap (no eviction yet).
    provider.metrics_for_many(files)
    assert len(provider._parse_cache) == _MAX_PARSE_CACHE_ENTRIES
    parses_after_fill = len(calls)

    oldest_fid = files[0][0]
    second_oldest_fid = files[1][0]

    # Re-access the oldest entry: a cache HIT (no re-parse) that promotes
    # it to most-recently-used.
    provider.metrics_for_many([files[0]])
    assert len(calls) == parses_after_fill  # hit -> parse_fn not called again

    # Insert a brand-new file: pushes the cache one over the cap, forcing a
    # single eviction of the now-oldest *unaccessed* entry.
    provider.metrics_for_many([extra_file])

    assert len(provider._parse_cache) == _MAX_PARSE_CACHE_ENTRIES
    cached_file_ids = {key[0] for key in provider._parse_cache}
    assert oldest_fid in cached_file_ids  # re-accessed -> retained
    assert second_oldest_fid not in cached_file_ids  # evicted in its place
    assert extra_fid in cached_file_ids  # newest -> present
