"""Frozen Pydantic contract for the M13 Block 2 Executive Dashboard.

Authority: BUILD-PLAN §5 Milestone 13 (Flask UI), Block 2. The
Executive Dashboard is the panel an analyst sees after clicking
"Analyze" on a file row in the upload landing page. This module is
the public surface between the metrics-provider layer
(``app.metrics.dashboard``) and the Flask view layer
(``app.web.dashboard_view``); every model is frozen so a renderer
cannot mutate metric values mid-pipeline.

Phase 1 convention — types only. The provider layer (mock and real)
lives in ``app.metrics.dashboard``; this module carries the
immutable shape only.

Block 2 scope note: there is no MPXJ/Java parser yet. Block 2 ships
a *mock* provider; ``parser_available`` is hardcoded to ``False`` so
every dashboard render shows the mock-data banner. The contract is
parity-grade with what the real provider will emit so the renderer
does not have to be rewritten when the parser arrives.

Authority references for metric NAMES, thresholds, and severity
tiers (values themselves are mock until the parser lands):

* ``dcma-14-point-assessment/SKILL.md`` — every DCMA threshold and
  severity rule.
* ``docs/sources/DeltekDECMMetricsJan2022.xlsx`` — DECM metric
  catalog cross-walked to DCMA.
* ``forensic-manipulation-patterns §4.4`` — constraint-driven
  successor pattern (manipulation indicator).
* ``acumen-reference §3.3`` — tripwire-not-verdict framing for
  per-card display vs. rollup language.
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class HealthTier(StrEnum):
    """Schedule overall health rollup. Three buckets only.

    Distinct from :class:`MetricSeverity`, which is per-metric. The
    rollup is the single deposition-grade headline conveyed by the
    gauge widget at the top of the dashboard.
    """

    HEALTHY = "healthy"
    AT_RISK = "at_risk"
    CRITICAL = "critical"


class MetricSeverity(StrEnum):
    """Per-metric severity tier — Acumen Fuse vocabulary.

    Authority: acumen-reference §3.3 (tripwire-not-verdict). Each
    metric card renders one of these four tiers; ``NOT_APPLICABLE``
    is reserved for metrics whose denominator is zero or whose
    inputs are missing in the schedule.
    """

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    NOT_APPLICABLE = "not_applicable"
    ERROR = "error"


class MetricCategory(StrEnum):
    """High-level grouping for the dashboard's metric-card sections.

    The renderer groups cards into sections by this enum; ordering
    of cards within a section is preserved as supplied by the
    provider.
    """

    DCMA_14_POINT = "dcma_14_point"
    CRITICAL_PATH = "critical_path"
    FLOAT_DISTRIBUTION = "float_distribution"
    MANIPULATION_INDICATORS = "manipulation_indicators"


class MetricCard(BaseModel):
    """One metric-card record. Frozen, parity-grade with Acumen Fuse.

    The combination of ``slug`` (stable identifier) and
    ``display_name`` (human-readable) lets the renderer key DOM ids
    off ``slug`` while the analyst sees the canonical Acumen / DCMA
    title.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    slug: str
    """Short stable identifier in snake_case. Used as the DOM id
    suffix on cards and to cross-reference :class:`Sparkline` records.
    """

    display_name: str
    """Human-readable name as it appears in Acumen Fuse / DCMA / DECM.
    Examples: ``"Logic Density"``, ``"Hard Constraints"``."""

    category: MetricCategory
    """Section grouping for the rendered dashboard."""

    severity: MetricSeverity
    """Per-card severity tier. Drives the card's left-border color and
    the badge text."""

    value: float | int | str
    """Raw value as reported by the metric. Float for percentages and
    indices, int for counts, str for free-form values such as a
    project finish date or the literal string ``"contiguous"``."""

    value_display: str
    """Pre-rendered display string, including units. Examples:
    ``"92.4%"``, ``"312 days"``, ``"contiguous"``. Composed by the
    provider so the template carries no formatting logic."""

    threshold_pass: str | None
    """Pre-rendered pass threshold (e.g. ``"≥ 95%"``) or
    ``None`` when the metric is not threshold-bounded."""

    threshold_warn: str | None
    """Pre-rendered warn threshold or ``None``."""

    threshold_fail: str | None
    """Pre-rendered fail threshold or ``None``."""

    tooltip: str
    """Plain-language explanation for the analyst — deposition-grade
    voice. Rendered inside a native ``<details>`` disclosure."""

    authority: str
    """Citation string. Example: ``"DCMA 14-point §1 (Logic)"``.
    Rendered inside the disclosure as a ``<cite>`` element."""

    basis: str | None = None
    """Whose calculation the value rests on, or why there is no value.
    ``None`` when it is counted straight from the file's own fields. A
    fixed sentence with no file content: it goes to the narrative model."""

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        if not _SLUG_RE.match(value):
            raise ValueError(
                "slug must be snake_case [a-z][a-z0-9_]{2,63} "
                "(3-64 chars, lowercase, leading letter)."
            )
        return value


