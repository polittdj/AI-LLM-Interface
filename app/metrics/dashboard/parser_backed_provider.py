"""Parser-backed dashboard metrics provider — the opt-in real pipeline.

Authority: BUILD-PLAN §5 Milestone 13/14. This is the real-data
counterpart to
:class:`app.metrics.dashboard.mock_provider.MockMetricsProvider`. It
satisfies the :class:`app.metrics.dashboard.provider.MetricsProvider`
Protocol and — when selected by
:meth:`app.config.Config.is_real_parser_enabled` (env
``SCHEDULE_PARSER_ENABLED``, default OFF) — feeds a *real* parsed
:class:`~app.models.schedule.Schedule` through the CPM engine and the
pure-core
:func:`~app.metrics.dashboard.real_metrics_builder.build_dashboard_metrics`.

Wiring discipline
=================

* The Protocol, the mock provider, ``/upload``, and the views are left
  untouched. Only
  :func:`app.metrics.dashboard.provider.get_active_provider` learns to
  return this provider, and only when the flag is on AND
  :meth:`is_available` is true; otherwise the dashboard stays on the mock.
* Every dependency is constructor-injected (file store, session-id
  getter, parse / compute / build callables) so the unit tests drive the
  whole pipeline with a stub parser and a ``tmp_path`` file store — no
  Flask request context, no COM, no MS Project.
* Defaults resolve lazily inside :meth:`metrics_for`, never at import or
  construction time. The default file store is the SAME construction the
  live app uses for ``/upload`` and the dashboard view —
  ``FileStore(current_app.config["UPLOAD_ROOT"])`` — and the default
  session-id getter is the SAME
  :func:`app.sessions.upload_session.get_session_id` those routes call,
  so this provider resolves an upload to exactly the on-disk path the app
  wrote it to. ``win32com`` is imported only inside :meth:`is_available`,
  so the module imports cleanly on non-Windows / in CI.

CUI posture: parsing stays local (``cui-compliance-constraints §§2a,
2b``); no schedule bytes or task content are logged from this module.
"""

from __future__ import annotations

import re
import sys
from typing import TYPE_CHECKING

from app.contracts.dashboard_metrics import DashboardMetrics

if TYPE_CHECKING:
    from collections.abc import Callable

    from app.engine.result import CPMResult
    from app.models.schedule import Schedule
    from app.storage.file_store import FileStore

__all__ = ["ParserBackedMetricsProvider"]

# Same shape the mock provider and the session/storage layers enforce: a
# 32-char lowercase-hex UUID4 ``.hex``. Re-validated here so a malformed
# id is rejected with the mock's exact ValueError contract.
_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _default_file_store() -> FileStore:
    """Build the file store exactly as the live app does.

    Mirrors the private ``_file_store()`` helper in both
    :mod:`app.web.upload_routes` and :mod:`app.web.dashboard_view`:
    ``FileStore(current_app.config["UPLOAD_ROOT"])``. Requires an active
    Flask app context, so it is only ever called from
    :meth:`ParserBackedMetricsProvider.metrics_for` (i.e. within a request).
    """
    from flask import current_app

    from app.storage.file_store import FileStore

    return FileStore(current_app.config["UPLOAD_ROOT"])


def _default_session_id_getter() -> Callable[[], str]:
    """Return the live app's session-id helper (called per request)."""
    from app.sessions.upload_session import get_session_id

    return get_session_id


def _default_parse_fn() -> Callable[[str], Schedule]:
    """Return the default parser — COM-automation :func:`parse_mpp`."""
    from app.parsers.com_parser import parse_mpp

    return parse_mpp


def _default_compute_fn() -> Callable[..., CPMResult]:
    """Return the default CPM runner — :func:`compute_cpm` (engine defaults)."""
    from app.engine.cpm import compute_cpm

    return compute_cpm


def _default_build_fn() -> Callable[..., DashboardMetrics]:
    """Return the default builder — pure-core :func:`build_dashboard_metrics`."""
    from app.metrics.dashboard.real_metrics_builder import build_dashboard_metrics

    return build_dashboard_metrics


