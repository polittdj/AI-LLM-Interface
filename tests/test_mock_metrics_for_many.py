"""Unit tests for ``MockMetricsProvider.metrics_for_many`` + Protocol parity.

The mock provider wraps its synthetic single-file metrics in one
status-date-ordered :class:`DashboardSeries`, mirroring the real
provider's surface so a multi-file view can call either provider without
knowing which is active. These tests assert the series shape, the
synthetic-but-orderable status dates, the per-file metrics mapping, and
that BOTH providers expose ``metrics_for_many`` (the MetricsProvider
Protocol now requires it).
"""

from __future__ import annotations

from datetime import timedelta

from app.contracts.dashboard_series import DashboardSeries
from app.metrics.dashboard import MetricsProvider, MockMetricsProvider
from app.metrics.dashboard.mock_provider import _SYNTHETIC_STATUS_DATE_BASE
from app.metrics.dashboard.parser_backed_provider import ParserBackedMetricsProvider

# Distinct 32-char lowercase-hex file_ids that fan across all three mock
# scenarios (scenario = int(file_id[:8], 16) % 3: 0 -> healthy,
# 1 -> borderline, 2 -> manipulation), so the series mixes scenarios.
_FILE_IDS: tuple[str, ...] = (
    "00000000" + "a" * 24,
    "00000001" + "b" * 24,
    "00000002" + "c" * 24,
    "00000003" + "d" * 24,
)


def _files() -> list[tuple[str, str]]:
    return [(fid, f"rev{index}.mpp") for index, fid in enumerate(_FILE_IDS)]


def test_metrics_for_many_returns_dashboard_series() -> None:
    series = MockMetricsProvider().metrics_for_many(_files())

    assert isinstance(series, DashboardSeries)
    assert series.file_count == len(_FILE_IDS)
    assert len(series.snapshots) == len(_FILE_IDS)
    assert series.warnings == ()
    assert series.generated_at.tzinfo is not None


def test_metrics_for_many_orders_by_synthetic_status_date() -> None:
    series = MockMetricsProvider().metrics_for_many(_files())

    # Each snapshot is dated base + timedelta(days=index): strictly
    # increasing in file order, so the snapshots stay in supplied order
    # and the DashboardSeries non-decreasing-status_date invariant holds.
    for index, snapshot in enumerate(series.snapshots):
        assert snapshot.status_date == _SYNTHETIC_STATUS_DATE_BASE + timedelta(
            days=index
        )
    dates = [snapshot.status_date for snapshot in series.snapshots]
    assert dates == sorted(dates)
    assert len(set(dates)) == len(dates)  # distinct per file


def test_metrics_for_many_maps_each_files_metrics() -> None:
    provider = MockMetricsProvider()
    files = _files()

    series = provider.metrics_for_many(files)

    for (file_id, original_filename), snapshot in zip(
        files, series.snapshots, strict=True
    ):
        assert snapshot.error is None
        assert snapshot.metrics is not None
        assert snapshot.file_id == file_id
        assert snapshot.original_filename == original_filename
        # The snapshot carries exactly what metrics_for builds for this
        # file: same scenario, file_id, and display filename. (generated_at
        # is realtime, so the per-field equality below avoids it.)
        expected = provider.metrics_for(
            file_id=file_id, original_filename=original_filename
        )
        assert snapshot.metrics.file_id == file_id
        assert snapshot.metrics.original_filename == original_filename
        assert snapshot.metrics.mock_scenario == expected.mock_scenario
        assert snapshot.metrics.cards == expected.cards


def test_metrics_for_many_all_errors_none() -> None:
    series = MockMetricsProvider().metrics_for_many(_files())

    assert all(snapshot.error is None for snapshot in series.snapshots)
    assert all(snapshot.metrics is not None for snapshot in series.snapshots)


def test_metrics_for_many_empty_is_valid_empty_series() -> None:
    series = MockMetricsProvider().metrics_for_many([])

    assert series.file_count == 0
    assert series.snapshots == ()
    assert series.warnings == ()
    assert series.generated_at.tzinfo is not None


def test_both_providers_expose_metrics_for_many() -> None:
    """The MetricsProvider Protocol now requires ``metrics_for_many``."""
    assert hasattr(MockMetricsProvider, "metrics_for_many")
    assert hasattr(ParserBackedMetricsProvider, "metrics_for_many")
    assert callable(MockMetricsProvider.metrics_for_many)
    assert callable(ParserBackedMetricsProvider.metrics_for_many)
    # Both still satisfy the runtime-checkable Protocol surface, which now
    # includes metrics_for_many alongside is_available / metrics_for.
    assert isinstance(MockMetricsProvider(), MetricsProvider)
    assert isinstance(ParserBackedMetricsProvider(), MetricsProvider)
