"""Behavioral tests for :class:`MockMetricsProvider`.

The mock provider returns one of three deterministic scenarios per
file_id-derived hash. These tests assert the deterministic mapping,
the per-scenario score-and-tier rollups, and the parity-grade card /
sparkline structure required for parity with Acumen Fuse / DCMA.
"""

from __future__ import annotations

import pytest

from app.contracts.dashboard_metrics import (
    DashboardMetrics,
    HealthTier,
    MetricSeverity,
)
from app.metrics.dashboard import MetricsProvider, MockMetricsProvider
from app.metrics.dashboard.mock_provider import (
    SCENARIO_BORDERLINE,
    SCENARIO_HEALTHY,
    SCENARIO_MANIPULATION,
)

# Hand-picked file_ids that hit each scenario index
_HEALTHY_ID = "00000000" + "a" * 24
_BORDERLINE_ID = "00000001" + "a" * 24
_MANIPULATION_ID = "00000002" + "a" * 24

# DCMA-14 display names that every scenario must surface
_DCMA_14_DISPLAY_NAMES: tuple[str, ...] = (
    "Logic Density",
    "Leads",
    "Lags",
    "Relationship Types",
    "Hard Constraints",
    "High Float",
    "Negative Float",
    "High Duration",
    "Invalid Dates",
    "Resources",
    "Missed Tasks",
    "Critical Path Test",
    "Critical Path Length Index",
    "Baseline Execution Index",
)


@pytest.fixture()
def provider() -> MockMetricsProvider:
    return MockMetricsProvider()


# ----------------------------------------------------------------------
# Protocol conformance + simple gates
# ----------------------------------------------------------------------


def test_provider_implements_metrics_provider_protocol(
    provider: MockMetricsProvider,
) -> None:
    assert isinstance(provider, MetricsProvider)


def test_is_available_returns_false(provider: MockMetricsProvider) -> None:
    assert provider.is_available() is False


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "G" * 32,
        "0" * 31,
        "0" * 33,
        "0123456789ABCDEF0123456789ABCDEF",
    ],
)
def test_metrics_for_rejects_non_hex_file_id(
    provider: MockMetricsProvider, bad_id: str
) -> None:
    with pytest.raises(ValueError):
        provider.metrics_for(file_id=bad_id, original_filename="x.mpp")


def test_metrics_for_rejects_empty_filename(
    provider: MockMetricsProvider,
) -> None:
    with pytest.raises(ValueError):
        provider.metrics_for(file_id=_HEALTHY_ID, original_filename="")


# ----------------------------------------------------------------------
# Scenario selection determinism
# ----------------------------------------------------------------------


def test_scenario_zero_selects_healthy(provider: MockMetricsProvider) -> None:
    metrics = provider.metrics_for(
        file_id=_HEALTHY_ID, original_filename="x.mpp"
    )
    assert metrics.mock_scenario == SCENARIO_HEALTHY


def test_scenario_one_selects_borderline(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_BORDERLINE_ID, original_filename="x.mpp"
    )
    assert metrics.mock_scenario == SCENARIO_BORDERLINE


def test_scenario_two_selects_manipulation(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_MANIPULATION_ID, original_filename="x.mpp"
    )
    assert metrics.mock_scenario == SCENARIO_MANIPULATION


def test_metrics_for_is_deterministic(provider: MockMetricsProvider) -> None:
    a = provider.metrics_for(file_id=_HEALTHY_ID, original_filename="x.mpp")
    b = provider.metrics_for(file_id=_HEALTHY_ID, original_filename="x.mpp")
    # generated_at differs by realtime; everything else is identical
    assert a.mock_scenario == b.mock_scenario
    assert a.health == b.health
    assert a.cards == b.cards
    assert a.sparklines == b.sparklines
    assert a.executive_summary == b.executive_summary


# ----------------------------------------------------------------------
# Per-scenario rollup invariants
# ----------------------------------------------------------------------


def test_healthy_scenario_score_and_tier(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_HEALTHY_ID, original_filename="x.mpp"
    )
    assert metrics.health.tier == HealthTier.HEALTHY
    assert metrics.health.score >= 80


