# ----------------------------------------------------------------------
# M14 Block 1 AC #3 — engine Severity -> contract MetricSeverity bridge.
#
# Test-first: severity_to_metric_severity does not exist yet, so this
# module fails on import until app/metrics/dashboard/severity_bridge.py
# is added in the next step. The converter maps by NAME (engine values
# are uppercase, contract values lowercase), so .value-equality is wrong.
# ----------------------------------------------------------------------

import pytest

from app.contracts.dashboard_metrics import MetricSeverity
from app.metrics.base import Severity
from app.metrics.dashboard.severity_bridge import severity_to_metric_severity


def test_every_severity_maps_to_a_valid_metric_severity() -> None:
    """Exhaustiveness: every engine Severity member maps to a
    MetricSeverity instance (total over list(Severity))."""
    for severity in Severity:
        result = severity_to_metric_severity(severity)
        assert isinstance(result, MetricSeverity)


@pytest.mark.parametrize(
    ("engine", "contract"),
    [
        (Severity.PASS, MetricSeverity.PASS),
        (Severity.WARN, MetricSeverity.WARN),
        (Severity.FAIL, MetricSeverity.FAIL),
        (Severity.ERROR, MetricSeverity.ERROR),
    ],
)
def test_explicit_name_based_mapping(
    engine: Severity, contract: MetricSeverity
) -> None:
    """Each engine member maps to the same-named contract member,
    matched by identity (catches a .value-equality implementation)."""
    assert severity_to_metric_severity(engine) is contract


def test_converter_never_emits_not_applicable() -> None:
    """NOT_APPLICABLE is a contract-only state for missing-input cards;
    the converter must never produce it from an engine Severity."""
    for severity in Severity:
        assert severity_to_metric_severity(severity) is not MetricSeverity.NOT_APPLICABLE
