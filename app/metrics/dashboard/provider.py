"""MetricsProvider Protocol and active-provider resolver.

Authority: BUILD-PLAN §5 Milestone 13, Block 2. The Protocol is the
swap point between the Block 2 mock provider and the real
MPXJ-backed provider that arrives with M14. Tests override
:func:`get_active_provider` via ``monkeypatch.setattr`` to inject
fakes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from app.contracts.dashboard_metrics import DashboardMetrics
from app.contracts.dashboard_series import DashboardSeries
from app.contracts.series_comparison import SeriesComparison

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from app.metrics.dashboard.parser_backed_provider import (
        ParserBackedMetricsProvider,
    )

# Process-lifetime singleton for the real provider. Its parse-once cache is
# an instance attribute, so it only survives across requests if the SAME
# instance is reused — hence the memoisation here (the Protocol documents
# "one instance is fine for the lifetime of a Flask app"). The mock is
# cheap and intentionally stays per-call. Sharing the real provider across
# sessions is safe: the cache key is (file_id, content_sha256) and file_id
# is a per-upload uuid4, so a cached parse can never be served to a
# different upload/session.
_real_provider: ParserBackedMetricsProvider | None = None


@runtime_checkable
class MetricsProvider(Protocol):
    """Public Protocol every dashboard metrics provider implements.

    Implementations are stateless from the view layer's perspective —
    one instance is fine for the lifetime of a Flask app. The mock
    provider is purely synthetic; the future real provider will own a
    cache that maps ``file_id`` to the parsed Schedule, but the
    Protocol surface stays identical so the view layer never needs to
    know which provider is active.
    """

    def is_available(self) -> bool:
        """Return ``True`` iff this provider can compute real metrics.

        Mock providers return ``False`` so the view layer can render
        the "MOCK DATA" banner. The future real provider returns
        ``True`` once MPXJ/Java are installed and the file parses.
        """
        ...

    def metrics_for(
        self,
        *,
        file_id: str,
        original_filename: str,
    ) -> DashboardMetrics:
        """Return a fully-validated :class:`DashboardMetrics`.

        The provider trusts its inputs once they pass format
        validation; the view layer is responsible for verifying
        ``file_id`` belongs to the active session before calling this
        method.

        Raises
        ------
        ValueError
            On malformed ``file_id`` (non-hex, wrong length).
        FileNotFoundError
            Reserved for the real provider when the on-disk file is
            missing. The mock provider never raises this — it does
            not consult the FileStore.
        """
        ...

    def metrics_for_many(
        self,
        files: Sequence[tuple[str, str]],
    ) -> DashboardSeries:
        """Return one status-date-ordered :class:`DashboardSeries`.

        ``files`` is the ordered ``(file_id, original_filename)``
        sequence for the current session. The real provider parses each
        upload and isolates per-file failures; the mock provider wraps
        its synthetic single-file metrics in a snapshot per file. Either
        way the result is a single ordered series so the multi-file view
        layer never needs to know which provider is active.
        """
        ...

    def series_comparison_for_many(
        self,
        files: Sequence[tuple[str, str]],
    ) -> SeriesComparison:
        """Return one pair-analysed :class:`SeriesComparison`.

        ``files`` is the ordered ``(file_id, original_filename)``
        sequence for the current session — the same input
        :meth:`metrics_for_many` takes. Pairs are consecutive
        status-date windows per BUILD-PLAN §2.9: snapshots are ordered
        by status date and paired consecutively, with Period A as the
        earlier snapshot (the but-for reference). The real provider
        reuses its parse-once cache and delegates pairing to the
        snapshot-pair engine; the mock provider emits a deterministic
        presentation fixture. Either way the result is a single
        contract-valid series so the pair view layer never needs to
        know which provider is active.
        """
        ...


def get_active_provider() -> MetricsProvider:
    """Return the currently active provider.

    Defaults to :class:`MockMetricsProvider`. The opt-in real pipeline is
    selected only when :meth:`app.config.Config.is_real_parser_enabled`
    is on (env ``SCHEDULE_PARSER_ENABLED``, default OFF) AND the
    parser-backed provider reports :meth:`is_available` on this host
    (Windows + ``win32com``); otherwise the mock is returned. The flag
    being unset therefore preserves the prior behavior exactly. Tests
    override this via ``monkeypatch.setattr``.

    The real provider is memoised for the process lifetime so its
    parse-once cache actually survives across requests (a fresh instance
    per call would reset the cache every page load, defeating its
    purpose). The mock provider is stateless and returned per-call.
    """
    from app.config import Config
    from app.metrics.dashboard.mock_provider import MockMetricsProvider

    if Config.is_real_parser_enabled():
        from app.metrics.dashboard.parser_backed_provider import (
            ParserBackedMetricsProvider,
        )

        global _real_provider
        if _real_provider is None:
            _real_provider = ParserBackedMetricsProvider()
        if _real_provider.is_available():
            return _real_provider
    return MockMetricsProvider()


def forget_uploads(file_ids: Iterable[str]) -> None:
    """Drop what the real provider read from uploads that were deleted.

    Every route that deletes an upload calls this, after deleting it.
    """
    if _real_provider is not None:
        _real_provider.forget(file_ids)


__all__ = [
    "MetricsProvider",
    "forget_uploads",
    "get_active_provider",
]
