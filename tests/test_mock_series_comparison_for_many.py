"""Unit tests for ``MockMetricsProvider.series_comparison_for_many``.

The mock provider emits a deterministic pair-analysis presentation
fixture — no engine calls, no parsing — whose anchors reuse the same
synthetic strictly-increasing status-date scheme ``metrics_for_many``
assigns, so snapshot panels and pair panels agree file-for-file. These
tests assert the series shape, the fixed comparator receipts the later
pair view renders, determinism, and that BOTH providers still satisfy
the runtime-checkable MetricsProvider Protocol (which now includes
``series_comparison_for_many``).
"""

from __future__ import annotations

from datetime import timedelta

from app.contracts.series_comparison import SeriesComparison
from app.engine.delta import DeltaType, RelationshipPresence, TaskPresence
from app.metrics.dashboard import MetricsProvider, MockMetricsProvider
from app.metrics.dashboard.mock_provider import _SYNTHETIC_STATUS_DATE_BASE
from app.metrics.dashboard.parser_backed_provider import ParserBackedMetricsProvider

# Distinct 32-char lowercase-hex file_ids spanning all three mock
# scenarios, mirroring tests.test_mock_metrics_for_many.
_FILE_IDS: tuple[str, ...] = (
    "00000000" + "a" * 24,
    "00000001" + "b" * 24,
    "00000002" + "c" * 24,
)


def _files() -> list[tuple[str, str]]:
    return [(fid, f"rev{index}.mpp") for index, fid in enumerate(_FILE_IDS)]


def test_three_files_yield_two_success_pairs() -> None:
    result = MockMetricsProvider().series_comparison_for_many(_files())

    assert isinstance(result, SeriesComparison)
    assert result.pair_count == 2
    assert len(result.pairs) == 2
    assert result.excluded == ()
    assert result.warnings == ()
    assert result.generated_at.tzinfo is not None

    for pair in result.pairs:
        assert pair.error is None
        assert pair.comparator_result is not None
        assert pair.manipulation_summary is not None


def test_pair_anchors_reuse_the_synthetic_status_date_scheme() -> None:
    files = _files()
    result = MockMetricsProvider().series_comparison_for_many(files)

    # Pair i spans files i and i+1; its anchors are exactly the synthetic
    # dates metrics_for_many stamps on those files' snapshots (base + one
    # day per file index), so the two panel kinds agree in the pair view.
    for index, pair in enumerate(result.pairs):
        file_id_a, filename_a = files[index]
        file_id_b, filename_b = files[index + 1]
        assert pair.period_a_file_id == file_id_a
        assert pair.period_a_original_filename == filename_a
        assert pair.period_b_file_id == file_id_b
        assert pair.period_b_original_filename == filename_b
        assert pair.period_a_status_date == _SYNTHETIC_STATUS_DATE_BASE + timedelta(
            days=index
        )
        assert pair.period_b_status_date == _SYNTHETIC_STATUS_DATE_BASE + timedelta(
            days=index + 1
        )
        # Both project finishes present and tz-aware (success pair).
        assert pair.period_a_project_finish is not None
        assert pair.period_a_project_finish.tzinfo is not None
        assert pair.period_b_project_finish is not None
        assert pair.period_b_project_finish.tzinfo is not None


def test_relationship_receipts_cover_all_three_presence_members() -> None:
    result = MockMetricsProvider().series_comparison_for_many(_files())

    for pair in result.pairs:
        comparator = pair.comparator_result
        assert comparator is not None
        deleted, added, matched = comparator.relationship_deltas

        assert deleted.presence is RelationshipPresence.DELETED_FROM_A
        assert (deleted.predecessor_unique_id, deleted.successor_unique_id) == (
            106,
            135,
        )
        assert deleted.field_deltas == ()

        assert added.presence is RelationshipPresence.ADDED_IN_B
        assert (added.predecessor_unique_id, added.successor_unique_id) == (131, 142)
        assert added.field_deltas == ()

        assert matched.presence is RelationshipPresence.MATCHED
        assert (matched.predecessor_unique_id, matched.successor_unique_id) == (48, 56)
        (lag_delta,) = matched.field_deltas
        assert lag_delta.field_name == "lag_minutes"
        assert lag_delta.period_a_value == 0
        assert lag_delta.period_b_value == 480
        assert lag_delta.delta_type is DeltaType.VALUE_CHANGE


