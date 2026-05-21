"""Threshold-table parity guard for ``RealMetricsProvider`` — QA-1.

``RealMetricsProvider._DEFAULT_THRESHOLDS`` (the provider-owned
error-state default-threshold table, §2.26) is a hand-transcribed copy
of each metric module's inline :class:`ThresholdConfig`. The provider
stamps an entry from this table onto a :class:`Severity.ERROR` result
when a metric raises a declared :class:`MetricError` (the metric never
got far enough to build its own threshold).

Nothing in the success path links the two sources: a future edit to a
module's inline threshold (value, direction, or source citation) that
forgets to update the provider table would silently desynchronise the
ERROR-path default from the success-path threshold, and an export citing
the wrong threshold for an errored metric undermines forensic
defensibility (``dcma-14-point-assessment §6 Rule 1``).

This test freezes the parity invariant: for every one of the 14 DCMA
metrics, the threshold the *module* emits on a normal run must equal the
entry the *provider* would stamp on an error. The fixture is fully
synthetic (``cui-compliance-constraints §2e``); the ``assert no ERROR``
guard keeps the comparison from degenerating into a table-vs-itself
tautology.
"""

from __future__ import annotations

import pytest

from app.engine.result import CPMResult, TaskCPMResult
from app.metrics.base import Severity
from app.metrics.dashboard.real_provider import RealMetricsProvider
from app.models.calendar import Calendar
from app.models.relation import Relation
from app.models.schedule import Schedule
from app.models.task import Task

_CANONICAL_IDS = [f"DCMA-{i}" for i in range(1, 15)]


def _make_schedule_and_cpm() -> tuple[Schedule, CPMResult]:
    """Synthetic Schedule + CPMResult on which all 14 metrics run cleanly.

    Mirrors the provider unit-test fixture: a four-link chain plus
    start/finish milestones, with CPM slack populated so the
    CPM-consuming metrics (DCMA-6/7/12/13) read real content rather than
    erroring. No parsed .mpp data (``cui-compliance-constraints §2e``).
    """
    tasks = [
        Task(unique_id=100, task_id=100, name="Start", duration_minutes=0, is_milestone=True),
        Task(unique_id=1, task_id=1, name="T1", duration_minutes=480),
        Task(unique_id=2, task_id=2, name="T2", duration_minutes=480),
        Task(unique_id=3, task_id=3, name="T3", duration_minutes=480),
        Task(unique_id=200, task_id=200, name="Finish", duration_minutes=0, is_milestone=True),
    ]
    relations = [
        Relation(predecessor_unique_id=100, successor_unique_id=1),
        Relation(predecessor_unique_id=1, successor_unique_id=2),
        Relation(predecessor_unique_id=2, successor_unique_id=3),
        Relation(predecessor_unique_id=3, successor_unique_id=200),
    ]
    schedule = Schedule(
        project_calendar_hours_per_day=8.0,
        name="threshold_parity_fixture",
        tasks=tasks,
        relations=relations,
        calendars=[Calendar(name="Standard")],
    )
    cpm = CPMResult(
        tasks={
            100: TaskCPMResult(unique_id=100, total_slack_minutes=0),
            1: TaskCPMResult(unique_id=1, total_slack_minutes=0),
            2: TaskCPMResult(unique_id=2, total_slack_minutes=21125),
            3: TaskCPMResult(unique_id=3, total_slack_minutes=-480),
            200: TaskCPMResult(unique_id=200, total_slack_minutes=0),
        },
    )
    return schedule, cpm


@pytest.mark.parametrize("metric_id", _CANONICAL_IDS)
def test_default_threshold_matches_module_emitted_threshold(metric_id: str) -> None:
    """The provider's error-state default threshold must equal the
    threshold the module emits on a normal run, for all 14 metrics.

    Compares the four provenance-bearing fields (``value``,
    ``direction``, ``source_skill_section``, ``source_decm_row``) — the
    exact surface a drifted transcription would diverge on.
    """
    schedule, cpm = _make_schedule_and_cpm()
    results = RealMetricsProvider().provide(schedule, cpm, None)

    emitted = results[metric_id]
    # Guard: the module actually ran (so its threshold came from the
    # module), not the provider's error-state table — otherwise the
    # comparison would be a tautology.
    assert emitted.severity is not Severity.ERROR, (
        f"{metric_id} errored on the parity fixture; cannot verify "
        "module-vs-table threshold parity."
    )

    module_threshold = emitted.threshold
    default_threshold = RealMetricsProvider._DEFAULT_THRESHOLDS[metric_id]

    assert module_threshold.value == default_threshold.value
    assert module_threshold.direction == default_threshold.direction
    assert module_threshold.source_skill_section == default_threshold.source_skill_section
    assert module_threshold.source_decm_row == default_threshold.source_decm_row


def test_default_threshold_table_covers_exactly_14_metrics() -> None:
    """The default-threshold table has one entry per canonical metric id
    and no extras — a missing/extra entry is itself a drift."""
    assert set(RealMetricsProvider._DEFAULT_THRESHOLDS.keys()) == set(_CANONICAL_IDS)
