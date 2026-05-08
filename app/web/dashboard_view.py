"""Server-rendered Executive Dashboard view (M13 Block 2).

Companion to :mod:`app.web.upload_view`. The dashboard is the panel
an analyst sees after clicking "Analyze" on a file row in the upload
landing page. The view layer is responsible for:

* Validating ``file_id`` format and session membership.
* Resolving the original filename from the FileStore.
* Asking the active :class:`MetricsProvider` for a fully-populated
  :class:`DashboardMetrics`.
* Pre-rendering sparkline polyline ``points`` strings (kept here so
  the Jinja template carries no formatting logic).
* Rendering ``dashboard.html``.

CUI posture: this view does not log file content or metric values.
The mock provider returns synthetic data; the future real provider
will operate on locally-parsed schedule bytes never sent off-host
(``cui-compliance-constraints §§2a, 2b``).
"""

from __future__ import annotations

import json
import math
import re

from flask import (
    Blueprint,
    Response,
    current_app,
    render_template,
    session,
)

from app.ai import CLAUDE_API_ENDPOINT, CLAUDE_MODEL_ID
from app.config import Config
from app.contracts.dashboard_metrics import DashboardMetrics, Sparkline
from app.metrics.dashboard.provider import get_active_provider
from app.sessions.upload_session import get_session_id, get_uploaded_file_ids
from app.storage.file_store import FileStore

dashboard_view_bp = Blueprint(
    "dashboard_view",
    __name__,
    template_folder="templates",
)

_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")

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


def _file_store() -> FileStore:
    return FileStore(current_app.config["UPLOAD_ROOT"])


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


@dashboard_view_bp.get("/dashboard/<file_id>")
def dashboard(file_id: str) -> Response | tuple[Response, int] | tuple[str, int]:
    """Render the executive dashboard for a single uploaded file."""
    if not _FILE_ID_RE.match(file_id):
        return ("invalid file_id", 400)

    session_id = get_session_id()
    uploaded_ids = get_uploaded_file_ids()
    if file_id not in uploaded_ids:
        return ("file not found in session", 404)

    records = _file_store().list_for_session(session_id)
    record_for_file = next(
        (r for r in records if r.file_id == file_id), None
    )
    if record_for_file is None:
        return ("file not found in session", 404)

    provider = get_active_provider()
    metrics: DashboardMetrics = provider.metrics_for(
        file_id=file_id,
        original_filename=record_for_file.original_filename,
    )

    sparkline_points = {
        sl.slug: _sparkline_points_string(sl) for sl in metrics.sparklines
    }
    sparkline_lookup = {sl.slug: sl for sl in metrics.sparklines}
    cards_by_category = _group_cards_by_category(metrics)

    classification = session.get("classification", "cui")

    ai_metrics_payload: dict[str, str | int | float] = {
        "filename": metrics.original_filename,
        "health_score": metrics.health.score,
        "health_tier": metrics.health.tier.value,
        "mock_scenario": metrics.mock_scenario or "unknown",
    }
    for card in metrics.cards:
        ai_metrics_payload[card.display_name] = (
            f"{card.value_display} [severity={card.severity.value}]"
        )

    ai_sensitive_strings: list[str] = [metrics.original_filename]

    # Embedded inside <script type="application/json"> blocks the JS
    # parses with JSON.parse(textContent). The ``</`` -> ``<\/`` rewrite
    # neutralises any embedded ``</script>`` sequence — a stored-XSS
    # class json.dumps(ensure_ascii=True) does NOT mitigate.
    ai_metrics_json = (
        json.dumps(ai_metrics_payload, ensure_ascii=True)
        .replace("</", "<\\/")
    )
    ai_sensitive_strings_json = (
        json.dumps(ai_sensitive_strings, ensure_ascii=True)
        .replace("</", "<\\/")
    )

    return render_template(
        "dashboard.html",
        metrics=metrics,
        sparkline_points=sparkline_points,
        sparkline_lookup=sparkline_lookup,
        tier_label=_tier_label(metrics.health.tier.value),
        gauge_bg_path=_GAUGE_BG_PATH,
        gauge_fg_path=_gauge_foreground_path(metrics.health.score),
        cards_by_category=cards_by_category,
        category_titles=_CATEGORY_TITLES,
        classification=classification,
        cui_safe_mode=Config.is_cui_safe_mode(),
        cloud_model=CLAUDE_MODEL_ID,
        cloud_endpoint=CLAUDE_API_ENDPOINT,
        ai_metrics_json=ai_metrics_json,
        ai_sensitive_strings_json=ai_sensitive_strings_json,
    )


__all__ = ["dashboard_view_bp"]
