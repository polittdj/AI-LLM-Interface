"""Shared gauge / sparkline / category render helpers.

Extracted verbatim from :mod:`app.web.dashboard_view` so both the
single-file dashboard view and the multi-file series view
(:mod:`app.web.dashboard_series_view`) build their sparkline polyline
``points`` strings, gauge arc paths, tier labels, and category groupings
through one identical code path. The bodies and constant values here are
byte-for-byte the originals — this is a pure move, not a rewrite, so the
single-file dashboard renders exactly as before.

CUI posture: these helpers operate only on the already-built
(non-CUI) :class:`DashboardMetrics` / :class:`Sparkline` shapes and never
touch schedule bytes or the filesystem (``cui-compliance-constraints
§2a``).
"""

from __future__ import annotations

import math

from app.contracts.dashboard_metrics import DashboardMetrics, Sparkline

_SPARKLINE_VIEWBOX_WIDTH: float = 200.0
_SPARKLINE_VIEWBOX_HEIGHT: float = 40.0
_SPARKLINE_PADDING: float = 2.0

_GAUGE_CENTER_X: float = 100.0
_GAUGE_CENTER_Y: float = 100.0
_GAUGE_RADIUS: float = 80.0
_GAUGE_BG_PATH: str = (
    f"M {_GAUGE_CENTER_X - _GAUGE_RADIUS:.0f},{_GAUGE_CENTER_Y:.0f} "
    f"A {_GAUGE_RADIUS:.0f},{_GAUGE_RADIUS:.0f} 0 0 1 "
    f"{_GAUGE_CENTER_X + _GAUGE_RADIUS:.0f},{_GAUGE_CENTER_Y:.0f}"
)


def _gauge_foreground_path(score: int) -> str:
    """Return an SVG ``d`` attribute drawing the gauge foreground arc.

    The half-circle background goes from angle pi (left) clockwise to
    angle 0 (right). The foreground sweeps the same start and stops at
    an angle proportional to the score in [0, 100]. A score of 0 yields
    an empty path so no foreground draws; a score of 100 yields the
    full half-circle.
    """
    if score <= 0:
        return ""
    fraction = min(score, 100) / 100.0
    end_angle = math.pi * (1.0 - fraction)
    end_x = _GAUGE_CENTER_X + _GAUGE_RADIUS * math.cos(end_angle)
    end_y = _GAUGE_CENTER_Y - _GAUGE_RADIUS * math.sin(end_angle)
    start_x = _GAUGE_CENTER_X - _GAUGE_RADIUS
    start_y = _GAUGE_CENTER_Y
    return (
        f"M {start_x:.2f},{start_y:.2f} "
        f"A {_GAUGE_RADIUS:.2f},{_GAUGE_RADIUS:.2f} 0 0 1 "
        f"{end_x:.2f},{end_y:.2f}"
    )


def _sparkline_points_string(sparkline: Sparkline) -> str:
    """Render a Sparkline.points tuple as an SVG ``points=`` value.

    Normalises the value range into the configured viewBox while
    preserving the relative shape of the trend. A flat series renders
    as a flat line at the vertical mid-point of the viewBox.
    """
    points = sparkline.points
    n = len(points)
    width = _SPARKLINE_VIEWBOX_WIDTH - 2 * _SPARKLINE_PADDING
    height = _SPARKLINE_VIEWBOX_HEIGHT - 2 * _SPARKLINE_PADDING
    lo = min(points)
    hi = max(points)
    span = hi - lo
    rendered: list[str] = []
    for i, value in enumerate(points):
        x = _SPARKLINE_PADDING + (i / (n - 1)) * width
        if span == 0:
            y = _SPARKLINE_PADDING + height / 2.0
        else:
            normalised = (value - lo) / span
            y = _SPARKLINE_PADDING + (1.0 - normalised) * height
        rendered.append(f"{x:.2f},{y:.2f}")
    return " ".join(rendered)


def _tier_label(tier: str) -> str:
    """Title-case the tier value for the badge text label."""
    if tier == "healthy":
        return "Healthy"
    if tier == "at_risk":
        return "At Risk"
    if tier == "critical":
        return "Critical"
    return tier


_CATEGORY_TITLES: dict[str, str] = {
    "dcma_14_point": "DCMA 14-point quality metrics",
    "critical_path": "Critical path",
    "float_distribution": "Float distribution",
    "manipulation_indicators": "Manipulation indicators",
}


def _group_cards_by_category(
    metrics: DashboardMetrics,
) -> list[tuple[str, str, list]]:
    """Partition cards into ordered (slug, title, cards) groups.

    Preserves card order within each category and emits categories in
    a stable order matching ``_CATEGORY_TITLES``. Empty categories are
    omitted so the renderer never produces an empty section heading.
    """
    grouped: dict[str, list] = {key: [] for key in _CATEGORY_TITLES}
    for card in metrics.cards:
        grouped.setdefault(card.category.value, []).append(card)
    out: list[tuple[str, str, list]] = []
    for slug, title in _CATEGORY_TITLES.items():
        cards = grouped.get(slug, [])
        if cards:
            out.append((slug, title, cards))
    return out


__all__ = [
    "_CATEGORY_TITLES",
    "_GAUGE_BG_PATH",
    "_gauge_foreground_path",
    "_group_cards_by_category",
    "_sparkline_points_string",
    "_tier_label",
]
