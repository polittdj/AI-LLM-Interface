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
from app.contracts.dashboard_metrics import DashboardMetrics
from app.engine.exceptions import EngineError
from app.metrics.dashboard.parser_backed_provider import failure_message
from app.metrics.dashboard.provider import get_active_provider
from app.parsers.exceptions import ParserError
from app.sessions.upload_session import get_session_id, get_uploaded_file_ids
from app.storage.file_store import FileStore
from app.web.dashboard_render import (
    _CATEGORY_TITLES,
    _GAUGE_BG_PATH,
    _gauge_foreground_path,
    _group_cards_by_category,
    _sparkline_points_string,
    _tier_label,
)

dashboard_view_bp = Blueprint(
    "dashboard_view",
    __name__,
    template_folder="templates",
)

_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _file_store() -> FileStore:
    return FileStore(current_app.config["UPLOAD_ROOT"])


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
    try:
        metrics: DashboardMetrics = provider.metrics_for(
            file_id=file_id,
            original_filename=record_for_file.original_filename,
        )
    except (ParserError, EngineError) as exc:
        # Project open, absent, or unwilling to open the file are ordinary on
        # an analyst's machine. Each gets a fixed sentence: the exception's
        # own text can carry a path. Anything else is a defect, and stays one.
        return (failure_message(exc), 503)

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
        # With its basis: a narrative given "n/a" and not why would guess.
        ai_metrics_payload[card.display_name] = (
            f"{card.value_display} [severity={card.severity.value}]"
            + (f" {card.basis}" if card.basis else "")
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
