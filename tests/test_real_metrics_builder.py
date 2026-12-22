"""Unit tests for ``app.metrics.dashboard.real_metrics_builder``.

Pure core: a synthetic :class:`Schedule` is fed through
:func:`compute_cpm` and then :func:`build_dashboard_metrics`. No
``parse_mpp`` / COM (``cui-compliance-constraints §2e``); the synthetic
Schedule builder is adapted from ``tests/test_metrics_real_provider.py``
(the CPMResult half of that fixture is dropped here — we run the real
engine instead so the builder is exercised end-to-end).
"""

from __future__ import annotations

import dataclasses

import pytest

from app.contracts.dashboard_metrics import (
    DashboardMetrics,
    HealthTier,
    MetricCategory,
    MetricSeverity,
)
from app.engine.cpm import compute_cpm
from app.metrics.base import Severity
from app.metrics.dashboard.real_metrics_builder import build_dashboard_metrics
from app.metrics.dashboard.real_provider import RealMetricsProvider
from app.models.calendar import Calendar
from app.models.relation import Relation
from app.models.schedule import Schedule
from app.models.task import Task

_FILE_ID = "0123456789abcdef0123456789abcdef"
_FILENAME = "synthetic_fixture.mpp"

# The three derived mock cards that are explicitly out of scope this round.
_OUT_OF_SCOPE_SLUGS = (
    "critical_path_length",
    "average_total_float",
    "constraint_driven_successors",
)


def _make_schedule() -> Schedule:
    """Compact synthetic Schedule (reused from test_metrics_real_provider).

    Chain: Start -> T1 -> T2 -> T3 -> Finish, all FS, zero lag. Rich enough
    that every DCMA ``run_*`` returns a finding without raising once a real
    CPMResult is supplied by :func:`compute_cpm`.
    """
    tasks = [
        Task(
            unique_id=100,
            task_id=100,
            name="Start",
            duration_minutes=0,
            is_milestone=True,
        ),
        Task(unique_id=1, task_id=1, name="T1", duration_minutes=480),
        Task(unique_id=2, task_id=2, name="T2", duration_minutes=480),
        Task(unique_id=3, task_id=3, name="T3", duration_minutes=480),
        Task(
            unique_id=200,
            task_id=200,
            name="Finish",
            duration_minutes=0,
            is_milestone=True,
        ),
    ]
    relations = [
        Relation(predecessor_unique_id=100, successor_unique_id=1),
        Relation(predecessor_unique_id=1, successor_unique_id=2),
        Relation(predecessor_unique_id=2, successor_unique_id=3),
        Relation(predecessor_unique_id=3, successor_unique_id=200),
    ]
    return Schedule(
        project_calendar_hours_per_day=8.0,
        name="real_metrics_builder_fixture",
        tasks=tasks,
        relations=relations,
        calendars=[Calendar(name="Standard")],
    )


def _build() -> DashboardMetrics:
    """synthetic Schedule -> compute_cpm() -> build_dashboard_metrics()."""
    schedule = _make_schedule()
    cpm = compute_cpm(schedule)
    return build_dashboard_metrics(
        file_id=_FILE_ID,
        original_filename=_FILENAME,
        schedule=schedule,
        cpm_result=cpm,
    )


def test_returns_valid_parser_backed_dashboard_metrics() -> None:
    """Pydantic construction succeeds; the payload is parser-backed."""
    metrics = _build()
    assert isinstance(metrics, DashboardMetrics)
    assert metrics.parser_available is True
    assert metrics.mock_scenario is None
    # generated_at is tz-aware UTC (the contract validator enforces aware).
    assert metrics.generated_at.tzinfo is not None
    assert metrics.executive_summary  # non-empty


def test_exactly_14_cards_each_well_formed() -> None:
    """14 cards; every severity is a MetricSeverity; every display non-empty."""
    metrics = _build()
    assert len(metrics.cards) == 14
    for card in metrics.cards:
        assert isinstance(card.severity, MetricSeverity)
        assert isinstance(card.value_display, str)
        assert card.value_display  # non-empty


def test_cards_are_the_14_dcma_cards_only() -> None:
    """Exactly the 14 DCMA cards; the 3 derived cards stay out of scope."""
    metrics = _build()
    slugs = [card.slug for card in metrics.cards]
    assert len(slugs) == 14
    assert len(set(slugs)) == 14  # all unique
    assert all(card.category is MetricCategory.DCMA_14_POINT for card in metrics.cards)
    for excluded in _OUT_OF_SCOPE_SLUGS:
        assert excluded not in slugs


def test_health_tier_consistent_with_score() -> None:
    """tier matches the score band rules (the same rule the contract checks)."""
    health = _build().health
    if health.score >= 80:
        expected = HealthTier.HEALTHY
    elif health.score >= 50:
        expected = HealthTier.AT_RISK
    else:
        expected = HealthTier.CRITICAL
    assert health.tier == expected


def test_sparklines_are_empty() -> None:
    """No status history from a single parse -> empty (and it must validate)."""
    assert _build().sparklines == ()


def test_file_id_and_filename_round_trip() -> None:
    """Identity fields pass through untouched."""
    metrics = _build()
    assert metrics.file_id == _FILE_ID
    assert metrics.original_filename == _FILENAME


def test_error_severity_maps_to_metric_severity_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Severity.ERROR MetricResult becomes a MetricSeverity.ERROR card.

    The builder always passes a real CPMResult, so no metric raises in the
    normal path. To exercise the ERROR bridge we patch the provider to
    surface DCMA-1 as a Severity.ERROR result (computed_value=None, the
    shape RealMetricsProvider stamps on a surfaced MetricError) and confirm
    the corresponding card bridges to MetricSeverity.ERROR and still renders.
    """
    schedule = _make_schedule()
    cpm = compute_cpm(schedule)
    real = RealMetricsProvider().provide(schedule, cpm)
    forced = dict(real)
    forced["DCMA-1"] = dataclasses.replace(
        real["DCMA-1"], severity=Severity.ERROR, computed_value=None
    )

    def _fake_provide(self, schedule, cpm_result, options=None):  # type: ignore[no-untyped-def]
        return forced

    monkeypatch.setattr(RealMetricsProvider, "provide", _fake_provide)

    metrics = build_dashboard_metrics(
        file_id=_FILE_ID,
        original_filename=_FILENAME,
        schedule=schedule,
        cpm_result=cpm,
    )
    logic_card = next(c for c in metrics.cards if c.slug == "dcma_logic")
    assert logic_card.severity is MetricSeverity.ERROR
    assert logic_card.value_display  # non-empty fallback ("n/a")


def test_logic_density_is_the_share_that_is_tied_and_not_the_share_that_is_not() -> None:
    """It showed the percent *missing* logic beside "Pass: ≥ 95%"."""
    schedule = _make_schedule()
    loose = schedule.model_copy(update={"relations": schedule.relations[:-1]})
    for case in (schedule, loose):
        cpm = compute_cpm(case)
        missing = RealMetricsProvider().provide(case, cpm)["DCMA-1"].computed_value
        assert missing is not None
        metrics = build_dashboard_metrics(
            file_id=_FILE_ID, original_filename=_FILENAME, schedule=case, cpm_result=cpm
        )
        card = next(c for c in metrics.cards if c.slug == "dcma_logic")
        assert card.value_display == f"{100 - missing:.1f}%"
        assert (card.severity is MetricSeverity.PASS) is (card.value >= 95.0)
    assert missing > 0, "the second case has nothing missing, so it proves nothing"
