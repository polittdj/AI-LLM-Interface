"""Server-rendered multi-file schedule *series* view.

Companion to :mod:`app.web.dashboard_view`. Where that view renders the
single-file executive dashboard, this view renders the status-date
*timeline* across every file uploaded in the current session: one
per-snapshot panel per file, ordered earliest -> latest exactly as the
active :class:`~app.metrics.dashboard.provider.MetricsProvider`'s
``metrics_for_many`` returns them.

The blueprint mirrors :data:`app.web.dashboard_view.dashboard_view_bp`
exactly — ``template_folder="templates"``, no static folder (static is
served by the application itself, see :func:`app.create_app`), no
``url_prefix`` — and exposes a single ``GET /series`` route that does
not collide with ``/dashboard/<file_id>``.

Each success snapshot's render context replicates ``dashboard()``'s
precompute (sparkline polyline ``points`` strings, gauge arc paths, tier
label, category-grouped cards) through the shared helpers in
:mod:`app.web.dashboard_render`, so a per-snapshot panel is built from
exactly the same code path as the single-file dashboard.

Between each adjacent pair of snapshot panels the template renders one
drill-down panel surfacing the comparator receipts and manipulation
summary from the active provider's ``series_comparison_for_many`` —
the same ordered files list, one call. Pair panels are keyed by the
``"{period_a_file_id}|{period_b_file_id}"`` boundary, never by index,
so a failed or undated snapshot can never shift a pair onto the wrong
gap; a boundary with no comparative window renders a muted note
instead.

Scope note (B2): this view renders per-snapshot DCMA cards, the health
gauge, the timeline, and the per-pair drill-down panels only.
Cross-snapshot AI narrative is a later PR; no ``/ai/analyze`` fetch,
narrative JSON, or ``</`` rewrite happens here.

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
from app.contracts.series_comparison import ExcludedSnapshot
from app.metrics.dashboard.provider import get_active_provider
from app.sessions.upload_session import get_session_id, get_uploaded_file_ids
from app.storage.file_store import FileStore
from app.web.dashboard_render import (
    _GAUGE_BG_PATH,
    _gauge_foreground_path,
    _group_cards_by_category,
    _pair_panel_context,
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

    provider = get_active_provider()
    series = provider.metrics_for_many(files)

    # Per-snapshot render context. Each success snapshot replicates
    # dashboard()'s precompute EXACTLY via the shared dashboard_render
    # helpers; failure snapshots carry only the snapshot itself so the
    # template can render their error card. Every context carries the
    # snapshot's file_id so the template can resolve the pair panel at
    # each boundary by file-id pair, never by index.
    snapshot_contexts: list[dict[str, object]] = []
    for snapshot in series.snapshots:
        context: dict[str, object] = {
            "snapshot": snapshot,
            "file_id": snapshot.file_id,
        }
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

    # Pair drill-down contexts, keyed by the Period A / Period B
    # file-id boundary so the template's lookup is immune to failed or
    # undated snapshots shifting pair-to-gap alignment. Fewer than two
    # files can never form a comparative window, so the provider's
    # pairing surface is not consulted at all in that case (which also
    # keeps the no-pair path provider-independent).
    pair_lookup: dict[str, dict[str, object]] = {}
    pair_warnings: tuple[str, ...] = ()
    pair_excluded: tuple[ExcludedSnapshot, ...] = ()
    if len(files) >= 2:
        pair_series = provider.series_comparison_for_many(files)
        pair_lookup = {
            f"{pair.period_a_file_id}|{pair.period_b_file_id}": (
                _pair_panel_context(pair)
            )
            for pair in pair_series.pairs
        }
        pair_warnings = pair_series.warnings
        pair_excluded = pair_series.excluded

    classification = session.get("classification", "cui")

    return render_template(
        "dashboard_series.html",
        series=series,
        snapshot_contexts=snapshot_contexts,
        pair_lookup=pair_lookup,
        pair_warnings=pair_warnings,
        pair_excluded=pair_excluded,
        classification=classification,
        cloud_model=CLAUDE_MODEL_ID,
        cloud_endpoint=CLAUDE_API_ENDPOINT,
    )


__all__ = ["dashboard_series_view_bp"]
