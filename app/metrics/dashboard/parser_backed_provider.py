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

import collections
import re
import sys
import threading
from concurrent.futures import Future
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from app.contracts.dashboard_metrics import DashboardMetrics
from app.contracts.dashboard_series import DashboardSeries, ScheduleSnapshot
from app.parsers.exceptions import (
    COMUnavailableError,
    MPOpenError,
    ReadRefusedError,
    reason_of,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from app.contracts.series_comparison import SeriesComparison
    from app.contracts.uploaded_file import UploadedFile
    from app.engine.result import CPMResult
    from app.models.schedule import Schedule
    from app.storage.file_store import FileStore

    _Analysis = tuple[datetime | None, DashboardMetrics, Schedule, CPMResult]

__all__ = ["ParserBackedMetricsProvider", "failure_message"]

# Same shape the mock provider and the session/storage layers enforce: a
# 32-char lowercase-hex UUID4 ``.hex``. Re-validated here so a malformed
# id is rejected with the mock's exact ValueError contract.
_FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")

# Per-snapshot advisory recorded when a file has no status date (or failed
# to parse) and therefore cannot be placed on the status-date timeline.
_NO_STATUS_DATE_WARNING = (
    "This schedule reports no status date; its snapshot is ordered last "
    "in the series."
)

# Upper bound on the parse-once cache. The provider is a process-lifetime
# singleton (see app.metrics.dashboard.provider._real_provider), so an
# unbounded cache would grow for the life of the process as new uploads
# are analysed. The cache is an LRU OrderedDict capped at this many
# entries; the least-recently-used (file_id, content_sha256) pair is
# evicted once the cap is exceeded. A cached Schedule's bytes are never
# persisted — eviction simply drops the in-memory entry.
_MAX_PARSE_CACHE_ENTRIES = 64


def failure_message(exc: Exception) -> str:
    """Render an exception as a neutral, CUI-safe failure reason.

    Except for a :class:`ReadRefusedError`, NEVER interpolates ``str(exc)``
    or any filesystem path into the analyst-surfaced
    ``ScheduleSnapshot.error``: the COM parser is handed the absolute
    ``.mpp`` path, so its exception text — and a ``FileNotFoundError``'s —
    can carry that path (and potentially other local detail). Only the
    exception *category* and a parser error's ``reason``, which carries
    neither (never its message), reach ``error``
    (cui-compliance-constraints §§2a, 2b; CLAUDE.md §8).
    Full detail, if ever needed, is the parser's own local-only concern.
    """
    if isinstance(exc, ReadRefusedError):
        # Fixed sentences written for the analyst: they say what to do,
        # and carry no path and no file content.
        return str(exc)
    reason = reason_of(exc)
    because = f": {reason}" if reason else ""
    if isinstance(exc, COMUnavailableError):
        return (
            "This schedule was not read. A .mpp file is read through Microsoft "
            f"Project, and this tool could not start it on this computer{because}."
        )
    if isinstance(exc, MPOpenError):
        return (
            "This schedule was not read. Microsoft Project would not open it"
            f"{because}."
        )
    if isinstance(exc, FileNotFoundError):
        return "The uploaded file could not be located in local storage."
    if isinstance(exc, ValueError):
        return "The file reference was rejected as malformed."
    return f"The schedule could not be parsed or analysed{because} ({type(exc).__name__})."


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
        # In-memory parse-once cache shared by metrics_for_many and
        # series_comparison_for_many. Keyed by (file_id, content_sha256)
        # so identical bytes re-analysed in a later call — by EITHER
        # method, in either call order — reuse the result. Each entry
        # carries the full per-file analysis (status date, dashboard
        # metrics, parsed Schedule, CPM result): the snapshot path
        # consumes the first two, the pair-analysis path the last two.
        # An LRU OrderedDict bounded at _MAX_PARSE_CACHE_ENTRIES (the
        # provider is a process-lifetime singleton, so a plain dict
        # would grow without limit). NEVER persisted to disk — the
        # parsed Schedule stays local and in-memory per
        # cui-compliance-constraints §§2a, 2c.
        self._parse_cache: collections.OrderedDict[
            tuple[str, str],
            tuple[datetime | None, DashboardMetrics, Schedule, CPMResult],
        ] = collections.OrderedDict()
        # The server answers on several threads. The lock guards the cache
        # and the table of reads under way, by upload and display name: a
        # page reloaded while it loads waits for the first read, and shares
        # its result or its failure, instead of starting Microsoft Project
        # again.
        self._lock = threading.Lock()
        self._reading: dict[tuple[str, str, str], Future[_Analysis]] = {}

    def forget(self, file_ids: Iterable[str]) -> None:
        """Drop everything read from these uploads.

        A parsed schedule is as sensitive as its file and may not outlive it
        (``cui-compliance-constraints §2c``). **Delete the files first**: a
        read still running keeps its result only if its file is still there.
        """
        gone = set(file_ids)
        with self._lock:
            for key in [k for k in self._parse_cache if k[0] in gone]:
                del self._parse_cache[key]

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
        file_store, session_id_getter, parse_fn, compute_fn, build_fn = (
            self._resolve_pipeline()
        )
        session_id = session_id_getter()
        # Through the parse-once cache: a read starts Microsoft Project, so
        # reloading the page must not start another.
        _status_date, metrics, _schedule, _cpm_result = self._analysed_for_one(
            file_id=file_id,
            original_filename=original_filename,
            file_store=file_store,
            records=file_store.list_for_session(session_id),
            session_id=session_id,
            parse_fn=parse_fn,
            compute_fn=compute_fn,
            build_fn=build_fn,
        )
        return metrics

    def metrics_for_many(
        self,
        files: Sequence[tuple[str, str]],
    ) -> DashboardSeries:
        """Analyse several uploads into one status-date-ordered series.

        ``files`` is the ordered ``(file_id, original_filename)`` sequence
        for the current session. Each file is resolved and parsed exactly
        as :meth:`metrics_for` does, with two additions:

        * **Parse-once cache.** A successful ``(status_date, metrics)``
          pair is memoised on the provider instance keyed by
          ``(file_id, content_sha256)``, so re-analysing the same bytes in
          a later call reuses the result instead of re-parsing.
        * **Per-file error isolation.** A file that fails to
          parse / compute / build does not abort the batch: it yields a
          :class:`ScheduleSnapshot` with ``metrics=None`` and the failure
          reason in ``error``, and the series is still returned.

        Snapshots are ordered earliest -> latest by ``status_date``;
        snapshots with no status date (including failures) are ordered
        last and carry an ``ordering_warning``. Ties on ``status_date``
        break deterministically by ``(original_filename, file_id)``.

        Returns:
            A :class:`DashboardSeries` with one snapshot per file.
        """
        file_store, session_id_getter, parse_fn, compute_fn, build_fn = (
            self._resolve_pipeline()
        )
        session_id = session_id_getter()
        records = file_store.list_for_session(session_id)

        snapshots = [
            self._snapshot_for_one(
                file_id=file_id,
                original_filename=original_filename,
                file_store=file_store,
                records=records,
                session_id=session_id,
                parse_fn=parse_fn,
                compute_fn=compute_fn,
                build_fn=build_fn,
            )
            for file_id, original_filename in files
        ]

        return DashboardSeries(
            snapshots=tuple(self._order_snapshots(snapshots)),
            generated_at=datetime.now(tz=UTC),
            file_count=len(files),
            warnings=tuple(self._batch_warnings(snapshots)),
        )

    def series_comparison_for_many(
        self,
        files: Sequence[tuple[str, str]],
    ) -> SeriesComparison:
        """Pair-analyse several uploads over the snapshot-pair engine.

        ``files`` is the ordered ``(file_id, original_filename)``
        sequence for the current session — the same input
        :meth:`metrics_for_many` takes. Pairs are consecutive
        status-date windows per BUILD-PLAN §2.9; Period A = earlier
        snapshot. Each file resolves through the SAME parse-once cache
        path :meth:`metrics_for_many` uses — one parse per
        ``(file_id, content_sha256)`` across both methods, in either
        call order — and the analysed snapshots are handed in input
        order to
        :func:`app.engine.series_analysis.analyze_consecutive_pairs`
        with the default Focus Point anchor and comparator options. The
        engine owns status-date sorting, exclusion of undated
        snapshots, and series-level warnings.

        Per-file isolation: a file whose resolution, parse, CPM, or
        metrics build raises is omitted from the engine's item list —
        its failure stays visible through :meth:`metrics_for_many`'s
        per-snapshot ``error`` path, and nothing from the exception
        reaches any string emitted here (CUI error-string hygiene).

        Returns:
            A :class:`SeriesComparison` over the consecutive windows.
        """
        # Deferred to call time like the engine imports in the
        # _default_* resolvers: keeps this module importable without
        # touching the engine package init at import time.
        from app.engine.series_analysis import (
            SeriesAnalysisItem,
            analyze_consecutive_pairs,
        )

        file_store, session_id_getter, parse_fn, compute_fn, build_fn = (
            self._resolve_pipeline()
        )
        session_id = session_id_getter()
        records = file_store.list_for_session(session_id)

        items: list[SeriesAnalysisItem] = []
        for file_id, original_filename in files:
            try:
                _status_date, _metrics, schedule, cpm_result = (
                    self._analysed_for_one(
                        file_id=file_id,
                        original_filename=original_filename,
                        file_store=file_store,
                        records=records,
                        session_id=session_id,
                        parse_fn=parse_fn,
                        compute_fn=compute_fn,
                        build_fn=build_fn,
                    )
                )
            except Exception:
                # Broad by design — the same per-file isolation
                # philosophy as metrics_for_many: one bad file must not
                # abort the batch. The failure is already surfaced
                # (sanitised) by the per-snapshot error path, so the
                # exception is dropped here without recording even its
                # class name into the emitted series.
                continue
            items.append(
                SeriesAnalysisItem(
                    file_id=file_id,
                    original_filename=original_filename,
                    schedule=schedule,
                    cpm_result=cpm_result,
                )
            )

        return analyze_consecutive_pairs(items)

    def _resolve_pipeline(
        self,
    ) -> tuple[
        FileStore,
        Callable[[], str],
        Callable[[str], Schedule],
        Callable[..., CPMResult],
        Callable[..., DashboardMetrics],
    ]:
        """Resolve the five injected dependencies, mirroring :meth:`metrics_for`.

        Each defaults lazily to the live-app construction exactly as
        :meth:`metrics_for` resolves them, so the batch path and the
        single-file path share identical wiring — without this method
        modifying :meth:`metrics_for` itself.
        """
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
        return file_store, session_id_getter, parse_fn, compute_fn, build_fn

    def _snapshot_for_one(
        self,
        *,
        file_id: str,
        original_filename: str,
        file_store: FileStore,
        records: list[UploadedFile],
        session_id: str,
        parse_fn: Callable[[str], Schedule],
        compute_fn: Callable[..., CPMResult],
        build_fn: Callable[..., DashboardMetrics],
    ) -> ScheduleSnapshot:
        """Resolve, parse (or reuse the cache), and snapshot one file.

        Any failure — malformed id, missing record, absent path, or a
        raising parse / compute / build — is caught and rendered as a
        failure snapshot (``metrics=None`` + ``error``) so a single bad
        file never aborts the batch.
        """
        try:
            status_date, metrics, _schedule, _cpm_result = self._analysed_for_one(
                file_id=file_id,
                original_filename=original_filename,
                file_store=file_store,
                records=records,
                session_id=session_id,
                parse_fn=parse_fn,
                compute_fn=compute_fn,
                build_fn=build_fn,
            )

            # Build the success snapshot INSIDE the try so a construction
            # fault (e.g. a non-datetime / tz-naive status_date from a
            # misbehaving parser) is isolated as a per-file failure below,
            # never aborting the rest of the batch.
            return ScheduleSnapshot(
                file_id=file_id,
                original_filename=original_filename,
                status_date=status_date,
                metrics=metrics,
                error=None,
                ordering_warning=(
                    _NO_STATUS_DATE_WARNING if status_date is None else None
                ),
            )
        except Exception as exc:
            # Broad by design: per-file isolation is the contract for a
            # batch — one bad file must not abort the others. The reason is
            # sanitised (failure_message) so no path / CUI reaches the analyst.
            return ScheduleSnapshot(
                file_id=file_id,
                original_filename=original_filename,
                status_date=None,
                metrics=None,
                error=failure_message(exc),
                ordering_warning=_NO_STATUS_DATE_WARNING,
            )

    def _analysed_for_one(
        self,
        *,
        file_id: str,
        original_filename: str,
        file_store: FileStore,
        records: list[UploadedFile],
        session_id: str,
        parse_fn: Callable[[str], Schedule],
        compute_fn: Callable[..., CPMResult],
        build_fn: Callable[..., DashboardMetrics],
    ) -> tuple[datetime | None, DashboardMetrics, Schedule, CPMResult]:
        """Validate, resolve, and analyse one file via the parse-once cache.

        The single analysis path shared by :meth:`metrics_for_many`
        (which consumes the status date and metrics) and
        :meth:`series_comparison_for_many` (which consumes the parsed
        Schedule and CPM result): one cache, one parse per
        ``(file_id, content_sha256)``, whichever method runs first.
        Raises on any failure — each caller owns its own isolation
        shape (failure snapshot vs. omission from the pair items).
        """
        if not isinstance(file_id, str) or not _FILE_ID_RE.match(file_id):
            raise ValueError(
                "file_id must be a 32-character lowercase hex string."
            )
        if not isinstance(original_filename, str) or not original_filename:
            raise ValueError(
                "original_filename must be a non-empty string."
            )

        record = next((r for r in records if r.file_id == file_id), None)
        if record is None:
            raise FileNotFoundError(
                f"no uploaded file matches file_id {file_id} in the "
                f"active session"
            )

        # Mirror metrics_for's on-disk layout exactly:
        # <upload_root>/<session_id>/<file_id>.mpp.
        mpp_path = file_store.upload_root / session_id / record.stored_filename
        cache_key = (file_id, record.content_sha256)
        reading_key = (*cache_key, original_filename)
        with self._lock:
            cached = self._parse_cache.get(cache_key)
            # Reuse the cache only when the display filename also matches:
            # the cached DashboardMetrics embeds original_filename, so a
            # re-analysis under a different display name must rebuild rather
            # than serve a result whose metrics carry the stale name.
            if cached is not None and cached[1].original_filename == original_filename:
                # LRU: a reused entry is now most-recently-used, so it
                # survives eviction ahead of colder entries.
                self._parse_cache.move_to_end(cache_key)
                return cached
            under_way = self._reading.get(reading_key)
            if under_way is None:
                mine: Future[_Analysis] = Future()
                self._reading[reading_key] = mine
        if under_way is not None:
            return under_way.result()

        try:
            if not mpp_path.exists():
                # Path-free on purpose — never surface the absolute
                # on-disk path (see failure_message / CLAUDE.md §8).
                raise FileNotFoundError(
                    "the uploaded .mpp is missing from local storage"
                )
            schedule = parse_fn(str(mpp_path))
            cpm_result = compute_fn(schedule)
            metrics = build_fn(
                file_id=file_id,
                original_filename=original_filename,
                schedule=schedule,
                cpm_result=cpm_result,
            )
        except BaseException as exc:
            # Whoever waited gets this failure; whoever asks later tries again.
            with self._lock:
                del self._reading[reading_key]
            mine.set_exception(exc)
            raise
        entry = (schedule.status_date, metrics, schedule, cpm_result)
        with self._lock:
            del self._reading[reading_key]
            # A read takes minutes. If the upload was deleted meanwhile, its
            # contents are not kept.
            if mpp_path.exists():
                self._parse_cache[cache_key] = entry
                # LRU: mark this entry most-recently-used (a re-write of an
                # existing key keeps its old slot otherwise), then evict the
                # oldest entries while over capacity so the singleton's cache
                # stays bounded.
                self._parse_cache.move_to_end(cache_key)
                while len(self._parse_cache) > _MAX_PARSE_CACHE_ENTRIES:
                    self._parse_cache.popitem(last=False)
        mine.set_result(entry)
        return entry

    @staticmethod
    def _order_snapshots(
        snapshots: list[ScheduleSnapshot],
    ) -> list[ScheduleSnapshot]:
        """Order earliest -> latest by status_date; undated snapshots last.

        Dated snapshots sort by ``status_date`` then break ties
        deterministically by ``(original_filename, file_id)``. Undated
        snapshots (``status_date is None``, including failures) are placed
        after every dated one, themselves ordered by
        ``(original_filename, file_id)`` for determinism.
        """
        dated = [s for s in snapshots if s.status_date is not None]
        undated = [s for s in snapshots if s.status_date is None]
        dated.sort(
            key=lambda s: (s.status_date, s.original_filename, s.file_id)
        )
        undated.sort(key=lambda s: (s.original_filename, s.file_id))
        return dated + undated

    @staticmethod
    def _batch_warnings(snapshots: list[ScheduleSnapshot]) -> list[str]:
        """Batch-level advisories: counts of failed and undated files."""
        warnings: list[str] = []
        failed = sum(1 for s in snapshots if s.metrics is None)
        if failed:
            warnings.append(
                f"{failed} file(s) failed to parse or analyse and were "
                f"ordered last; see each snapshot's error."
            )
        # Count only genuinely-undated successes: a failed file is already
        # reported by the "failed" advisory above, so excluding it here
        # avoids counting the same file twice.
        undated = sum(
            1 for s in snapshots if s.status_date is None and s.metrics is not None
        )
        if undated:
            warnings.append(
                f"{undated} file(s) reported no status date and were "
                f"ordered last."
            )
        return warnings
