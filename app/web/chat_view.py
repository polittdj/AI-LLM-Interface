"""Server-rendered chat shell.

Renders the single page that drives :mod:`app.routes.chat` and
:mod:`app.routes.ai_settings`. The view itself is deliberately thin: it
emits the shell and the current classification, and every subsequent
interaction is an XHR or an SSE stream against those blueprints. Nothing
about routing policy lives here.

Two things this view is responsible for, because they are presentation
decisions with a compliance consequence:

* **The classification is always on screen.** An analyst who cannot see
  which mode they are in will eventually assume the wrong one. It is
  rendered server-side into the shell rather than fetched, so it is
  correct on first paint rather than correct a moment later.
* **No asset is loaded from a network.** Every stylesheet and script is
  served from ``app/web/static``. A CDN font or script would mean the
  page reaches the internet on load, which both breaks an offline
  workstation and makes a liar of the local-only posture the banner
  asserts.

Per ``cui-compliance-constraints §2d`` this module records no content.
"""

from __future__ import annotations

from flask import Blueprint, render_template, session

from app.reconcile.engine import RECONCILIATION_LABEL

chat_view_bp = Blueprint(
    "chat_view",
    __name__,
    template_folder="templates",
)


@chat_view_bp.get("/chat")
def chat_page() -> str:
    """Render the chat shell for the current session."""
    return render_template(
        "chat.html",
        classification=session.get("classification", "cui"),
        selected_gateway_id=session.get("gateway_id"),
        selected_model=session.get("gateway_model"),
        operator_attested=bool(session.get("gateway_attested", False)),
        # Passed rather than typed into the template: the empty state
        # tells the analyst which label marks a computed figure, and a
        # label the extractors have stopped writing is a false
        # provenance claim. One constant, every reader.
        reconciliation_label=RECONCILIATION_LABEL,
    )
