"""Configuration constants for the Analyst AI Flask app.

The 500 MB upload limit is locked per BUILD-PLAN.md §2.11 and
Milestone 1 Acceptance Criterion 3. Changing ``UPLOAD_LIMIT_BYTES``
requires a locked-architectural-decision override.
"""

from __future__ import annotations

import os
import pathlib
import secrets
import tempfile

UPLOAD_LIMIT_BYTES: int = 500 * 1024 * 1024


class Config:
    """Default Flask configuration."""

    MAX_CONTENT_LENGTH: int = UPLOAD_LIMIT_BYTES
    TESTING: bool = False

    UPLOAD_ROOT: pathlib.Path = pathlib.Path(
        os.environ.get(
            "UPLOAD_ROOT",
            os.path.join(tempfile.gettempdir(), "asas_uploads"),
        )
    )
    """Where a file is put on disk so that it can be read.

    Always: the chat's scratch copy of an attachment and the reader
    check's copy of a schedule, each deleted once it has been read, and
    reported where it could not be. Where the legacy schedule pages are
    on, also what is uploaded to them, in a subdirectory per session (the
    M13 upload-session backend), kept until that session is ended. Files
    written here MUST be deleted on session end. CUI requires zero
    persistence beyond active session (cui-compliance-constraints §2c)."""

    MAX_UPLOAD_BYTES: int = int(
        os.environ.get("MAX_UPLOAD_BYTES", 100 * 1024 * 1024)
    )
    """Per-file ceiling for the M13 upload route. Defaults to 100 MB
    and is independent of the legacy 500 MB ``MAX_CONTENT_LENGTH``;
    the route layer enforces this value via a manual content-length
    check before reading the request body."""

    ALLOWED_UPLOAD_EXTENSIONS: frozenset[str] = frozenset({".mpp"})
    """Accepted upload extensions, lowercased with leading dot.
    Phase 1 accepts only ``.mpp``; XER / XML support is deferred."""

    # Per cui-compliance-constraints §2b, the tool defaults to CUI-safe
    # mode (Ollama-only, no cloud egress). The Flask app sets this to
    # False per-session only when the analyst manually toggles
    # classification to "unclassified" via the web UI. Tests override
    # this class attribute directly to exercise both modes.
    CUI_SAFE_MODE: bool = True

    @classmethod
    def is_cui_safe_mode(cls) -> bool:
        """Return True iff CUI-safe mode is active. Per §2b/§2f, the
        router uses this to gate construction of cloud-bound clients."""
        return cls.CUI_SAFE_MODE

    @staticmethod
    def is_real_parser_enabled() -> bool:
        """Return True iff the opt-in real .mpp parser pipeline is enabled.

        Mirrors :meth:`is_cui_safe_mode` as a boolean predicate. Default
        OFF: the dashboard stays on the mock provider unless
        ``SCHEDULE_PARSER_ENABLED`` is set to a truthy value (``1`` /
        ``true`` / ``yes`` / ``on``, case-insensitive). Opt-in so existing
        behavior and tests are unchanged when the flag is unset.

        Only the dashboard pages ask for a provider, so this changes
        nothing unless :meth:`is_legacy_dashboard_enabled` is on as well."""
        raw = os.environ.get("SCHEDULE_PARSER_ENABLED", "").strip().lower()
        return raw in {"1", "true", "yes", "on"}

    @staticmethod
    def is_legacy_dashboard_enabled() -> bool:
        """Return True iff the legacy schedule dashboard pages are switched on.

        Operator ruling 2026-12-22: "i don't want the legacy dashboard."
        Default OFF: :func:`app.create_app` registers the upload page, the
        dashboard, the series view and the routes behind them only when
        ``LEGACY_DASHBOARD_ENABLED`` is set to a truthy value (``1`` /
        ``true`` / ``yes`` / ``on``, case-insensitive, surrounding
        whitespace ignored). Anything else, or unset, is OFF.

        Read once, when ``create_app()`` runs: a server already started
        keeps the pages it started with."""
        raw = os.environ.get("LEGACY_DASHBOARD_ENABLED", "").strip().lower()
        return raw in {"1", "true", "yes", "on"}

    @classmethod
    def resolve_secret_key(cls) -> str:
        """Resolve the Flask SECRET_KEY for this app.

        Resolution order:
        1. ``FLASK_SECRET_KEY`` environment variable, if set and non-empty.
        2. If ``cls.TESTING`` is True, an ephemeral ``secrets.token_hex(32)``
           generated per-app. Tests should not depend on session
           persistence across app instances.
        3. Otherwise (production / non-TESTING), raise RuntimeError. The
           operator must set FLASK_SECRET_KEY explicitly so sessions
           persist deterministically across restarts.
        """
        env_value = os.environ.get("FLASK_SECRET_KEY", "").strip()
        if env_value:
            return env_value
        if cls.TESTING:
            return secrets.token_hex(32)
        raise RuntimeError(
            "FLASK_SECRET_KEY is not set. Set the environment variable "
            "before invoking create_app() in production. Tests bypass "
            "this requirement by setting Config.TESTING = True."
        )
