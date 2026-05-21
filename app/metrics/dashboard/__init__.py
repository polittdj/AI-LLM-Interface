"""Executive Dashboard metrics-provider layer (M13 Block 2).

The dashboard provider returns a fully-validated
:class:`app.contracts.dashboard_metrics.DashboardMetrics` for a single
uploaded file. Block 2 ships a *mock* provider only — the real
MPXJ/Java parser is a later milestone (M14 territory). The mock
provider is permanent test infrastructure: when the real parser
lands, ``get_active_provider`` will consult Config and return either
the mock or real provider based on parser availability.

Public entrypoints:

* :class:`MetricsProvider` — Protocol contract every provider
  implements.
* :class:`MockMetricsProvider` — deterministic mock provider used
  for Block 2 UI verification.
* :func:`get_active_provider` — module-level resolver consumed by the
  view layer; tests override via monkeypatch.
* :class:`RealMetricsProvider` — parser-independent dispatcher (M13b
  Block 1a) that runs all 14 DCMA metrics over a constructed Schedule
  plus optional CPMResult. Distinct from the :class:`MetricsProvider`
  Protocol surface; the two coexist.
"""

from app.metrics.dashboard.mock_provider import MockMetricsProvider
from app.metrics.dashboard.provider import MetricsProvider, get_active_provider
from app.metrics.dashboard.real_provider import RealMetricsProvider

__all__ = [
    "MetricsProvider",
    "MockMetricsProvider",
    "get_active_provider",
    "RealMetricsProvider",
]
