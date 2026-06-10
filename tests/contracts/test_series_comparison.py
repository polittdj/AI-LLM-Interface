"""Frozen-contract tests for the snapshot-pair series-comparison types.

Validator coverage for :mod:`app.contracts.series_comparison`: the
success/failure exactly-one-of invariant on
:class:`SnapshotPairAnalysis`, the status-date ordering invariants on
pair and series, the ``pair_count`` consistency check, and the
tz-aware requirements. No engine logic is exercised here —
:mod:`tests.engine.test_series_analysis` covers the orchestration.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.contracts.manipulation_scoring import ManipulationScoringSummary
from app.contracts.series_comparison import (
    ExcludedSnapshot,
    SeriesComparison,
    SnapshotPairAnalysis,
)
from app.engine.delta import ComparatorResult

_SD_A = datetime(2026, 5, 1, 8, 0, tzinfo=UTC)
_SD_B = datetime(2026, 5, 8, 8, 0, tzinfo=UTC)
_SD_C = datetime(2026, 5, 15, 8, 0, tzinfo=UTC)
_NOW = datetime(2026, 5, 20, 12, 0, tzinfo=UTC)


def _comparator_result() -> ComparatorResult:
    """Minimal valid M9 emission for a success pair."""
    return ComparatorResult(
        period_a_status_date=_SD_A,
        period_b_status_date=_SD_B,
        task_deltas=(),
        relationship_deltas=(),
        added_task_uids=frozenset(),
        deleted_task_uids=frozenset(),
        matched_task_count=0,
    )


def _scoring_summary() -> ManipulationScoringSummary:
    """Minimal valid M11 emission for a success pair (all-clean)."""
    return ManipulationScoringSummary(
        total_score=0,
        uid_count_high=0,
        uid_count_medium=0,
        uid_count_low=0,
        uid_count_joined_primary=0,
        uid_count_eroding_toward_primary=0,
        uid_count_stable=0,
        uid_count_recovering=0,
        per_uid_results=(),
    )


def _pair(
    *,
    period_a_status_date: datetime = _SD_A,
    period_b_status_date: datetime = _SD_B,
    period_a_project_finish: datetime | None = None,
    period_b_project_finish: datetime | None = None,
    comparator_result: ComparatorResult | None = None,
    manipulation_summary: ManipulationScoringSummary | None = None,
    error: str | None = None,
) -> SnapshotPairAnalysis:
    return SnapshotPairAnalysis(
        period_a_file_id="a" * 32,
        period_a_original_filename="rev_a.mpp",
        period_b_file_id="b" * 32,
        period_b_original_filename="rev_b.mpp",
        period_a_status_date=period_a_status_date,
        period_b_status_date=period_b_status_date,
        period_a_project_finish=period_a_project_finish,
        period_b_project_finish=period_b_project_finish,
        comparator_result=comparator_result,
        manipulation_summary=manipulation_summary,
        error=error,
    )


def _success_pair(
    period_a_status_date: datetime = _SD_A,
    period_b_status_date: datetime = _SD_B,
) -> SnapshotPairAnalysis:
    return _pair(
        period_a_status_date=period_a_status_date,
        period_b_status_date=period_b_status_date,
        comparator_result=_comparator_result(),
        manipulation_summary=_scoring_summary(),
    )


# ---------------------------------------------------------------------------
# Valid constructions
# ---------------------------------------------------------------------------


def test_success_pair_constructs() -> None:
    pair = _success_pair()
    assert pair.comparator_result is not None
    assert pair.manipulation_summary is not None
    assert pair.error is None


def test_failure_pair_constructs() -> None:
    pair = _pair(error="comparator failed: ComparatorError")
    assert pair.comparator_result is None
    assert pair.manipulation_summary is None
    assert pair.error == "comparator failed: ComparatorError"


def test_equal_status_dates_are_legal_on_a_pair() -> None:
    pair = _success_pair(period_a_status_date=_SD_A, period_b_status_date=_SD_A)
    assert pair.period_a_status_date == pair.period_b_status_date


def test_pair_is_frozen() -> None:
    pair = _success_pair()
    with pytest.raises(ValidationError):
        pair.error = "mutated"  # type: ignore[misc]


def test_series_constructs_with_matching_pair_count() -> None:
    series = SeriesComparison(
        pairs=(_success_pair(),),
        excluded=(
            ExcludedSnapshot(
                file_id="c" * 32,
                original_filename="undated.mpp",
                reason="snapshot has no status date",
            ),
        ),
        generated_at=_NOW,
        pair_count=1,
        warnings=("one snapshot was excluded",),
    )
    assert series.pair_count == len(series.pairs)
    assert len(series.excluded) == 1


# ---------------------------------------------------------------------------
# Success / failure exactly-one-of validator
# ---------------------------------------------------------------------------


def test_mixed_state_results_with_error_raises() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _pair(
            comparator_result=_comparator_result(),
            manipulation_summary=_scoring_summary(),
            error="comparator failed: ComparatorError",
        )


def test_mixed_state_comparator_only_raises() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _pair(comparator_result=_comparator_result())


def test_mixed_state_summary_only_raises() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _pair(manipulation_summary=_scoring_summary())


def test_mixed_state_partial_result_with_error_raises() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _pair(
            comparator_result=_comparator_result(),
            error="manipulation scoring failed: FocusPointError",
        )


def test_all_none_raises() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _pair()


def test_empty_error_string_raises() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _pair(error="")


# ---------------------------------------------------------------------------
# Status-date ordering validators
# ---------------------------------------------------------------------------


def test_period_b_before_period_a_raises() -> None:
    with pytest.raises(ValidationError, match="on or after"):
        _success_pair(period_a_status_date=_SD_B, period_b_status_date=_SD_A)


def test_series_pairs_out_of_order_raises() -> None:
    later = _success_pair(period_a_status_date=_SD_B, period_b_status_date=_SD_C)
    earlier = _success_pair(period_a_status_date=_SD_A, period_b_status_date=_SD_B)
    with pytest.raises(ValidationError, match="non-decreasing"):
        SeriesComparison(
            pairs=(later, earlier),
            excluded=(),
            generated_at=_NOW,
            pair_count=2,
            warnings=(),
        )


def test_series_pairs_equal_period_a_dates_are_legal() -> None:
    series = SeriesComparison(
        pairs=(
            _success_pair(period_a_status_date=_SD_A, period_b_status_date=_SD_A),
            _success_pair(period_a_status_date=_SD_A, period_b_status_date=_SD_B),
        ),
        excluded=(),
        generated_at=_NOW,
        pair_count=2,
        warnings=(),
    )
    assert series.pair_count == 2


# ---------------------------------------------------------------------------
# pair_count validator
# ---------------------------------------------------------------------------


def test_pair_count_mismatch_raises() -> None:
    with pytest.raises(ValidationError, match="pair_count"):
        SeriesComparison(
            pairs=(_success_pair(),),
            excluded=(),
            generated_at=_NOW,
            pair_count=2,
            warnings=(),
        )


# ---------------------------------------------------------------------------
# tz-aware validators
# ---------------------------------------------------------------------------


def test_naive_period_a_status_date_raises() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        _success_pair(period_a_status_date=datetime(2026, 5, 1, 8, 0))


def test_naive_period_b_status_date_raises() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        _success_pair(period_b_status_date=datetime(2026, 5, 8, 8, 0))


def test_naive_project_finish_raises() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        _pair(
            period_a_project_finish=datetime(2026, 6, 1, 16, 0),
            comparator_result=_comparator_result(),
            manipulation_summary=_scoring_summary(),
        )


def test_naive_generated_at_raises() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        SeriesComparison(
            pairs=(),
            excluded=(),
            generated_at=datetime(2026, 5, 20, 12, 0),
            pair_count=0,
            warnings=(),
        )


# ---------------------------------------------------------------------------
# extra="forbid"
# ---------------------------------------------------------------------------


def test_extra_field_on_excluded_snapshot_raises() -> None:
    with pytest.raises(ValidationError):
        ExcludedSnapshot(
            file_id="c" * 32,
            original_filename="undated.mpp",
            reason="snapshot has no status date",
            surprise="nope",  # type: ignore[call-arg]
        )
