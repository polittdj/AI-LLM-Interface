"""Unit tests for ``ParserBackedMetricsProvider.series_comparison_for_many``.

Mirrors :mod:`tests.test_metrics_for_many`: a real :class:`FileStore`
on ``tmp_path`` supplies the upload records and the on-disk bytes, a
stub ``parse_fn`` returns a synthetic :class:`Schedule` (no real
:func:`parse_mpp` — COM is unavailable here), and the real
:func:`compute_cpm` plus the real snapshot-pair engine
(:func:`analyze_consecutive_pairs`) run for real. No Flask request
context, no COM, no MS Project.
"""

from __future__ import annotations

import pathlib
import uuid
from datetime import UTC, datetime

from app.metrics.dashboard.parser_backed_provider import ParserBackedMetricsProvider
from app.models.schedule import Schedule
from app.storage.file_store import FileStore
from tests.test_metrics_for_many import _make_parse_stub, _persist, _schedule_with_status

_SD_JAN = datetime(2024, 1, 1, tzinfo=UTC)
_SD_FEB = datetime(2024, 2, 1, tzinfo=UTC)
_SD_MAR = datetime(2024, 3, 1, tzinfo=UTC)


def test_delegates_to_engine_and_orders_pairs_by_status_date(
    tmp_path: pathlib.Path,
) -> None:
    """Files passed out of order come back as status-date-ordered pairs.

    The provider hands the items to the real
    ``analyze_consecutive_pairs`` in input order; the ENGINE sorts by
    status date, so the pairs prove the delegation (the provider adds
    no ordering of its own).
    """
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_mar = _persist(file_store, session_id)
    fid_jan = _persist(file_store, session_id)
    fid_feb = _persist(file_store, session_id)
    status = {fid_mar: _SD_MAR, fid_jan: _SD_JAN, fid_feb: _SD_FEB}
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status),
        # compute_fn left as the real default — CPM runs for real, and the
        # real engine pairs the snapshots.
    )

    result = provider.series_comparison_for_many(
        [(fid_mar, "mar.mpp"), (fid_jan, "jan.mpp"), (fid_feb, "feb.mpp")]
    )

    assert result.pair_count == 2
    assert result.excluded == ()
    assert result.warnings == ()
    assert result.generated_at.tzinfo is not None

    first, second = result.pairs
    assert (first.period_a_file_id, first.period_b_file_id) == (fid_jan, fid_feb)
    assert (second.period_a_file_id, second.period_b_file_id) == (fid_feb, fid_mar)
    assert first.period_a_status_date == _SD_JAN
    assert first.period_b_status_date == _SD_FEB
    assert second.period_a_status_date == _SD_FEB
    assert second.period_b_status_date == _SD_MAR

    for pair in result.pairs:
        assert pair.error is None
        assert pair.comparator_result is not None
        assert pair.manipulation_summary is not None
        # Project finishes come from the real CPM pass.
        assert pair.period_a_project_finish is not None
        assert pair.period_a_project_finish.tzinfo is not None
        assert pair.period_b_project_finish is not None
        assert pair.period_b_project_finish.tzinfo is not None


def test_empty_files_returns_valid_empty_series(tmp_path: pathlib.Path) -> None:
    """No files -> zero pairs plus the engine's too-few-snapshots warning."""
    provider = ParserBackedMetricsProvider(
        file_store=FileStore(tmp_path),
        session_id_getter=lambda: uuid.uuid4().hex,
        parse_fn=_make_parse_stub({}),
    )
    result = provider.series_comparison_for_many([])
    assert result.pairs == ()
    assert result.pair_count == 0
    assert result.excluded == ()
    assert any("at least two dated snapshots" in w for w in result.warnings)


def test_metrics_then_series_comparison_parses_each_file_once(
    tmp_path: pathlib.Path,
) -> None:
    """Both batch methods share the parse-once cache.

    metrics_for_many followed by series_comparison_for_many over the
    same files parses each file exactly once — the pair path reuses the
    cached (schedule, cpm_result) instead of re-parsing.
    """
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_1 = _persist(file_store, session_id)
    fid_2 = _persist(file_store, session_id)
    fid_3 = _persist(file_store, session_id)
    status = {fid_1: _SD_JAN, fid_2: _SD_FEB, fid_3: _SD_MAR}
    calls: list[str] = []
    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_make_parse_stub(status, calls=calls),
    )
    files = [(fid_1, "one.mpp"), (fid_2, "two.mpp"), (fid_3, "three.mpp")]

    series = provider.metrics_for_many(files)
    assert series.file_count == 3
    assert len(calls) == 3  # each file parsed exactly once so far

    result = provider.series_comparison_for_many(files)
    assert result.pair_count == 2
    assert len(calls) == 3  # cache hits — no file parsed a second time


def test_failing_file_is_omitted_and_no_exception_text_leaks(
    tmp_path: pathlib.Path,
) -> None:
    """One of three files raising at parse leaves one pair from the rest.

    The failed file is omitted from the engine's item list (its failure
    stays visible via metrics_for_many's per-snapshot error path) and no
    exception message text appears anywhere in the emitted series.
    """
    file_store = FileStore(tmp_path)
    session_id = uuid.uuid4().hex
    fid_jan = _persist(file_store, session_id)
    fid_bad = _persist(file_store, session_id)
    fid_mar = _persist(file_store, session_id)
    status = {fid_jan: _SD_JAN, fid_mar: _SD_MAR}
    bad_path = str(tmp_path / session_id / f"{fid_bad}.mpp")

    def _parse(path: str) -> Schedule:
        if path == bad_path:
            raise RuntimeError(
                "synthetic parse failure C:/Tool/secret-project.mpp"
            )
        return _schedule_with_status(status[pathlib.Path(path).stem])

    provider = ParserBackedMetricsProvider(
        file_store=file_store,
        session_id_getter=lambda: session_id,
        parse_fn=_parse,
    )

    result = provider.series_comparison_for_many(
        [(fid_jan, "jan.mpp"), (fid_bad, "bad.mpp"), (fid_mar, "mar.mpp")]
    )

    # The two surviving files form exactly one consecutive window.
    assert result.pair_count == 1
    (pair,) = result.pairs
    assert (pair.period_a_file_id, pair.period_b_file_id) == (fid_jan, fid_mar)
    assert pair.error is None

    # Omitted, not excluded: exclusion is the engine's no-status-date
    # category; a parse failure never reaches the engine at all.
    assert result.excluded == ()
    assert result.warnings == ()

    # CUI error-string hygiene: nothing from the exception — message,
    # path, or otherwise — appears anywhere in the emitted series.
    dumped = result.model_dump_json()
    assert "synthetic parse failure" not in dumped
    assert "secret-project" not in dumped
    assert "RuntimeError" not in dumped
    assert "bad.mpp" not in dumped
