"""Real metrics dispatch provider (M13b Block 1a, §2.26).

Parser-independent. Accepts a constructed :class:`Schedule` plus an
optional :class:`CPMResult` and dispatches to all 14 DCMA ``run_*``
metric functions, returning a ``dict[str, MetricResult]`` keyed by the
canonical identifiers ``"DCMA-1"`` … ``"DCMA-14"``.

Distinct from :class:`app.metrics.dashboard.provider.MetricsProvider`
(the Protocol the view layer consumes) — the two coexist. M14 will wire
a parser-backed provider that consumes :class:`RealMetricsProvider`;
Block 1a ships against synthetic fixtures only.

Error-surfacing contract (§2.26): a metric that raises a *declared*
:class:`~app.metrics.exceptions.MetricError` (e.g.
:class:`~app.metrics.exceptions.MissingCPMResultError` when a
CPM-consuming metric receives ``cpm_result=None``) is surfaced as a
:class:`Severity.ERROR` :class:`MetricResult` rather than aborting the
dispatch. A metric that raised never constructed its own
:class:`ThresholdConfig`, so the provider owns the error-state
default-threshold table (:data:`RealMetricsProvider._DEFAULT_THRESHOLDS`)
and stamps the protocol-default threshold onto the error result.
Undeclared exceptions (anything that is not a ``MetricError``)
propagate unchanged — the provider never wraps them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.engine.result import CPMResult
from app.metrics.base import MetricResult, Severity, ThresholdConfig
from app.metrics.baseline_execution_index import run_bei
from app.metrics.critical_path_length_index import run_cpli
from app.metrics.critical_path_test import run_critical_path_test
from app.metrics.exceptions import MetricError
from app.metrics.hard_constraints import run_hard_constraints
from app.metrics.high_duration import run_high_duration
from app.metrics.high_float import run_high_float
from app.metrics.invalid_dates import run_invalid_dates
from app.metrics.lags import run_lags
from app.metrics.leads import run_leads
from app.metrics.logic import run_logic
from app.metrics.missed_tasks import run_missed_tasks
from app.metrics.negative_float import run_negative_float
from app.metrics.relationship_types import run_relationship_types
from app.metrics.resources import run_resources
from app.models.schedule import Schedule

__all__ = ["RealMetricsProvider"]


@dataclass(frozen=True, slots=True)
class _MetricSpec:
    """One row of the 14-metric dispatch table."""

    metric_id: str
    metric_name: str
    runner: Callable[..., MetricResult]
    needs_cpm: bool
    default_threshold: ThresholdConfig


class RealMetricsProvider:
    """Dispatches all 14 DCMA metrics over a Schedule + optional CPMResult."""

    # The four metrics whose ``run_*`` signature takes ``cpm_result``
    # (High Float, Negative Float, Critical Path Test, CPLI). Single
    # source of truth for the dispatch arity; ``_MetricSpec.needs_cpm``
    # is materialised from membership here.
    _CPM_REQUIRED_IDS = frozenset({"DCMA-6", "DCMA-7", "DCMA-12", "DCMA-13"})

    # Canonical metric names, verified against each module's
    # ``_METRIC_NAME`` constant (§2.26 STEP 1 verification).
    _METRIC_NAMES: dict[str, str] = {
        "DCMA-1": "Missing Logic",
        "DCMA-2": "Leads",
        "DCMA-3": "Lags",
        "DCMA-4": "Relationship Types",
        "DCMA-5": "Hard Constraints",
        "DCMA-6": "High Float",
        "DCMA-7": "Negative Float",
        "DCMA-8": "High Duration",
        "DCMA-9": "Invalid Dates",
        "DCMA-10": "Resources",
        "DCMA-11": "Missed Tasks",
        "DCMA-12": "Critical Path Test",
        "DCMA-13": "Critical Path Length Index",
        "DCMA-14": "Baseline Execution Index",
    }

    # Provider-owned error-state default-threshold table (§2.26): a
    # metric that raised never built its own ThresholdConfig, so the
    # provider supplies the protocol default. Each entry is transcribed
    # from the corresponding ``run_*`` module's inline ThresholdConfig
    # construction (value/direction) and its ``_SOURCE_SKILL`` /
    # ``_SOURCE_DECM`` constants. ``is_overridden`` is False — these
    # are protocol defaults, not operator overrides.
    _DEFAULT_THRESHOLDS: dict[str, ThresholdConfig] = {
        "DCMA-1": ThresholdConfig(
            value=5.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.1",
            source_decm_row=(
                "06A204b (Guideline 6 row 32) — dangling logic / missing predecessors-successors"
            ),
        ),
        "DCMA-2": ThresholdConfig(
            value=0.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.2",
            source_decm_row=("06A205 (Guideline 6 row 33) — lag usage; leads scored at X/Y = 0%"),
        ),
        "DCMA-3": ThresholdConfig(
            value=5.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.3",
            source_decm_row=(
                "06A205a (Guideline 6 row 33) — lag usage; DECM X/Y ≤ 10%, DCMA X/Y ≤ 5%"
            ),
        ),
        "DCMA-4": ThresholdConfig(
            value=90.0,
            direction=">=",
            source_skill_section="dcma-14-point-assessment §4.4",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — FS Relationship %; threshold ≥ 90%"
            ),
        ),
        "DCMA-5": ThresholdConfig(
            value=5.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.5",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Hard Constraints "
                "(MSO/MFO/SNLT/FNLT per 09NOV09); threshold ≤ 5%"
            ),
        ),
        "DCMA-6": ThresholdConfig(
            value=5.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.6",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — High Float (total_slack > 44 WD); threshold ≤ 5%"
            ),
        ),
        "DCMA-7": ThresholdConfig(
            value=0.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.7",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Negative Float "
                "(total_slack < 0); threshold 0% (absolute)"
            ),
        ),
        "DCMA-8": ThresholdConfig(
            value=5.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.8",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — High Duration "
                "(remaining_duration > 44 WD); threshold ≤ 5%"
            ),
        ),
        "DCMA-9": ThresholdConfig(
            value=0.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.9",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Invalid Dates "
                "(9a forecast-before-status + 9b actual-after-status); "
                "threshold 0%"
            ),
        ),
        "DCMA-10": ThresholdConfig(
            value=0.0,
            direction="indicator-only",
            source_skill_section="dcma-14-point-assessment §4.10",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Resources "
                "(resource_count == 0); no pass/fail threshold published"
            ),
        ),
        "DCMA-11": ThresholdConfig(
            value=5.0,
            direction="<=",
            source_skill_section="dcma-14-point-assessment §4.11",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Missed Tasks "
                "(incomplete tasks with baseline_finish ≤ status_date); "
                "threshold ≤ 5%"
            ),
        ),
        "DCMA-12": ThresholdConfig(
            value=1.0,
            direction="structural-pass-fail",
            source_skill_section="dcma-14-point-assessment §4.12",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Critical Path Test "
                "(structural zero-slack chain; DECM does not publish a "
                "row, threshold is binary pass/fail per DCMA protocol)"
            ),
        ),
        "DCMA-13": ThresholdConfig(
            value=0.95,
            direction=">=",
            source_skill_section="dcma-14-point-assessment §4.13",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Critical Path Length "
                "Index (CPLI); threshold ≥ 0.95"
            ),
        ),
        "DCMA-14": ThresholdConfig(
            value=0.95,
            direction=">=",
            source_skill_section="dcma-14-point-assessment §4.14",
            source_decm_row=(
                "DECM sheet Metrics, Guideline 6 — Baseline Execution "
                "Index (BEI); threshold ≥ 0.95 (cumulative-hit "
                "definition per §4.14)"
            ),
        ),
    }

    def provide(
        self,
        schedule: Schedule,
        cpm_result: CPMResult | None,
        options: Any = None,
    ) -> dict[str, MetricResult]:
        """Dispatch all 14 DCMA metrics. Returns a dict keyed by "DCMA-N".

        Read-only on ``schedule`` and ``cpm_result`` (§2.13, §2.17 — the
        metric modules enforce the no-mutation invariant). A declared
        :class:`~app.metrics.exceptions.MetricError` surfaces as a
        :class:`Severity.ERROR` :class:`MetricResult`; undeclared
        exceptions propagate.
        """
        results: dict[str, MetricResult] = {}
        for spec in self._build_specs():
            try:
                if spec.needs_cpm:
                    result = spec.runner(schedule, cpm_result, options)
                else:
                    result = spec.runner(schedule, options)
            except MetricError as exc:
                result = self._error_result(spec, exc)
            results[spec.metric_id] = result
        return results

    def _build_specs(self) -> list[_MetricSpec]:
        """Build the dispatch table from the module-level ``run_*`` names.

        Reading the module globals here (rather than capturing them once)
        keeps the dispatch monkeypatch-friendly: a test that rebinds
        ``app.metrics.dashboard.real_provider.run_logic`` is picked up on
        the next :meth:`provide` call.
        """
        runners: list[tuple[str, Callable[..., MetricResult]]] = [
            ("DCMA-1", run_logic),
            ("DCMA-2", run_leads),
            ("DCMA-3", run_lags),
            ("DCMA-4", run_relationship_types),
            ("DCMA-5", run_hard_constraints),
            ("DCMA-6", run_high_float),
            ("DCMA-7", run_negative_float),
            ("DCMA-8", run_high_duration),
            ("DCMA-9", run_invalid_dates),
            ("DCMA-10", run_resources),
            ("DCMA-11", run_missed_tasks),
            ("DCMA-12", run_critical_path_test),
            ("DCMA-13", run_cpli),
            ("DCMA-14", run_bei),
        ]
        return [
            _MetricSpec(
                metric_id=metric_id,
                metric_name=self._METRIC_NAMES[metric_id],
                runner=runner,
                needs_cpm=metric_id in self._CPM_REQUIRED_IDS,
                default_threshold=self._DEFAULT_THRESHOLDS[metric_id],
            )
            for metric_id, runner in runners
        ]

    @staticmethod
    def _error_result(spec: _MetricSpec, exc: MetricError) -> MetricResult:
        """Build the Severity.ERROR result for a metric that raised."""
        return MetricResult(
            metric_id=spec.metric_id,
            metric_name=spec.metric_name,
            severity=Severity.ERROR,
            threshold=spec.default_threshold,
            numerator=0,
            denominator=0,
            offenders=(),
            computed_value=None,
            notes=(f"Metric {spec.metric_id} could not run: {type(exc).__name__}: {exc}"),
        )
