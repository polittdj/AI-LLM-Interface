"""Engine tests for consecutive snapshot-pair orchestration.

Covers :func:`app.engine.series_analysis.analyze_consecutive_pairs`
end-to-end over the synthetic fixture builders and the real CPM
engine — no COM, no engine monkeypatching except the single
failure-isolation case that stubs ``compare_schedules`` in the
``series_analysis`` namespace. Also locks in the no-circular-import
invariant for the new contracts/engine module pair, mirroring
:mod:`tests.engine.test_no_circular_import_constraint_cross_version`.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from app.engine import series_analysis
from app.engine.comparator import ComparatorOptions
from app.engine.cpm import compute_cpm
from app.engine.delta import ComparatorResult
from app.engine.series_analysis import SeriesAnalysisItem, analyze_consecutive_pairs
from app.models.schedule import Schedule
from tests.fixtures.metric_schedules import empty_schedule
from tests.fixtures.schedules import small_fs_chain

_SD_1 = datetime(2026, 5, 1, 8, 0, tzinfo=UTC)
_SD_2 = datetime(2026, 5, 8, 8, 0, tzinfo=UTC)
_SD_3 = datetime(2026, 5, 15, 8, 0, tzinfo=UTC)


def _item(
    file_id: str,
    filename: str,
    status_date: datetime | None,
    builder: Callable[[], Schedule] = small_fs_chain,
) -> SeriesAnalysisItem:
    """Build one analysed snapshot from a synthetic fixture builder."""
    schedule = builder().model_copy(update={"status_date": status_date})
    return SeriesAnalysisItem(
        file_id=file_id,
        original_filename=filename,
        schedule=schedule,
        cpm_result=compute_cpm(schedule),
    )


# ---------------------------------------------------------------------------
# (a) three dated snapshots → two ordered success pairs
# ---------------------------------------------------------------------------


def test_three_dated_snapshots_yield_two_ordered_success_pairs() -> None:
    items = [
        # Deliberately out of upload order — the orchestrator sorts.
        _item("b" * 32, "rev_b.mpp", _SD_2),
        _item("c" * 32, "rev_c.mpp", _SD_3),
        _item("a" * 32, "rev_a.mpp", _SD_1),
    ]
    result = analyze_consecutive_pairs(items)

    assert result.pair_count == 2
    assert len(result.pairs) == 2
    assert result.excluded == ()
    assert result.warnings == ()
    assert result.generated_at.tzinfo is not None

    first, second = result.pairs
    assert (first.period_a_file_id, first.period_b_file_id) == ("a" * 32, "b" * 32)
    assert (second.period_a_file_id, second.period_b_file_id) == ("b" * 32, "c" * 32)
    assert first.period_a_status_date == _SD_1
    assert first.period_b_status_date == _SD_2
    assert second.period_a_status_date == _SD_2
    assert second.period_b_status_date == _SD_3

    for pair in result.pairs:
        assert pair.comparator_result is not None
        assert pair.manipulation_summary is not None
        assert pair.error is None
        assert pair.period_a_project_finish is not None
        assert pair.period_b_project_finish is not None


def test_success_pair_project_finishes_come_from_cpm_results() -> None:
    item_a = _item("a" * 32, "rev_a.mpp", _SD_1)
    item_b = _item("b" * 32, "rev_b.mpp", _SD_2)
    result = analyze_consecutive_pairs([item_a, item_b])

    (pair,) = result.pairs
    assert pair.period_a_project_finish == item_a.cpm_result.project_finish
    assert pair.period_b_project_finish == item_b.cpm_result.project_finish


# ---------------------------------------------------------------------------
# (b) mixed dated / undated → undated excluded, pairing uses only dated
# ---------------------------------------------------------------------------


def test_undated_snapshot_is_excluded_with_reason() -> None:
    items = [
        _item("a" * 32, "rev_a.mpp", _SD_1),
        _item("d" * 32, "undated.mpp", None),
        _item("b" * 32, "rev_b.mpp", _SD_2),
    ]
    result = analyze_consecutive_pairs(items)

    assert result.pair_count == 1
    (pair,) = result.pairs
    assert (pair.period_a_file_id, pair.period_b_file_id) == ("a" * 32, "b" * 32)

    (excluded,) = result.excluded
    assert excluded.file_id == "d" * 32
    assert excluded.original_filename == "undated.mpp"
    assert "no status date" in excluded.reason


# ---------------------------------------------------------------------------
# (c) zero and one dated item → empty pairs plus explanatory warning
# ---------------------------------------------------------------------------


def test_zero_items_yield_no_pairs_and_a_warning() -> None:
    result = analyze_consecutive_pairs([])
    assert result.pairs == ()
    assert result.pair_count == 0
    assert len(result.warnings) == 1
    assert "at least two dated snapshots" in result.warnings[0]


def test_one_dated_item_yields_no_pairs_and_a_warning() -> None:
    result = analyze_consecutive_pairs([_item("a" * 32, "rev_a.mpp", _SD_1)])
    assert result.pairs == ()
    assert result.pair_count == 0
    assert len(result.warnings) == 1
    assert "at least two dated snapshots" in result.warnings[0]


def test_one_dated_plus_one_undated_still_yields_no_pairs() -> None:
    result = analyze_consecutive_pairs(
        [
            _item("a" * 32, "rev_a.mpp", _SD_1),
            _item("d" * 32, "undated.mpp", None),
        ]
    )
    assert result.pairs == ()
    assert len(result.excluded) == 1
    assert len(result.warnings) == 1
    assert "at least two dated snapshots" in result.warnings[0]


# ---------------------------------------------------------------------------
# (d) equal status dates → pair still emitted plus zero-elapsed warning
# ---------------------------------------------------------------------------


def test_equal_status_dates_pair_and_warn() -> None:
    items = [
        _item("a" * 32, "rev_a.mpp", _SD_1),
        _item("b" * 32, "rev_b.mpp", _SD_1),
    ]
    result = analyze_consecutive_pairs(items)

    assert result.pair_count == 1
    (pair,) = result.pairs
    # Stable sort: the first input stays Period A.
    assert (pair.period_a_file_id, pair.period_b_file_id) == ("a" * 32, "b" * 32)
    assert pair.error is None

    (warning,) = result.warnings
    assert "rev_a.mpp" in warning
    assert "rev_b.mpp" in warning
    assert "zero elapsed days" in warning


# ---------------------------------------------------------------------------
# (e) failure isolation
# ---------------------------------------------------------------------------


class _SyntheticComparatorFailure(Exception):
    """Test-only failure whose message carries CUI-looking text."""


def test_comparator_failure_on_first_pair_does_not_abort_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = [
        _item("a" * 32, "rev_a.mpp", _SD_1),
        _item("b" * 32, "rev_b.mpp", _SD_2),
        _item("c" * 32, "rev_c.mpp", _SD_3),
    ]

    real_compare_schedules = series_analysis.compare_schedules
    calls = {"count": 0}

    def flaky_compare_schedules(
        period_a: Schedule,
        period_b: Schedule,
        options: ComparatorOptions | None = None,
    ) -> ComparatorResult:
        calls["count"] += 1
        if calls["count"] == 1:
            raise _SyntheticComparatorFailure(
                "C:/Tool/secret-project.mpp task 'Launch Vehicle Mate'"
            )
        return real_compare_schedules(period_a, period_b, options)

    monkeypatch.setattr(series_analysis, "compare_schedules", flaky_compare_schedules)

    result = analyze_consecutive_pairs(items)
    assert result.pair_count == 2
    failed, succeeded = result.pairs

    assert failed.error == "comparator failed: _SyntheticComparatorFailure"
    assert failed.comparator_result is None
    assert failed.manipulation_summary is None
    assert failed.period_a_project_finish is None
    assert failed.period_b_project_finish is None
    # CUI hygiene: exception class name only — never the message text.
    assert "secret-project" not in failed.error
    assert "Launch Vehicle Mate" not in failed.error

    assert succeeded.error is None
    assert succeeded.comparator_result is not None
    assert succeeded.manipulation_summary is not None


def test_scoring_failure_discards_comparator_result() -> None:
    """A genuine scoring-stage failure (no monkeypatching): the
    project-finish Focus Point cannot resolve on an empty schedule, so
    ``score_manipulation`` raises ``FocusPointError`` after the
    comparator already succeeded. Never-partial: the failure pair
    drops the comparator emission too."""
    items = [
        _item("a" * 32, "empty_a.mpp", _SD_1, builder=empty_schedule),
        _item("b" * 32, "empty_b.mpp", _SD_2, builder=empty_schedule),
    ]
    result = analyze_consecutive_pairs(items)

    (pair,) = result.pairs
    assert pair.error == "manipulation scoring failed: FocusPointError"
    assert pair.comparator_result is None
    assert pair.manipulation_summary is None


def test_none_cpm_result_raises_value_error() -> None:
    schedule = small_fs_chain().model_copy(update={"status_date": _SD_1})
    bad_item = SeriesAnalysisItem(
        file_id="a" * 32,
        original_filename="rev_a.mpp",
        schedule=schedule,
        cpm_result=None,  # type: ignore[arg-type]
    )
    with pytest.raises(ValueError, match="non-None cpm_result"):
        analyze_consecutive_pairs([bad_item])


# ---------------------------------------------------------------------------
# (g) determinism
# ---------------------------------------------------------------------------


def test_identical_inputs_produce_identical_output_modulo_generated_at() -> None:
    items = [
        _item("a" * 32, "rev_a.mpp", _SD_1),
        _item("d" * 32, "undated.mpp", None),
        _item("b" * 32, "rev_b.mpp", _SD_2),
        _item("c" * 32, "rev_c.mpp", _SD_3),
    ]
    first = analyze_consecutive_pairs(items)
    second = analyze_consecutive_pairs(items)

    assert first.pairs == second.pairs
    assert first.excluded == second.excluded
    assert first.warnings == second.warnings
    assert first.pair_count == second.pair_count


# ---------------------------------------------------------------------------
# (h) no-circular-import regression, mirroring
#     tests/engine/test_no_circular_import_constraint_cross_version.py
# ---------------------------------------------------------------------------


def _run_in_fresh_interpreter(snippet: str) -> subprocess.CompletedProcess[str]:
    """Run ``snippet`` in a clean Python subprocess.

    Using a subprocess avoids polluting the in-process module cache,
    which would otherwise cause class-identity mismatches in unrelated
    tests.
    """
    return subprocess.run(
        [sys.executable, "-c", snippet],
        capture_output=True,
        text=True,
        check=False,
    )


def test_series_analysis_imports_without_cycle() -> None:
    """Direct import of the engine module must succeed standalone."""
    result = _run_in_fresh_interpreter(textwrap.dedent("""
        from app.engine.series_analysis import (
            SeriesAnalysisItem,
            analyze_consecutive_pairs,
        )
        assert SeriesAnalysisItem is not None
        assert analyze_consecutive_pairs is not None
        print("OK")
    """))
    assert result.returncode == 0, (
        f"engine module import failed: stdout={result.stdout!r} "
        f"stderr={result.stderr!r}"
    )
    assert "OK" in result.stdout


def test_contracts_series_comparison_imports_without_cycle() -> None:
    """Direct import of the contracts module must succeed standalone."""
    result = _run_in_fresh_interpreter(textwrap.dedent("""
        from app.contracts.series_comparison import (
            ExcludedSnapshot,
            SeriesComparison,
            SnapshotPairAnalysis,
        )
        assert ExcludedSnapshot is not None
        assert SeriesComparison is not None
        assert SnapshotPairAnalysis is not None
        print("OK")
    """))
    assert result.returncode == 0, (
        f"contracts module import failed: stdout={result.stdout!r} "
        f"stderr={result.stderr!r}"
    )
    assert "OK" in result.stdout


def test_contracts_first_then_engine_init_import_chain() -> None:
    """The contracts package init must be able to complete while the
    engine package init (which now eagerly imports
    ``app.engine.series_analysis``) runs mid-load — the exact chain
    that would resurrect the cycle if ``series_analysis`` re-added an
    eager top-level import of the contracts module."""
    result = _run_in_fresh_interpreter(textwrap.dedent("""
        # Trigger contracts package init first (the failure path)
        from app.contracts import SeriesComparison
        # Then the eager engine-side public API
        from app.engine import SeriesAnalysisItem, analyze_consecutive_pairs
        assert SeriesComparison is not None
        assert SeriesAnalysisItem is not None
        assert analyze_consecutive_pairs is not None
        print("OK")
    """))
    assert result.returncode == 0, (
        f"contracts-first import chain failed: stdout={result.stdout!r} "
        f"stderr={result.stderr!r}"
    )
    assert "OK" in result.stdout
