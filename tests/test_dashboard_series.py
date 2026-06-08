"""Unit tests for ``app.contracts.dashboard_series`` validators.

Pure contract tests — no Flask, no COM, no parser. A real
:class:`DashboardMetrics` is built once via :func:`build_dashboard_metrics`
over the synthetic :class:`Schedule` reused from
:mod:`tests.test_metrics_real_provider`; everything else exercises the
frozen contract's validators directly.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.contracts.dashboard_metrics import DashboardMetrics
from app.contracts.dashboard_series import DashboardSeries, ScheduleSnapshot
from app.metrics.dashboard.real_metrics_builder import build_dashboard_metrics
from tests.test_metrics_real_provider import _make_schedule_and_cpm

_TZ_NOW = datetime(2024, 6, 1, tzinfo=UTC)
_FILE_ID = "0" * 32


def _real_metrics(
    *, file_id: str = _FILE_ID, original_filename: str = "schedule.mpp"
) -> DashboardMetrics:
    """Build a fully-valid DashboardMetrics from the synthetic fixture."""
    schedule, cpm = _make_schedule_and_cpm()
    return build_dashboard_metrics(
        file_id=file_id,
        original_filename=original_filename,
        schedule=schedule,
        cpm_result=cpm,
    )


def _failure_snapshot(status_date: datetime | None) -> ScheduleSnapshot:
    """A valid failure-form snapshot (metrics None + error) at a given date.

    Used to build cheap dated/undated snapshots for the series-level
    ordering tests without standing up a full DashboardMetrics.
    """
    return ScheduleSnapshot(
        file_id=_FILE_ID,
        original_filename="x.mpp",
        status_date=status_date,
        metrics=None,
        error="boom",
        ordering_warning=None if status_date is not None else "ordered last",
    )


# --- ScheduleSnapshot: metrics <=> error invariant --------------------


def test_snapshot_success_and_failure_forms_are_valid() -> None:
    """Both valid forms construct: metrics-only, and error-only."""
    ok = ScheduleSnapshot(
        file_id=_FILE_ID,
        original_filename="x.mpp",
        status_date=_TZ_NOW,
        metrics=_real_metrics(),
        error=None,
    )
    assert ok.metrics is not None
    assert ok.error is None

    bad = ScheduleSnapshot(
        file_id=_FILE_ID,
        original_filename="x.mpp",
        status_date=None,
        metrics=None,
        error="parse failed",
    )
    assert bad.metrics is None
    assert bad.error == "parse failed"


def test_snapshot_naive_status_date_rejected() -> None:
    """status_date must be tz-aware when present (mirrors Schedule G9).

    Keeps every dated snapshot mutually comparable so the series sort and
    ordering validator can never hit a naive-vs-aware TypeError.
    """
    with pytest.raises(ValidationError):
        ScheduleSnapshot(
            file_id=_FILE_ID,
            original_filename="x.mpp",
            status_date=datetime(2024, 1, 1),  # naive
            metrics=None,
            error="boom",
        )


def test_snapshot_missing_metrics_without_error_rejected() -> None:
    """metrics is None but no error -> violates metrics <=> error."""
    with pytest.raises(ValidationError):
        ScheduleSnapshot(
            file_id=_FILE_ID,
            original_filename="x.mpp",
            status_date=None,
            metrics=None,
            error=None,
        )


def test_snapshot_error_with_metrics_rejected() -> None:
    """metrics set AND error set -> violates metrics <=> error."""
    with pytest.raises(ValidationError):
        ScheduleSnapshot(
            file_id=_FILE_ID,
            original_filename="schedule.mpp",
            status_date=_TZ_NOW,
            metrics=_real_metrics(),
            error="should not coexist with metrics",
        )


# --- DashboardSeries: count / tz / ordering invariants ----------------


def test_valid_series_constructs() -> None:
    """A correctly-ordered series with matching count is accepted."""
    series = DashboardSeries(
        snapshots=(
            _failure_snapshot(datetime(2024, 1, 1, tzinfo=UTC)),
            _failure_snapshot(datetime(2024, 2, 1, tzinfo=UTC)),
            _failure_snapshot(None),
        ),
        generated_at=_TZ_NOW,
        file_count=3,
        warnings=("note",),
    )
    assert series.file_count == 3
    assert series.snapshots[-1].status_date is None


def test_file_count_mismatch_rejected() -> None:
    """file_count must equal len(snapshots)."""
    with pytest.raises(ValidationError):
        DashboardSeries(
            snapshots=(_failure_snapshot(None),),
            generated_at=_TZ_NOW,
            file_count=5,
            warnings=(),
        )


def test_naive_generated_at_rejected() -> None:
    """generated_at must be timezone-aware."""
    with pytest.raises(ValidationError):
        DashboardSeries(
            snapshots=(_failure_snapshot(None),),
            generated_at=datetime(2024, 6, 1),  # naive
            file_count=1,
            warnings=(),
        )


def test_decreasing_status_date_rejected() -> None:
    """Dated snapshots must be non-decreasing by status_date."""
    later = _failure_snapshot(datetime(2024, 2, 1, tzinfo=UTC))
    earlier = _failure_snapshot(datetime(2024, 1, 1, tzinfo=UTC))
    with pytest.raises(ValidationError):
        DashboardSeries(
            snapshots=(later, earlier),
            generated_at=_TZ_NOW,
            file_count=2,
            warnings=(),
        )


def test_undated_before_dated_rejected() -> None:
    """An undated snapshot may not precede a dated one."""
    undated = _failure_snapshot(None)
    dated = _failure_snapshot(datetime(2024, 1, 1, tzinfo=UTC))
    with pytest.raises(ValidationError):
        DashboardSeries(
            snapshots=(undated, dated),
            generated_at=_TZ_NOW,
            file_count=2,
            warnings=(),
        )
