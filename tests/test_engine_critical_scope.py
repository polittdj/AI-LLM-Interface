"""RED contract test for ``scope_critical_to_leaf_incomplete`` — the
critical-scope filter that narrows a CPM critical set down to the tasks
that are BOTH a leaf (``is_summary == False``) AND incomplete
(``percent_complete < 100.0``).

The completion boundary is pinned to MUST match the engine's keep-condition
at ``app/engine/cpm.py:513``::

    on_critical = (ts_min <= 0) and (t.percent_complete < 100.0)

i.e. ``percent_complete >= 100.0`` is complete (excluded); strictly less
than 100.0 is incomplete (kept). The 99.0 / 100.0 boundary cases below
pin that the threshold is inclusive at 100.0 — not a generic ``> 99``.

This file is written RED-first: ``app.engine.critical_scope`` does not yet
exist, so the import below fails at collection time (ModuleNotFoundError).
The production module is built in a later block against this contract.
"""

from __future__ import annotations

from app.engine.critical_scope import scope_critical_to_leaf_incomplete
from app.models.task import Task


def _task(uid: int, *, is_summary: bool = False, percent_complete: float = 0.0) -> Task:
    """Build a minimal valid Task exercising only the fields under test.

    ``Task`` (Pydantic ``extra="forbid"``) requires ``unique_id``,
    ``task_id`` and ``name`` to construct; only ``unique_id``,
    ``is_summary`` and ``percent_complete`` are semantically relevant to
    the filter, so ``task_id`` and ``name`` are filled with minimal valid
    placeholders derived from ``uid``.
    """
    return Task(
        unique_id=uid,
        task_id=uid,
        name=f"T{uid}",
        is_summary=is_summary,
        percent_complete=percent_complete,
    )


def test_leaf_incomplete_kept() -> None:
    """A leaf, incomplete task whose uid is critical is kept."""
    tasks = [_task(1, is_summary=False, percent_complete=0.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({1}))
    assert result == frozenset({1})


def test_summary_excluded() -> None:
    """A summary task (``is_summary=True``) is dropped even when critical
    and incomplete."""
    tasks = [_task(1, is_summary=True, percent_complete=0.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({1}))
    assert result == frozenset()


def test_completed_leaf_excluded() -> None:
    """A leaf task at 100.0% complete is dropped even when critical."""
    tasks = [_task(1, is_summary=False, percent_complete=100.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({1}))
    assert result == frozenset()


def test_completion_boundary_99_kept() -> None:
    """99.0% is strictly < 100.0 -> incomplete -> kept. Proves the
    boundary is the literal 100.0 threshold, not a generic ``> 99``."""
    tasks = [_task(1, is_summary=False, percent_complete=99.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({1}))
    assert result == frozenset({1})


def test_completion_boundary_exactly_100_excluded() -> None:
    """Exactly 100.0% is NOT < 100.0 -> complete -> dropped. Pins the
    boundary inclusive at 100.0, matching cpm.py:513's ``< 100.0`` keep
    condition."""
    tasks = [_task(1, is_summary=False, percent_complete=100.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({1}))
    assert result == frozenset()


def test_uid_not_in_tasks_dropped() -> None:
    """A uid present in ``critical_uids`` but absent from ``tasks`` cannot
    be verified leaf/incomplete, so it is dropped. uid 1 (present, leaf,
    incomplete) is kept; uid 99 (absent) is dropped."""
    tasks = [_task(1, is_summary=False, percent_complete=0.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({1, 99}))
    assert result == frozenset({1})


def test_non_critical_leaf_ignored() -> None:
    """A leaf, incomplete task whose uid is NOT in ``critical_uids`` is
    never added: the function only narrows the critical set. uid 1 is a
    valid leaf-incomplete task but not critical, so only uid 2 survives."""
    tasks = [
        _task(1, is_summary=False, percent_complete=0.0),
        _task(2, is_summary=False, percent_complete=0.0),
    ]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({2}))
    assert result == frozenset({2})


def test_empty_critical_set_returns_empty() -> None:
    """An empty critical set yields an empty result regardless of tasks."""
    tasks = [_task(1, is_summary=False, percent_complete=0.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset())
    assert result == frozenset()


def test_return_type_is_frozenset() -> None:
    """The function returns a ``frozenset`` instance."""
    tasks = [_task(1, is_summary=False, percent_complete=0.0)]
    result = scope_critical_to_leaf_incomplete(tasks, frozenset({1}))
    assert isinstance(result, frozenset)
