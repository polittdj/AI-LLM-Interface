"""Tests for the series view's per-pair comparator drill-down panels.

Mirrors :mod:`tests/test_dashboard_series_view.py` fixtures: monkeypatch
the ``UPLOAD_ROOT`` to ``tmp_path`` and ``MAX_UPLOAD_BYTES`` to a modest
value so each test runs isolated.

The mock-backed E2E path works because PR #86 added
``MockMetricsProvider.series_comparison_for_many``; the failure-pair,
nonzero-summary, and boundary-gap paths — which the mock can never emit
— are driven through a stub provider whose ``metrics_for_many`` and
``series_comparison_for_many`` return hand-built fixtures. Receipt
strings are asserted on the HTML-unescaped body because Jinja
autoescaping renders ``->`` as ``-&gt;``.
"""

from __future__ import annotations

import html
import pathlib
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from io import BytesIO

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Config
from app.contracts.dashboard_series import DashboardSeries, ScheduleSnapshot
from app.contracts.manipulation_scoring import (
    ManipulationScoringResult,
    ManipulationScoringSummary,
    SeverityTier,
    SlackState,
)
from app.contracts.series_comparison import (
    ExcludedSnapshot,
    SeriesComparison,
    SnapshotPairAnalysis,
)
from app.engine.delta import ComparatorResult
from app.metrics.dashboard.mock_provider import MockMetricsProvider

# Every test here needs the legacy schedule pages, which a stock launch no
# longer registers (operator ruling 2026-12-22). The marker has
# tests/conftest.py switch them on for each ``create_app()`` below.
pytestmark = pytest.mark.legacy_dashboard


