"""Flask application factory for the Schedule Forensics tool.

Importing this module must not start a server or perform any side
effects that touch the JVM, COM, or the network. The factory is the
single entry point for constructing a configured Flask instance.
"""

from __future__ import annotations

from flask import Flask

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


def create_app(config: type[Config] | Config | None = None) -> Flask:
    """Build and return a configured Flask application.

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

    app = Flask(
        __name__,
        template_folder="web/templates",
        static_folder=None,
    )
    app.config.from_object(resolved_config)
    app.config["SECRET_KEY"] = config_cls.resolve_secret_key()
    app.config["UPLOAD_ROOT"] = config_cls.UPLOAD_ROOT
    app.config["MAX_UPLOAD_BYTES"] = config_cls.MAX_UPLOAD_BYTES
    config_cls.UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)

    register_error_handlers(app)
    app.register_blueprint(health_bp)
    app.register_blueprint(classification_bp)
    app.register_blueprint(ai_analyze_bp)
    app.register_blueprint(ai_settings_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(chat_view_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(upload_view_bp)
    app.register_blueprint(dashboard_view_bp)
    app.register_blueprint(dashboard_series_view_bp)

    return app