class ParserBackedMetricsProvider:
    """Real-data :class:`MetricsProvider`: parse -> CPM -> dashboard metrics.

    All five dependencies are optional constructor injections, which makes
    the pipeline testable end-to-end without Flask or COM. Each defaults
    lazily to the live-app construction inside :meth:`metrics_for`;
    constructing the provider only stashes the overrides, so it is safe to
    build one outside a request context — as :func:`get_active_provider`
    does before probing :meth:`is_available`.
    """

    def __init__(
        self,
        *,
        file_store: FileStore | None = None,
        session_id_getter: Callable[[], str] | None = None,
        parse_fn: Callable[[str], Schedule] | None = None,
        compute_fn: Callable[..., CPMResult] | None = None,
        build_fn: Callable[..., DashboardMetrics] | None = None,
    ) -> None:
        self._file_store = file_store
        self._session_id_getter = session_id_getter
        self._parse_fn = parse_fn
        self._compute_fn = compute_fn
        self._build_fn = build_fn

    def is_available(self) -> bool:
        """Return ``True`` iff real COM parsing is possible on this host.

        True only when running on Windows (``sys.platform == "win32"``)
        AND ``import win32com.client`` succeeds. The ``win32com`` import is
        guarded and local so this module stays importable on non-Windows /
        in CI. This does NOT verify that MS Project itself is installed or
        licensed — that only surfaces when a parse is actually attempted
        (see :func:`app.parsers.com_parser.parse_mpp`).
        """
        if sys.platform != "win32":
            return False
        try:
            import win32com.client  # noqa: F401
        except ImportError:
            return False
        return True

    def metrics_for(
        self,
        *,
        file_id: str,
        original_filename: str,
    ) -> DashboardMetrics:
        """Parse the upload for ``file_id`` and build its dashboard metrics.

        Raises:
            ValueError: ``file_id`` is not 32-char lowercase hex (mirrors
                the mock provider's contract), or ``original_filename`` is
                empty.
            FileNotFoundError: no uploaded record matches ``file_id`` in the
                active session, or the resolved ``.mpp`` path is absent.
        """
        if not isinstance(file_id, str) or not _FILE_ID_RE.match(file_id):
            raise ValueError(
                "file_id must be a 32-character lowercase hex string."
            )
        if not isinstance(original_filename, str) or not original_filename:
            raise ValueError("original_filename must be a non-empty string.")

        file_store = (
            self._file_store
            if self._file_store is not None
            else _default_file_store()
        )
        session_id_getter = (
            self._session_id_getter
            if self._session_id_getter is not None
            else _default_session_id_getter()
        )
        parse_fn = (
            self._parse_fn if self._parse_fn is not None else _default_parse_fn()
        )
        compute_fn = (
            self._compute_fn
            if self._compute_fn is not None
            else _default_compute_fn()
        )
        build_fn = (
            self._build_fn if self._build_fn is not None else _default_build_fn()
        )

        session_id = session_id_getter()
        records = file_store.list_for_session(session_id)
        record = next((r for r in records if r.file_id == file_id), None)
        if record is None:
            raise FileNotFoundError(
                f"no uploaded file matches file_id {file_id} in the active session"
            )

        # Mirror FileStore's own on-disk layout exactly:
        # <upload_root>/<session_id>/<stored_filename>, where
        # stored_filename is "<file_id>.mpp" (see FileStore.save and
        # FileStore._session_dir). Reconstructing it here — rather than
        # reaching for a private accessor — keeps the storage layout
        # single-sourced on FileStore's public surface.
        mpp_path = file_store.upload_root / session_id / record.stored_filename
        if not mpp_path.exists():
            raise FileNotFoundError(str(mpp_path))

        schedule = parse_fn(str(mpp_path))
        cpm_result = compute_fn(schedule)
        # BACKLOG: cache parsed Schedule by file_id
        return build_fn(
            file_id=file_id,
            original_filename=original_filename,
            schedule=schedule,
            cpm_result=cpm_result,
        )
