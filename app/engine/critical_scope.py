"""Comparison-scoping helper for the critical path.

This module narrows an **already-computed** critical set (the UIDs the CPM
engine has classified as critical) down to the activities that matter for
MS-Project-parity comparison and harness use: leaf, incomplete tasks.

It is **not** part of the CPM forward/backward pass. It computes no dates,
no slack, and no critical-path membership of its own — it only filters a
set the engine already produced. ``app/engine/cpm.py`` remains the sole
owner of critical-path computation; do not mistake this for engine math.

The leaf exclusion (``is_summary``) is the genuinely new behavior here.
``app/engine/cpm.py:513`` already drops *completed* tasks from
critical-path membership (its keep-condition is ``percent_complete <
100.0``), but nothing in ``app/engine/`` excludes summary roll-ups. A
summary inherits the slack of its driving children and would otherwise
masquerade as critical leaf work in a comparison; this filter removes it.

The completion boundary is byte-for-byte the predicate at
``app/engine/cpm.py:513`` — ``percent_complete < 100.0`` keeps a task as
incomplete; a task at exactly 100.0 is complete and excluded.

Pure function: no I/O, no COM, no file access, no side effects.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.models.task import Task


def scope_critical_to_leaf_incomplete(
    tasks: Iterable[Task], critical_uids: frozenset[int]
) -> frozenset[int]:
    """Narrow ``critical_uids`` to its leaf, incomplete activities.

    Returns the subset of ``critical_uids`` whose matching ``Task`` is
    BOTH a leaf (``is_summary is False``) AND incomplete
    (``percent_complete < 100.0``). A uid with no matching ``Task`` in
    ``tasks`` cannot be verified and is dropped. The function only narrows
    ``critical_uids`` — it never introduces a uid that was not already
    present in that set.

    Parameters
    ----------
    tasks
        Activities to resolve the UIDs against. Only ``unique_id``,
        ``is_summary`` and ``percent_complete`` are read.
    critical_uids
        Critical-path UIDs already classified by the CPM engine.

    Returns
    -------
    frozenset[int]
        The leaf, incomplete subset of ``critical_uids``.
    """
    by_uid: dict[int, Task] = {task.unique_id: task for task in tasks}
    return frozenset(
        uid
        for uid in critical_uids
        if (task := by_uid.get(uid)) is not None
        and not task.is_summary
        and task.percent_complete < 100.0
    )
