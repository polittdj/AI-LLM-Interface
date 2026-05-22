"""Frozen-contract tests for :mod:`app.contracts.dashboard_metrics`.

Authority: BUILD-PLAN §5 Milestone 13 (Block 2). The Executive
Dashboard contract is the public surface between the
metrics-provider layer (mock and future real) and the Flask view
layer; every model is frozen so a renderer cannot mutate metric
values mid-pipeline.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.contracts.dashboard_metrics import (
    DashboardMetrics,
    HealthScore,
    HealthTier,
    MetricCard,
    MetricCategory,
    MetricSeverity,
    Sparkline,
)

_VALID_FILE_ID = "0123456789abcdef0123456789abcdef"
_VALID_TS = datetime(2026, 5, 7, 12, 0, tzinfo=UTC)


def _card(
    *,
    slug: str = "dcma_logic",
    severity: MetricSeverity = MetricSeverity.PASS,
) -> MetricCard:
    return MetricCard(
        slug=slug,
        display_name="Logic Density",
        category=MetricCategory.DCMA_14_POINT,
        severity=severity,
        value=99.2,
        value_display="99.2%",
        threshold_pass="≥ 95%",
        threshold_warn="90-95%",
        threshold_fail="< 90%",
        tooltip="Logic density tooltip.",
        authority="DCMA 14-point §1 (Logic)",
    )


def _sparkline(slug: str = "dcma_logic") -> Sparkline:
    return Sparkline(
        slug=slug,
        points=(98.0, 99.0),
        label="Logic over last 2 periods",
        text_summary="Trended up from 98% to 99%.",
    )


def _health(
    *, score: int = 88, tier: HealthTier = HealthTier.HEALTHY
) -> HealthScore:
    return HealthScore(score=score, tier=tier, headline="All clear.")


def _dm(
    **overrides: object,
) -> DashboardMetrics:
    payload: dict[str, object] = {
        "file_id": _VALID_FILE_ID,
        "original_filename": "schedule.mpp",
        "generated_at": _VALID_TS,
        "parser_available": False,
        "mock_scenario": "healthy",
        "health": _health(),
        "cards": (_card(),),
        "sparklines": (_sparkline(),),
        "executive_summary": "Schedule passes all metrics.",
    }
    payload.update(overrides)
    return DashboardMetrics(**payload)  # type: ignore[arg-type]


# ----------------------------------------------------------------------
# Enum members
# ----------------------------------------------------------------------


def test_health_tier_members() -> None:
    assert {t.value for t in HealthTier} == {"healthy", "at_risk", "critical"}


def test_metric_severity_members() -> None:
    assert {s.value for s in MetricSeverity} == {
        "pass",
        "warn",
        "fail",
        "not_applicable",
        "error",
    }


def test_metric_category_members() -> None:
    assert {c.value for c in MetricCategory} == {
        "dcma_14_point",
        "critical_path",
        "float_distribution",
        "manipulation_indicators",
    }


# ----------------------------------------------------------------------
# MetricCard
# ----------------------------------------------------------------------


def test_metric_card_valid_construction() -> None:
    card = _card()
    assert card.slug == "dcma_logic"
    assert card.severity == MetricSeverity.PASS
    assert card.category == MetricCategory.DCMA_14_POINT


@pytest.mark.parametrize(
    "bad_slug",
    [
        "",
        "AB",
        "1foo",
        "ab",
        "Bad-Slug",
        "with space",
        "a" * 65,
    ],
)
def test_metric_card_slug_regex_enforcement(bad_slug: str) -> None:
    with pytest.raises(ValidationError):
        _card(slug=bad_slug)


def test_metric_card_frozen_cannot_mutate() -> None:
    card = _card()
    with pytest.raises(ValidationError):
        card.value = 0  # type: ignore[misc]


def test_metric_card_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        MetricCard(
            slug="dcma_logic",
            display_name="Logic",
            category=MetricCategory.DCMA_14_POINT,
            severity=MetricSeverity.PASS,
            value=1,
            value_display="1",
            threshold_pass=None,
            threshold_warn=None,
            threshold_fail=None,
            tooltip="",
            authority="",
            unexpected="oops",  # type: ignore[call-arg]
        )


# ----------------------------------------------------------------------
# Sparkline
# ----------------------------------------------------------------------


def test_sparkline_requires_at_least_two_points() -> None:
    with pytest.raises(ValidationError):
        Sparkline(
            slug="dcma_logic",
            points=(1.0,),
            label="x",
            text_summary="y",
        )
    with pytest.raises(ValidationError):
        Sparkline(
            slug="dcma_logic",
            points=(),
            label="x",
            text_summary="y",
        )


def test_sparkline_two_points_accepted() -> None:
    sl = Sparkline(
        slug="dcma_logic",
        points=(1.0, 2.0),
        label="x",
        text_summary="y",
    )
    assert sl.points == (1.0, 2.0)


def test_sparkline_frozen_cannot_mutate() -> None:
    sl = _sparkline()
    with pytest.raises(ValidationError):
        sl.label = "updated"  # type: ignore[misc]


@pytest.mark.parametrize("bad_slug", ["", "ABC", "1abc", "with-dash"])
def test_sparkline_slug_regex_enforcement(bad_slug: str) -> None:
    with pytest.raises(ValidationError):
        Sparkline(
            slug=bad_slug,
            points=(1.0, 2.0),
            label="x",
            text_summary="y",
        )


# ----------------------------------------------------------------------
# HealthScore — tier band match
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "score,tier",
    [
        (0, HealthTier.CRITICAL),
        (49, HealthTier.CRITICAL),
        (50, HealthTier.AT_RISK),
        (79, HealthTier.AT_RISK),
        (80, HealthTier.HEALTHY),
        (100, HealthTier.HEALTHY),
    ],
)
def test_health_score_valid_tier_bands(
    score: int, tier: HealthTier
) -> None:
    h = HealthScore(score=score, tier=tier, headline="ok")
    assert h.score == score
    assert h.tier == tier


@pytest.mark.parametrize(
    "score,tier",
    [
        (50, HealthTier.HEALTHY),
        (79, HealthTier.HEALTHY),
        (80, HealthTier.AT_RISK),
        (49, HealthTier.AT_RISK),
        (0, HealthTier.HEALTHY),
        (100, HealthTier.CRITICAL),
    ],
)
def test_health_score_tier_mismatch_raises(
    score: int, tier: HealthTier
) -> None:
    with pytest.raises(ValidationError):
        HealthScore(score=score, tier=tier, headline="bad")


def test_health_score_score_out_of_range_raises() -> None:
    with pytest.raises(ValidationError):
        HealthScore(score=-1, tier=HealthTier.CRITICAL, headline="bad")
    with pytest.raises(ValidationError):
        HealthScore(score=101, tier=HealthTier.HEALTHY, headline="bad")


# ----------------------------------------------------------------------
# DashboardMetrics
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "0" * 31,
        "0" * 33,
        "G" * 32,
        "0123456789ABCDEF0123456789ABCDEF",
    ],
)
def test_dashboard_metrics_file_id_regex(bad_id: str) -> None:
    with pytest.raises(ValidationError):
        _dm(file_id=bad_id)


def test_dashboard_metrics_generated_at_must_be_tz_aware() -> None:
    with pytest.raises(ValidationError):
        _dm(generated_at=datetime(2026, 5, 7, 12, 0))


def test_dashboard_metrics_frozen_cannot_mutate() -> None:
    dm = _dm()
    with pytest.raises(ValidationError):
        dm.executive_summary = "updated"  # type: ignore[misc]


def test_dashboard_metrics_mock_scenario_required_when_parser_unavailable() -> (
    None
):
    with pytest.raises(ValidationError):
        _dm(parser_available=False, mock_scenario=None)


def test_dashboard_metrics_mock_scenario_must_be_none_when_parser_available() -> (
    None
):
    with pytest.raises(ValidationError):
        _dm(parser_available=True, mock_scenario="healthy")


def test_dashboard_metrics_parser_available_true_with_none_scenario_ok() -> None:
    dm = _dm(parser_available=True, mock_scenario=None)
    assert dm.parser_available is True
    assert dm.mock_scenario is None


def test_dashboard_metrics_sparkline_slug_must_match_card_slug() -> None:
    with pytest.raises(ValidationError):
        _dm(
            cards=(_card(slug="dcma_logic"),),
            sparklines=(_sparkline(slug="dcma_lags"),),
        )


def test_dashboard_metrics_empty_cards_and_sparklines_allowed() -> None:
    dm = _dm(cards=(), sparklines=())
    assert dm.cards == ()
    assert dm.sparklines == ()


def test_dashboard_metrics_model_dump_json_roundtrip() -> None:
    original = _dm()
    payload = original.model_dump_json()
    restored = DashboardMetrics.model_validate_json(payload)
    assert restored == original