class Sparkline(BaseModel):
    """One sparkline trend series matched 1:1 to a :class:`MetricCard`.

    The provider supplies a tuple of points (oldest to newest) and a
    pre-rendered text summary so the renderer can drop the values into
    a ``<polyline>`` element while still offering an accessible text
    fallback for screen readers.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    slug: str
    """Must match a :class:`MetricCard.slug` in the same
    :class:`DashboardMetrics`. The cross-version validator on
    ``DashboardMetrics`` enforces this."""

    points: tuple[float, ...]
    """At least two values, oldest to newest. The renderer normalises
    these into the SVG viewBox; values themselves stay raw so the
    accessible text-summary stays in sync with the rendering."""

    label: str
    """Aria-label / figcaption text — short, present-tense. Example:
    ``"Trend over last 6 status periods"``."""

    text_summary: str
    """Screen-reader fallback. Example: ``"Trended up from 42% to
    76% over 6 periods"``. Rendered as a ``visually-hidden`` paragraph
    AND placed inside the SVG's ``<desc>`` element."""

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        if not _SLUG_RE.match(value):
            raise ValueError(
                "slug must be snake_case [a-z][a-z0-9_]{2,63} "
                "(3-64 chars, lowercase, leading letter)."
            )
        return value

    @field_validator("points")
    @classmethod
    def _at_least_two_points(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if len(value) < 2:
            raise ValueError("Sparkline requires at least 2 data points.")
        return value


class HealthScore(BaseModel):
    """Schedule-wide health rollup. The gauge widget renders this.

    The 0-100 integer score is bucketed into a :class:`HealthTier` per
    fixed bands; the validator enforces band consistency so a
    misclassified score cannot reach the renderer.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    score: int = Field(ge=0, le=100)
    """Integer in [0, 100]. Drives both the gauge needle position and
    the tier band classification."""

    tier: HealthTier
    """Bucketed tier — must match the score band per the validator
    below: 80-100 -> HEALTHY, 50-79 -> AT_RISK, 0-49 -> CRITICAL."""

    headline: str
    """One-sentence rollup; deposition-grade voice. Rendered as a
    pull-quote below the gauge."""

    @model_validator(mode="after")
    def _tier_matches_score(self) -> HealthScore:
        if self.score >= 80:
            expected = HealthTier.HEALTHY
        elif self.score >= 50:
            expected = HealthTier.AT_RISK
        else:
            expected = HealthTier.CRITICAL
        if self.tier != expected:
            raise ValueError(
                f"HealthScore tier {self.tier!r} does not match score "
                f"{self.score} (expected {expected!r}). Bands: 80-100 "
                f"HEALTHY, 50-79 AT_RISK, 0-49 CRITICAL."
            )
        return self


class DashboardMetrics(BaseModel):
    """Top-level dashboard payload — one per analysed file.

    The provider returns one of these for the analyst-clicked file;
    the view layer hands it to the Jinja template. Frozen so a
    renderer cannot accidentally mutate metric values mid-render.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    file_id: str
    """32-char lowercase hex; identical to the
    :class:`app.contracts.uploaded_file.UploadedFile.file_id` of the
    analysed file."""

    original_filename: str
    """For display only. Sourced from the UploadedFile record."""

    generated_at: datetime
    """When this metrics payload was assembled. Must be tz-aware UTC."""

    parser_available: bool
    """``True`` iff the active provider could really parse the file.
    Block 2 hardcodes this to ``False``; the view layer reads this
    flag to decide whether to render the mock-data banner."""

    mock_scenario: str | None
    """Name of the mock scenario when this is mock data; ``None``
    when ``parser_available`` is ``True``. The model_validator below
    enforces the invariant."""

    health: HealthScore
    """Schedule-wide rollup. One per dashboard."""

    cards: tuple[MetricCard, ...]
    """Every metric card. Order is preserved; the renderer groups by
    ``MetricCategory`` but does not reorder within a category."""

    sparklines: tuple[Sparkline, ...]
    """Every sparkline series. Each ``slug`` MUST match a
    :class:`MetricCard.slug` in ``cards``."""

    executive_summary: str
    """Multi-sentence narrative rollup. Hand-written by the provider
    in Block 2 (no AI generation yet); will be replaced by an
    M12-routed AI narrative in a later milestone. Deposition-grade
    voice — passive observations, no recommendations."""

    notices: tuple[str, ...] = ()
    """What limits these figures: a calculation that does not agree with
    Microsoft Project's, or something in the file that was not read. Shown
    above the cards. May name file content, so never sent to a model."""

    @field_validator("file_id")
    @classmethod
    def _validate_file_id(cls, value: str) -> str:
        if not _FILE_ID_RE.match(value):
            raise ValueError(
                "file_id must be a 32-character lowercase hex string."
            )
        return value

    @field_validator("generated_at")
    @classmethod
    def _validate_generated_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("generated_at must be timezone-aware.")
        return value

    @model_validator(mode="after")
    def _mock_scenario_required_when_parser_unavailable(self) -> DashboardMetrics:
        if not self.parser_available and self.mock_scenario is None:
            raise ValueError(
                "mock_scenario must be set when parser_available is False."
            )
        if self.parser_available and self.mock_scenario is not None:
            raise ValueError(
                "mock_scenario must be None when parser_available is True."
            )
        return self

    @model_validator(mode="after")
    def _sparkline_slugs_match_card_slugs(self) -> DashboardMetrics:
        card_slugs = {c.slug for c in self.cards}
        for sl in self.sparklines:
            if sl.slug not in card_slugs:
                raise ValueError(
                    f"Sparkline slug {sl.slug!r} has no matching card "
                    f"in cards."
                )
        return self


__all__ = [
    "DashboardMetrics",
    "HealthScore",
    "HealthTier",
    "MetricCard",
    "MetricCategory",
    "MetricSeverity",
    "Sparkline",
]
