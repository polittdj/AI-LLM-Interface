"""Entry point for `python -m app.main`.

Boots the Flask development server on http://localhost:5000
per BUILD-PLAN.md §5 M1 file-by-file scope and AC2. The port is 5000
unless ``FLASK_RUN_PORT`` says otherwise; ``scripts/Start-AnalystAI.ps1``
sets it from its ``-Port`` option. The host is not configurable: the
server binds loopback only.

For production serving, use a WSGI server (gunicorn, waitress,
or similar) rather than Flask's built-in dev server. The dev
server is appropriate for local CUI-safe operation during
development and test.
"""

from __future__ import annotations

import os

from app import create_app

DEFAULT_PORT = 5000


def resolve_port() -> int:
    """The port to bind, from ``FLASK_RUN_PORT`` or the default.

    A value that is not a port stops the start with a sentence naming
    it. Falling back to 5000 instead would be the defect this replaces:
    the launcher probing one port while the server binds another.
    """
    raw = os.environ.get("FLASK_RUN_PORT", "").strip()
    if not raw:
        return DEFAULT_PORT
    if raw.isascii() and raw.isdigit() and 1 <= int(raw) <= 65535:
        return int(raw)
    raise SystemExit(
        f"FLASK_RUN_PORT is {raw!r}, which is not a port number between "
        f"1 and 65535."
    )


def main() -> None:
    """Create the Flask app and run the development server."""
    port = resolve_port()
    app = create_app()
    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