@pytest.fixture()
def upload_app(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Flask:
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(Config, "MAX_UPLOAD_BYTES", 7 * 1024 * 1024)
    return create_app()


@pytest.fixture()
def upload_client(upload_app: Flask) -> Iterator[FlaskClient]:
    with upload_app.test_client() as test_client:
        yield test_client


def _post_file(
    client: FlaskClient,
    *,
    filename: str = "schedule.mpp",
    content: bytes = b"hello world",
):  # noqa: ANN202
    return client.post(
        "/upload",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


_FILE_ID_A = "a" * 32
_FILE_ID_B = "b" * 32
_FILE_ID_C = "c" * 32

_STATUS_A = datetime(2024, 1, 1, tzinfo=UTC)
_STATUS_B = datetime(2024, 2, 1, tzinfo=UTC)
_STATUS_C = datetime(2024, 3, 1, tzinfo=UTC)

_GENERATED_AT = datetime(2024, 6, 1, 12, 0, tzinfo=UTC)

_ZERO_STATE_LINE = "No constraint-driven manipulation signals in this window."
_GAP_NOTE = "No comparative window between these snapshots."


class _StubPairProvider:
    """Minimal provider returning fixed series + comparison fixtures.

    The series route calls ``metrics_for_many`` and (with two or more
    session files) ``series_comparison_for_many``; ``metrics_for`` is
    present for shape parity but never exercised here.
    """

    def __init__(
        self,
        series: DashboardSeries,
        comparison: SeriesComparison,
    ) -> None:
        self._series = series
        self._comparison = comparison

    def is_available(self) -> bool:
        return False

    def metrics_for(self, *, file_id: str, original_filename: str):  # noqa: ANN201
        raise NotImplementedError

    def metrics_for_many(
        self, files: Sequence[tuple[str, str]]
    ) -> DashboardSeries:
        return self._series

    def series_comparison_for_many(
        self, files: Sequence[tuple[str, str]]
    ) -> SeriesComparison:
        return self._comparison


def _success_snapshot(
    file_id: str, filename: str, status_date: datetime
) -> ScheduleSnapshot:
    return ScheduleSnapshot(
        file_id=file_id,
        original_filename=filename,
        status_date=status_date,
        metrics=MockMetricsProvider().metrics_for(
            file_id=file_id, original_filename=filename
        ),
        error=None,
    )


def _failure_snapshot(
    file_id: str, filename: str, status_date: datetime
) -> ScheduleSnapshot:
    return ScheduleSnapshot(
        file_id=file_id,
        original_filename=filename,
        status_date=status_date,
        metrics=None,
        error="The schedule could not be parsed or analysed (ValueError).",
    )


def _series(*snapshots: ScheduleSnapshot) -> DashboardSeries:
    return DashboardSeries(
        snapshots=snapshots,
        generated_at=_GENERATED_AT,
        file_count=len(snapshots),
        warnings=(),
    )


def _empty_comparator(
    status_a: datetime, status_b: datetime
) -> ComparatorResult:
    return ComparatorResult(
        period_a_status_date=status_a,
        period_b_status_date=status_b,
        task_deltas=(),
        relationship_deltas=(),
        added_task_uids=frozenset(),
        deleted_task_uids=frozenset(),
        matched_task_count=0,
    )


def _zero_summary() -> ManipulationScoringSummary:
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


def _nonzero_summary() -> ManipulationScoringSummary:
    """Valid nonzero summary: one HIGH joined-primary, one LOW recovering."""
    high = ManipulationScoringResult(
        unique_id=77,
        name="Stub Constraint Task 77",
        score=10,
        severity_tier=SeverityTier.HIGH,
        slack_state=SlackState.JOINED_PRIMARY,
        rationale="Constraint-driven predecessor joined the primary path.",
    )
    low = ManipulationScoringResult(
        unique_id=81,
        name="Stub Constraint Task 81",
        score=2,
        severity_tier=SeverityTier.LOW,
        slack_state=SlackState.RECOVERING,
        rationale="Constraint-driven slack recovered in Period B.",
    )
    return ManipulationScoringSummary(
        total_score=12,
        uid_count_high=1,
        uid_count_medium=0,
        uid_count_low=1,
        uid_count_joined_primary=1,
        uid_count_eroding_toward_primary=0,
        uid_count_stable=0,
        uid_count_recovering=1,
        per_uid_results=(high, low),
    )


def _comparison(
    pairs: tuple[SnapshotPairAnalysis, ...],
    *,
    excluded: tuple[ExcludedSnapshot, ...] = (),
    warnings: tuple[str, ...] = (),
) -> SeriesComparison:
    return SeriesComparison(
        pairs=pairs,
        excluded=excluded,
        generated_at=_GENERATED_AT,
        pair_count=len(pairs),
        warnings=warnings,
    )


def _install_stub(
    monkeypatch: pytest.MonkeyPatch,
    series: DashboardSeries,
    comparison: SeriesComparison,
) -> None:
    stub = _StubPairProvider(series, comparison)
    monkeypatch.setattr(
        "app.web.dashboard_series_view.get_active_provider",
        lambda: stub,
    )


# ----------------------------------------------------------------------
# E2E (mock-backed): 3 uploads -> 2 pair panels with the PR #86 receipts
# ----------------------------------------------------------------------


def test_series_renders_pair_panels_with_planted_receipts(
    upload_client: FlaskClient,
) -> None:
    for filename in ("alpha.mpp", "beta.mpp", "gamma.mpp"):
        assert _post_file(upload_client, filename=filename).status_code == 201

    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    unescaped = html.unescape(body)

    # 3 files -> 2 success pair panels, one per boundary, no gap notes.
    assert body.count('class="series-pair"') == 2
    assert body.count("Comparative window:") == 2
    assert "pair-gap-note" not in body

    # Planted PR #86 comparator receipts (mock provider fixture).
    assert "106 -> 135" in unescaped
    assert "Deleted from Period A (1)" in body
    assert "131 -> 142" in unescaped
    assert "Added in Period B (1)" in body
    assert "48 -> 56" in unescaped
    assert "lag_minutes: 0 min -> 480 min" in unescaped
    assert "total_slack_minutes: 4800 min -> 0 min" in unescaped

    # Task rollup: 2 matched, 0 added, 0 deleted, per-field counts.
    assert "Matched tasks: 2" in body
    assert "Added tasks: 0" in body
    assert "Deleted tasks: 0" in body
    assert "finish: 1 change" in body
    assert "total_slack_minutes: 1 change" in body

    # Finish slip: mock anchors differ by 1 day plus the 7-day synthetic
    # slip — signed and labeled in calendar days.
    assert "+8 calendar days" in body

    # The all-zero manipulation summary renders the explicit zero-state
    # line, never an empty table.
    assert body.count(_ZERO_STATE_LINE) == 2
    assert "Total score: 0 of 100" in body
    assert "pair-manipulation-table" not in body


# ----------------------------------------------------------------------
# Stub provider: failure pair, warnings, nonzero manipulation summary
# ----------------------------------------------------------------------


def test_failure_pair_renders_error_card(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _post_file(upload_client, filename="rev1.mpp").status_code == 201
    assert _post_file(upload_client, filename="rev2.mpp").status_code == 201

    failure_pair = SnapshotPairAnalysis(
        period_a_file_id=_FILE_ID_A,
        period_a_original_filename="rev1.mpp",
        period_b_file_id=_FILE_ID_B,
        period_b_original_filename="rev2.mpp",
        period_a_status_date=_STATUS_A,
        period_b_status_date=_STATUS_B,
        period_a_project_finish=None,
        period_b_project_finish=None,
        comparator_result=None,
        manipulation_summary=None,
        error="comparator failed: KeyError",
    )
    _install_stub(
        monkeypatch,
        _series(
            _success_snapshot(_FILE_ID_A, "rev1.mpp", _STATUS_A),
            _success_snapshot(_FILE_ID_B, "rev2.mpp", _STATUS_B),
        ),
        _comparison(
            (failure_pair,),
            warnings=("Only two dated snapshots; the series has one window.",),
        ),
    )

    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)

    # The failure pair renders an error card at its boundary — distinct
    # from the per-snapshot error card class.
    assert 'class="series-pair series-pair--error"' in body
    assert "Pair analysis failed" in body
    assert "comparator failed: KeyError" in body
    assert 'class="snapshot-error"' not in body
    assert "pair-gap-note" not in body

    # No success-panel sections render on a failure pair.
    assert "pair-manipulation" not in body
    assert "Relationship changes" not in body

    # Series-level pair warnings render above the snapshot loop.
    assert 'class="pair-series-warnings"' in body
    assert "Only two dated snapshots; the series has one window." in body


def test_nonzero_manipulation_summary_renders_table_rows(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _post_file(upload_client, filename="rev1.mpp").status_code == 201
    assert _post_file(upload_client, filename="rev2.mpp").status_code == 201

    success_pair = SnapshotPairAnalysis(
        period_a_file_id=_FILE_ID_A,
        period_a_original_filename="rev1.mpp",
        period_b_file_id=_FILE_ID_B,
        period_b_original_filename="rev2.mpp",
        period_a_status_date=_STATUS_A,
        period_b_status_date=_STATUS_B,
        period_a_project_finish=None,
        period_b_project_finish=None,
        comparator_result=_empty_comparator(_STATUS_A, _STATUS_B),
        manipulation_summary=_nonzero_summary(),
        error=None,
    )
    _install_stub(
        monkeypatch,
        _series(
            _success_snapshot(_FILE_ID_A, "rev1.mpp", _STATUS_A),
            _success_snapshot(_FILE_ID_B, "rev2.mpp", _STATUS_B),
        ),
        _comparison((success_pair,)),
    )

    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)

    # Nonzero summary: score, count pairs, and one table row per record.
    assert "Total score: 12 of 100" in body
    assert "High: 1" in body
    assert "Low: 1" in body
    assert "Joined primary: 1" in body
    assert "Recovering: 1" in body
    assert 'class="pair-manipulation-table"' in body
    assert "Stub Constraint Task 77" in body
    assert "<td>high</td>" in body
    assert "<td>joined_primary</td>" in body
    assert "<td>10</td>" in body
    assert "Stub Constraint Task 81" in body
    assert "<td>low</td>" in body
    assert "<td>recovering</td>" in body
    assert _ZERO_STATE_LINE not in body

    # None finishes render the unavailable marker, never an exception
    # or an invented number.
    assert "Finish slip: not available" in body

    # Empty comparator receipts render the explicit empty notes.
    assert "No relationship changes in this window." in body
    assert "No task field changes in this window." in body


# ----------------------------------------------------------------------
# Boundary alignment: pair panels are file-id keyed, never index keyed
# ----------------------------------------------------------------------


def test_unpaired_middle_snapshot_renders_gap_notes_at_both_boundaries(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A middle snapshot omitted from pairing leaves two gap notes.

    The stub's only pair spans (first, last) — as when the middle file's
    parse failure drops it from pairing. An index-keyed renderer would
    wrongly attach that pair to the first boundary; boundary keying must
    instead render the muted gap note at BOTH boundaries and attach no
    pair panel anywhere.
    """
    for filename in ("first.mpp", "middle.mpp", "last.mpp"):
        assert _post_file(upload_client, filename=filename).status_code == 201

    spanning_pair = SnapshotPairAnalysis(
        period_a_file_id=_FILE_ID_A,
        period_a_original_filename="first.mpp",
        period_b_file_id=_FILE_ID_C,
        period_b_original_filename="last.mpp",
        period_a_status_date=_STATUS_A,
        period_b_status_date=_STATUS_C,
        period_a_project_finish=None,
        period_b_project_finish=None,
        comparator_result=_empty_comparator(_STATUS_A, _STATUS_C),
        manipulation_summary=_zero_summary(),
        error=None,
    )
    _install_stub(
        monkeypatch,
        _series(
            _success_snapshot(_FILE_ID_A, "first.mpp", _STATUS_A),
            _failure_snapshot(_FILE_ID_B, "middle.mpp", _STATUS_B),
            _success_snapshot(_FILE_ID_C, "last.mpp", _STATUS_C),
        ),
        _comparison(
            (spanning_pair,),
            excluded=(
                ExcludedSnapshot(
                    file_id=_FILE_ID_B,
                    original_filename="middle.mpp",
                    reason="parse failed: ValueError",
                ),
            ),
        ),
    )

    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)

    # Neither boundary matches the (first|last) pair: two gap notes,
    # zero pair panels — the spanning pair never attaches to a wrong gap.
    assert body.count(_GAP_NOTE) == 2
    assert 'class="series-pair"' not in body
    assert 'class="series-pair series-pair--error"' not in body

    # HTML ordering: snapshot panel, gap note, snapshot panel, gap note,
    # snapshot panel.
    position_first = body.index('series-snapshot-filename">first.mpp')
    position_middle = body.index('series-snapshot-filename">middle.mpp')
    position_last = body.index('series-snapshot-filename">last.mpp')
    gap_one = body.index(_GAP_NOTE)
    gap_two = body.index(_GAP_NOTE, gap_one + 1)
    assert position_first < gap_one < position_middle < gap_two < position_last

    # The excluded snapshot is reported above the snapshot loop.
    assert 'class="pair-series-excluded"' in body
    assert "Excluded from pairing: middle.mpp" in body
    assert "parse failed: ValueError" in body


# ----------------------------------------------------------------------
# Single-file / empty sessions: no pair section, no errors
# ----------------------------------------------------------------------


def test_single_file_session_renders_without_pair_section(
    upload_client: FlaskClient,
) -> None:
    assert _post_file(upload_client, filename="solo.mpp").status_code == 201
    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "solo.mpp" in body
    assert "series-pair" not in body
    assert "pair-gap-note" not in body
    assert "pair-series-warnings" not in body
    assert "pair-series-excluded" not in body


def test_empty_session_renders_without_pair_section(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/series")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "No files to analyze yet" in body
    assert "series-pair" not in body
    assert "pair-gap-note" not in body
