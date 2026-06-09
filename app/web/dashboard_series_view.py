"""Server-rendered multi-file schedule *series* view.

Companion to :mod:`app.web.dashboard_view`. Where that view renders the
single-file executive dashboard, this view renders the status-date
*timeline* across every file uploaded in the current session: one
per-snapshot panel per file, ordered earliest -> latest exactly as the
active :class:`~app.metrics.dashboard.provider.MetricsProvider`'s
``metrics_for_many`` returns them.

The blueprint mirrors :data:`app.web.dashboard_view.dashboard_view_bp`
exactly — ``template_folder="templates"``, no static folder (static is
owned by :mod:`app.web.upload_view`), no ``url_prefix`` — and exposes a
single ``GET /series`` route that does not collide with
``/dashboard/<file_id>``.

Each success snapshot's render context replicates ``dashboard()``'s
precompute (sparkline polyline ``points`` strings, gauge arc paths, tier
label, category-grouped cards) through the shared helpers in
:mod:`app.web.dashboard_render`, so a per-snapshot panel is built from
exactly the same code path as the single-file dashboard.

Scope note (B2): this view renders per-snapshot DCMA cards, the health
gauge, and the timeline only. Cross-snapshot AI narrative is a later PR;
no ``/ai/analyze`` fetch, narrative JSON, or ``</`` rewrite happens here.

CUI posture: this view does not log file content or metric values; the
series carries only display filenames, status dates, and the already-built
(non-CUI) :class:`DashboardMetrics` (``cui-compliance-constraints §2a``).
"""

from __future__ import annotations

from flask import (
    Blueprint,
    current_app,
    render_template,
    session,
)

from app.ai import CLAUDE_API_ENDPOINT, CLAUDE_MODEL_ID
from app.metrics.dashboard.provider import get_active_provider
from app.sessions.upload_session import get_session_id, get_uploaded_file_ids
from app.storage.file_store import FileStore
from app.web.dashboard_render import (
    _GAUGE_BG_PATH,
    _gauge_foreground_path,
    _group_cards_by_category,
    _sparkline_points_string,
    _tier_label,
)

dashboard_series_view_bp = Blueprint(
    "dashboard_series_view",
    __name__,
    template_folder="templates",
)


def _file_store() -> FileStore:
    return FileStore(current_app.config["UPLOAD_ROOT"])


@dashboard_series_view_bp.get("/series")
def dashboard_series() -> str:
    """Render the multi-file status-date timeline for the session."""
    session_id = get_session_id()
    records = _file_store().list_for_session(session_id)
    by_id = {r.file_id: r.original_filename for r in records}
    files = [
        (fid, by_id[fid]) for fid in get_uploaded_file_ids() if fid in by_id
    ]

    series = get_active_provider().metrics_for_many(files)

    # Per-snapshot render context. Each success snapshot replicates
    # dashboard()'s precompute EXACTLY via the shared dashboard_render
    # helpers; failure snapshots carry only the snapshot itself so the
    # template can render their error card.
    snapshot_contexts: list[dict[str, object]] = []
    for snapshot in series.snapshots:
        context: dict[str, object] = {"snapshot": snapshot}
        metrics = snapshot.metrics
        if metrics is not None:
            context["metrics"] = metrics
            context["sparkline_points"] = {
                sl.slug: _sparkline_points_string(sl)
                for sl in metrics.sparklines
            }
            context["sparkline_lookup"] = {
                sl.slug: sl for sl in metrics.sparklines
            }
            context["cards_by_category"] = _group_cards_by_category(metrics)
            context["gauge_bg_path"] = _GAUGE_BG_PATH
            context["gauge_fg_path"] = _gauge_foreground_path(
                metrics.health.score
            )
            context["tier_label"] = _tier_label(metrics.health.tier.value)
        snapshot_contexts.append(context)

    classification = session.get("classification", "cui")

    return render_template(
        "dashboard_series.html",
        series=series,
        snapshot_contexts=snapshot_contexts,
        classification=classification,
        cloud_model=CLAUDE_MODEL_ID,
        cloud_endpoint=CLAUDE_API_ENDPOINT,
    )


__all__ = ["dashboard_series_view_bp"]
