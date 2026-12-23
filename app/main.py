"""Entry point for `python -m app.main`.

Boots the Flask development server on http://localhost:5000, or on the
port named by ``FLASK_RUN_PORT``, per BUILD-PLAN.md §5 M1 file-by-file
scope and AC2.

For production serving, use a WSGI server (gunicorn, waitress,
or similar) rather than Flask's built-in dev server. The dev
server is appropriate for local CUI-safe operation during
development and test.
"""

import os

from app import create_app
from app.documents.scratch import clear_abandoned

DEFAULT_PORT = 5000


def resolve_port() -> int:
    """The port to bind: ``FLASK_RUN_PORT`` when set, else 5000.

    ``app.run`` does not read that variable itself; only the ``flask``
    command does. The desktop launcher sets it from ``-Port``, so until
    2026-12-21 ``-Port 5001`` probed one port while the server bound
    another. A value that is not a port stops the start with a sentence
    rather than falling back to 5000, because a fallback reproduces the
    same mismatch in silence.
    """
    raw = os.environ.get("FLASK_RUN_PORT", "").strip()
    if not raw:
        return DEFAULT_PORT
    if not (raw.isascii() and raw.isdigit() and 1 <= int(raw) <= 65535):
        raise SystemExit(
            f"FLASK_RUN_PORT is {raw!r}, which is not a port number "
            f"between 1 and 65535."
        )
    return int(raw)


def main() -> None:
    """Create the Flask app and run the development server."""
    port = resolve_port()
    app = create_app()
    cleared = clear_abandoned()
    # Counted and not named: a copy has no name but a made-up one.
    if cleared.copies:
        print(
            f"Deleted {cleared.copies} temporary copies ({cleared.size:,} bytes) of "
            "files that were being read when Analyst AI was last stopped."
        )
    if cleared.kept:
        print(
            f"{cleared.kept} temporary copies from an earlier run could not be "
            "deleted, probably because Microsoft Project still has them open. It can "
            "be running without a window. After a restart of Windows, the next start "
            "of Analyst AI deletes them."
        )
    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
