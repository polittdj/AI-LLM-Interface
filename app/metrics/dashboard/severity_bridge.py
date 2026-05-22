"""Engine ``Severity`` → contract ``MetricSeverity`` bridge.

M14 Block 1 AC #3. The dashboard contract (``MetricSeverity``,
lowercase values) must render the engine-side ``Severity.ERROR``
state (uppercase values) emitted by the dashboard dispatch provider.

The mapping is NAME-based, declared as an explicit table rather than
derived from ``.value`` strings: the two enums share member names but
NOT value casing (engine ``"PASS"`` vs contract ``"pass"``), so a
``.value`` coercion would couple the contracts by coincidence. The
table is total over ``Severity``; an unmapped member raises so a new
engine severity cannot silently render as the wrong tier.

``MetricSeverity.NOT_APPLICABLE`` is intentionally absent: it is a
contract-only state for missing-input cards and is never produced
from an engine ``Severity``.
"""

from app.contracts.dashboard_metrics import MetricSeverity
from app.metrics.base import Severity

_SEVERITY_TO_METRIC_SEVERITY: dict[Severity, MetricSeverity] = {
    Severity.PASS: MetricSeverity.PASS,
    Severity.WARN: MetricSeverity.WARN,
    Severity.FAIL: MetricSeverity.FAIL,
    Severity.ERROR: MetricSeverity.ERROR,
}


def severity_to_metric_severity(severity: Severity) -> MetricSeverity:
    """Map an engine ``Severity`` to its contract ``MetricSeverity``.

    Raises:
        ValueError: if ``severity`` has no mapping (a new engine
            ``Severity`` member added without updating the table).
    """
    try:
        return _SEVERITY_TO_METRIC_SEVERITY[severity]
    except KeyError as exc:
        raise ValueError(
            f"No MetricSeverity mapping for engine Severity.{severity.name}"
        ) from exc