def test_borderline_scenario_score_and_tier(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_BORDERLINE_ID, original_filename="x.mpp"
    )
    assert metrics.health.tier == HealthTier.AT_RISK
    assert 50 <= metrics.health.score <= 79


def test_manipulation_scenario_score_and_tier(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_MANIPULATION_ID, original_filename="x.mpp"
    )
    assert metrics.health.tier == HealthTier.CRITICAL
    assert metrics.health.score < 50


@pytest.mark.parametrize(
    "file_id",
    [_HEALTHY_ID, _BORDERLINE_ID, _MANIPULATION_ID],
)
def test_all_scenarios_produce_dcma_14_cards_by_display_name(
    provider: MockMetricsProvider, file_id: str
) -> None:
    metrics = provider.metrics_for(
        file_id=file_id, original_filename="x.mpp"
    )
    rendered_names = {c.display_name for c in metrics.cards}
    for expected in _DCMA_14_DISPLAY_NAMES:
        assert expected in rendered_names, (
            f"missing DCMA-14 card '{expected}' in scenario "
            f"{metrics.mock_scenario}"
        )


@pytest.mark.parametrize(
    "file_id",
    [_HEALTHY_ID, _BORDERLINE_ID, _MANIPULATION_ID],
)
def test_all_scenarios_have_at_least_four_sparklines(
    provider: MockMetricsProvider, file_id: str
) -> None:
    metrics = provider.metrics_for(
        file_id=file_id, original_filename="x.mpp"
    )
    assert len(metrics.sparklines) >= 4


@pytest.mark.parametrize(
    "file_id",
    [_HEALTHY_ID, _BORDERLINE_ID, _MANIPULATION_ID],
)
def test_parser_available_is_false_on_every_scenario(
    provider: MockMetricsProvider, file_id: str
) -> None:
    metrics = provider.metrics_for(
        file_id=file_id, original_filename="x.mpp"
    )
    assert metrics.parser_available is False
    assert metrics.mock_scenario is not None


@pytest.mark.parametrize(
    "file_id",
    [_HEALTHY_ID, _BORDERLINE_ID, _MANIPULATION_ID],
)
def test_all_scenarios_round_trip_through_model_dump_json(
    provider: MockMetricsProvider, file_id: str
) -> None:
    metrics = provider.metrics_for(
        file_id=file_id, original_filename="x.mpp"
    )
    payload = metrics.model_dump_json()
    restored = DashboardMetrics.model_validate_json(payload)
    assert restored == metrics


# ----------------------------------------------------------------------
# Manipulation-scenario-specific assertions (per BUILD-PLAN AC bar)
# ----------------------------------------------------------------------


def test_manipulation_summary_mentions_constraint_driven(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_MANIPULATION_ID, original_filename="x.mpp"
    )
    summary = metrics.executive_summary
    assert "constraint-driven" in summary.lower()
    assert "forensic-manipulation-patterns" in summary
    assert "§4.4" in summary


def test_manipulation_card_severities_include_failures(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_MANIPULATION_ID, original_filename="x.mpp"
    )
    severities = {c.severity for c in metrics.cards}
    assert MetricSeverity.FAIL in severities


def test_borderline_card_severities_include_warn(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_BORDERLINE_ID, original_filename="x.mpp"
    )
    severities = {c.severity for c in metrics.cards}
    assert MetricSeverity.WARN in severities


def test_healthy_cards_are_all_pass(provider: MockMetricsProvider) -> None:
    metrics = provider.metrics_for(
        file_id=_HEALTHY_ID, original_filename="x.mpp"
    )
    for card in metrics.cards:
        assert card.severity == MetricSeverity.PASS, (
            f"healthy scenario expects PASS only; "
            f"got {card.slug}={card.severity!s}"
        )


def test_manipulation_constraint_driven_card_count_is_high(
    provider: MockMetricsProvider,
) -> None:
    metrics = provider.metrics_for(
        file_id=_MANIPULATION_ID, original_filename="x.mpp"
    )
    cdc = next(
        (c for c in metrics.cards if c.slug == "constraint_driven_successors"),
        None,
    )
    assert cdc is not None
    assert cdc.severity == MetricSeverity.FAIL
    assert cdc.value == 23
