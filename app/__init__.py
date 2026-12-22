"""Flask application factory for Analyst AI.

Importing this module must not start a server or perform any side
effects that touch the JVM, COM, or the network. The factory is the
single entry point for constructing a configured Flask instance.

Operator ruling 2026-12-22: "i don't want the legacy dashboard." The
schedule pages are therefore left out of the application unless
``LEGACY_DASHBOARD_ENABLED`` turns them on
(:meth:`app.config.Config.is_legacy_dashboard_enabled`). Nothing was
deleted: the blueprints are imported here either way, and registered
only where the switch is on.
"""

from __future__ import annotations

from flask import Blueprint, Flask, redirect, url_for
from werkzeug.wrappers import Response as BaseResponse

from app.config import Config
from app.contracts import (
    ConstraintDrivenCrossVersionResult,
    ManipulationScoringResult,
    ManipulationScoringSummary,
    SeverityTier,
    SlackState,
)
from app.engine.manipulation_scoring import score_manipulation
from app.errors import register_error_handlers
from app.routes.ai_analyze import ai_analyze_bp
from app.routes.ai_settings import ai_settings_bp
from app.routes.chat import chat_bp
from app.routes.classification import classification_bp
from app.routes.health import health_bp
from app.routes.projects import projects_bp
from app.web.chat_view import chat_view_bp
from app.web.dashboard_series_view import dashboard_series_view_bp
from app.web.dashboard_view import dashboard_view_bp
from app.web.upload_routes import upload_bp
from app.web.upload_view import upload_view_bp

__all__ = (
    "ConstraintDrivenCrossVersionResult",
    "ManipulationScoringResult",
    "ManipulationScoringSummary",
    "SeverityTier",
    "SlackState",
    "create_app",
    "score_manipulation",
)

LEGACY_DASHBOARD_BLUEPRINTS: tuple[Blueprint, ...] = (
    ai_analyze_bp,
    upload_bp,
    upload_view_bp,
    dashboard_view_bp,
    dashboard_series_view_bp,
)
"""Every blueprint of the legacy schedule pages, and nothing else.

The upload page at ``/``, the JSON routes it posts to, the dashboard,
the series view and the dashboard's narrative button (``/ai-analyze``).
:func:`create_app` registers all of them or none. A route added to one
of these is switched with the rest; a blueprint the chat needs must not
be listed here.
"""


def _open_the_chat() -> BaseResponse:
    """``GET /`` while the legacy pages are off: the bare address opens the chat.

    The launcher prints ``http://127.0.0.1:<port>`` and the upload page
    that used to answer there is not registered. 302 and not 301: a
    browser remembers a permanent redirect, and ``/`` is the upload page
    again on a run with the pages switched on.
    """
    return redirect(url_for("chat_view.chat_page"), code=302)


def create_app(config: type[Config] | Config | None = None) -> Flask:
    """Build and return a configured Flask application.

    The legacy schedule pages are registered only when
    ``is_legacy_dashboard_enabled()`` on the resolved config says so,
    which by default reads ``LEGACY_DASHBOARD_ENABLED`` from the
    environment at this call. Off, their URLs answer 404 like any
    unknown address and ``/`` redirects to ``/chat``. ``/static`` is the
    application's own in both cases.

    Parameters
    ----------
    config
        Optional Config class or instance. Defaults to the module-level
        ``Config`` in ``app.config``.
    """
    resolved_config = config or Config
    config_cls: type[Config]
    if isinstance(resolved_config, type):
        config_cls = resolved_config
    else:
        config_cls = type(resolved_config)

    # Static files belong to the application, not to a blueprint: the
    # chat page links /static/css/chat.css and /static/js/chat.js by
    # literal path, and until 2026-12-22 the only rule serving them was
    # the upload page's blueprint, which is no longer always registered.
    app = Flask(
        __name__,
        template_folder="web/templates",
        static_folder="web/static",
        static_url_path="/static",
    )
    app.config.from_object(resolved_config)
    app.config["SECRET_KEY"] = config_cls.resolve_secret_key()
    app.config["UPLOAD_ROOT"] = config_cls.UPLOAD_ROOT
    app.config["MAX_UPLOAD_BYTES"] = config_cls.MAX_UPLOAD_BYTES
    config_cls.UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)

    register_error_handlers(app)
    app.register_blueprint(health_bp)
    app.register_blueprint(classification_bp)
    app.register_blueprint(ai_settings_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(chat_view_bp)

    if config_cls.is_legacy_dashboard_enabled():
        for blueprint in LEGACY_DASHBOARD_BLUEPRINTS:
            app.register_blueprint(blueprint)
    else:
        app.add_url_rule("/", endpoint="open_the_chat", view_func=_open_the_chat)

    return app