def test_task_receipts_carry_slack_erosion_and_finish_slip() -> None:
    result = MockMetricsProvider().series_comparison_for_many(_files())

    for pair in result.pairs:
        comparator = pair.comparator_result
        assert comparator is not None
        slack_task, finish_task = comparator.task_deltas

        assert slack_task.presence is TaskPresence.MATCHED
        assert slack_task.period_a_name == "Mock Task 12"
        assert slack_task.period_b_name == "Mock Task 12"
        assert slack_task.is_legitimate_actual is False
        (slack_delta,) = slack_task.field_deltas
        assert slack_delta.field_name == "total_slack_minutes"
        assert slack_delta.period_a_value == 4800
        assert slack_delta.period_b_value == 0
        assert slack_delta.delta_type is DeltaType.VALUE_CHANGE

        assert finish_task.presence is TaskPresence.MATCHED
        assert finish_task.period_a_name == "Mock Task 19"
        assert finish_task.period_b_name == "Mock Task 19"
        assert finish_task.is_legitimate_actual is False
        (finish_delta,) = finish_task.field_deltas
        assert finish_delta.field_name == "finish"
        assert finish_delta.delta_type is DeltaType.VALUE_CHANGE
        # Two tz-aware datetimes — locally coherent with the pair's own
        # project finishes.
        assert finish_delta.period_a_value.tzinfo is not None
        assert finish_delta.period_b_value.tzinfo is not None
        assert finish_delta.period_a_value == pair.period_a_project_finish
        assert finish_delta.period_b_value == pair.period_b_project_finish

        # Structural sets stay empty; the two matched tasks above are the
        # full intersection.
        assert comparator.added_task_uids == frozenset()
        assert comparator.deleted_task_uids == frozenset()
        assert comparator.matched_task_count == 2
        # The comparator's window copies are the pair's anchors.
        assert comparator.period_a_status_date == pair.period_a_status_date
        assert comparator.period_b_status_date == pair.period_b_status_date


def test_manipulation_summary_is_all_zero() -> None:
    result = MockMetricsProvider().series_comparison_for_many(_files())

    for pair in result.pairs:
        summary = pair.manipulation_summary
        assert summary is not None
        assert summary.total_score == 0
        assert summary.uid_count_high == 0
        assert summary.uid_count_medium == 0
        assert summary.uid_count_low == 0
        assert summary.uid_count_joined_primary == 0
        assert summary.uid_count_eroding_toward_primary == 0
        assert summary.uid_count_stable == 0
        assert summary.uid_count_recovering == 0
        assert summary.per_uid_results == ()


def test_fewer_than_two_files_yield_zero_pairs() -> None:
    provider = MockMetricsProvider()

    empty = provider.series_comparison_for_many([])
    assert empty.pairs == ()
    assert empty.pair_count == 0

    single = provider.series_comparison_for_many([(_FILE_IDS[0], "only.mpp")])
    assert single.pairs == ()
    assert single.pair_count == 0


def test_deterministic_across_two_calls_modulo_generated_at() -> None:
    provider = MockMetricsProvider()

    first = provider.series_comparison_for_many(_files())
    second = provider.series_comparison_for_many(_files())

    assert first.pairs == second.pairs
    assert first.excluded == second.excluded
    assert first.warnings == second.warnings
    assert first.pair_count == second.pair_count


def test_both_providers_expose_series_comparison_for_many() -> None:
    """The MetricsProvider Protocol now requires ``series_comparison_for_many``."""
    assert hasattr(MockMetricsProvider, "series_comparison_for_many")
    assert hasattr(ParserBackedMetricsProvider, "series_comparison_for_many")
    assert callable(MockMetricsProvider.series_comparison_for_many)
    assert callable(ParserBackedMetricsProvider.series_comparison_for_many)
    # Both still satisfy the runtime-checkable Protocol surface, which now
    # includes series_comparison_for_many alongside is_available /
    # metrics_for / metrics_for_many.
    assert isinstance(MockMetricsProvider(), MetricsProvider)
    assert isinstance(ParserBackedMetricsProvider(), MetricsProvider)
