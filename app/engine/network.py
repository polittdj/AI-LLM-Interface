"""Which tasks and links are in the plan, once inactive tasks are left out.

An inactive task (:attr:`Task.is_active` ``False``) stays in the file and
is not scheduled. This module is the one place that decides what that
does to everything else, so the engine and the metrics cannot disagree.

There are two answers, because there are two questions:

* :func:`active_plan` — **what the file says about active work.** Active
  tasks, and the links written between two of them. The metrics count
  this. A link that ends at an inactive task ties to nothing in the plan.
* :func:`scheduling_network` — **what Microsoft Project schedules by.**
  The same, plus the logic that passes *through* an inactive task. The
  CPM engine, the Focus Point resolver and the driving-path tracer use
  this.

**Why logic passes through.** For ``A -> B (inactive) -> C``, Project 2010
ignored both links and C went back to the project start; Microsoft
documents that, and only that. Users of Project 2013 and later report
that C still follows A, as if B took no time, on the forward pass. The
sources are in ``BUILD-PLAN.md §2.32``. Dropping the links would report a
finish earlier than the one Project shows, so they are carried through.

**How they combine.** B at zero duration is one instant, so the link into
B contributes its predecessor end (finish for FS and FF, start for SS and
SF), the link out of B contributes its successor end (start for FS and
SS, finish for FF and SF), and the lags add. ``A -SS+2d-> B -FF+1d-> C``
is ``A -SF+3d-> C``.

Such a link is not in the file. :class:`CarriedLink` names the inactive
tasks it came through, and whatever shows it to an analyst must too.

Nothing here mutates its input, and a schedule with no inactive task is
returned as it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.engine.topology import topological_order
from app.models.enums import RelationType
from app.models.relation import Relation
from app.models.schedule import Schedule

LinkKey = tuple[int, int, RelationType, int]
"""Predecessor UID, successor UID, type, lag in minutes."""

_LEAVES_FROM_FINISH = frozenset({RelationType.FS, RelationType.FF})
_ARRIVES_AT_START = frozenset({RelationType.FS, RelationType.SS})

_TYPE_FOR_ENDS: dict[tuple[bool, bool], RelationType] = {
    (True, True): RelationType.FS,
    (False, True): RelationType.SS,
    (True, False): RelationType.FF,
    (False, False): RelationType.SF,
}
"""(leaves from the predecessor's finish, arrives at the successor's start)."""


@dataclass(frozen=True, slots=True)
class CarriedLink:
    """Logic between two active tasks that passes through inactive ones."""

    relation: Relation
    through: tuple[int, ...]
    """UniqueIDs of the inactive tasks, in order from the predecessor."""


def link_key(relation: Relation) -> LinkKey:
    """Identity of a link within one schedule."""
    return (
        relation.predecessor_unique_id,
        relation.successor_unique_id,
        relation.relation_type,
        relation.lag_minutes,
    )


def inactive_uids(schedule: Schedule) -> frozenset[int]:
    """UniqueIDs of the tasks that are in the file and out of the plan."""
    return frozenset(t.unique_id for t in schedule.tasks if not t.is_active)


def active_plan(schedule: Schedule) -> Schedule:
    """``schedule`` without its inactive tasks and anything attached to them."""
    inactive = inactive_uids(schedule)
    if not inactive:
        return schedule
    return schedule.model_copy(
        update={
            "tasks": [t for t in schedule.tasks if t.is_active],
            "relations": [
                r
                for r in schedule.relations
                if r.predecessor_unique_id not in inactive
                and r.successor_unique_id not in inactive
            ],
            "assignments": [
                a for a in schedule.assignments if a.task_unique_id not in inactive
            ],
        }
    )


def carried_links(schedule: Schedule) -> list[CarriedLink]:
    """The logic that passes through inactive tasks, as links.

    At most one per predecessor, successor and type: where several routes
    give the same type, the longest lag binds in both CPM passes and the
    others never do. One that a written link already covers is left out,
    so no pair is reported twice for the same constraint.
    """
    inactive = inactive_uids(schedule)
    if not inactive:
        return []

    into: dict[int, list[Relation]] = {uid: [] for uid in inactive}
    out_of: dict[int, list[Relation]] = {uid: [] for uid in inactive}
    written: dict[tuple[int, int, RelationType], int] = {}
    for rel in schedule.relations:
        pred, succ = rel.predecessor_unique_id, rel.successor_unique_id
        if succ in inactive:
            into[succ].append(rel)
        elif pred in inactive:
            out_of[pred].append(rel)
        else:
            key = (pred, succ, rel.relation_type)
            written[key] = max(rel.lag_minutes, written.get(key, rel.lag_minutes))

    # For each inactive task, what reaches it from active work:
    # (active predecessor, leaves from its finish) -> longest lag, and the
    # inactive tasks on that route. A loop among inactive tasks is left out
    # of the order, so nothing is carried through one.
    order = topological_order(
        [t for t in schedule.tasks if not t.is_active], schedule.relations
    ).order
    reaching: dict[int, dict[tuple[int, bool], tuple[int, tuple[int, ...]]]] = {}
    best: dict[tuple[int, int, RelationType], tuple[int, tuple[int, ...]]] = {}

    for uid in order:
        here: dict[tuple[int, bool], tuple[int, tuple[int, ...]]] = {}
        for rel in into[uid]:
            pred = rel.predecessor_unique_id
            if pred in inactive:
                routes = [
                    (source, lag + rel.lag_minutes, (*through, uid))
                    for source, (lag, through) in reaching.get(pred, {}).items()
                ]
            else:
                source = (pred, rel.relation_type in _LEAVES_FROM_FINISH)
                routes = [(source, rel.lag_minutes, (uid,))]
            for source, lag, through in routes:
                _keep_longest(here, source, lag, through)
        reaching[uid] = here

        for rel in out_of[uid]:
            succ = rel.successor_unique_id
            at_start = rel.relation_type in _ARRIVES_AT_START
            for (pred, from_finish), (lag, through) in here.items():
                if pred == succ:
                    continue  # A task cannot be its own predecessor (G4).
                key = (pred, succ, _TYPE_FOR_ENDS[from_finish, at_start])
                _keep_longest(best, key, lag + rel.lag_minutes, through)

    return [
        CarriedLink(
            relation=Relation(
                predecessor_unique_id=pred,
                successor_unique_id=succ,
                relation_type=relation_type,
                lag_minutes=lag,
            ),
            through=through,
        )
        for (pred, succ, relation_type), (lag, through) in sorted(best.items())
        if lag > written.get((pred, succ, relation_type), lag - 1)
    ]


def _keep_longest(
    found: dict[Any, tuple[int, tuple[int, ...]]],
    key: Any,
    lag: int,
    through: tuple[int, ...],
) -> None:
    """Keep the longest lag; between equals, the shortest and lowest route."""
    current = found.get(key)
    if current is None or (-lag, len(through), through) < (
        -current[0],
        len(current[1]),
        current[1],
    ):
        found[key] = (lag, through)


def scheduling_network(schedule: Schedule) -> Schedule:
    """The tasks and links that set dates: :func:`active_plan` plus
    :func:`carried_links`."""
    plan = active_plan(schedule)
    if plan is schedule:
        return schedule
    return plan.model_copy(
        update={
            "relations": [
                *plan.relations,
                *(c.relation for c in carried_links(schedule)),
            ]
        }
    )


__all__ = [
    "CarriedLink",
    "LinkKey",
    "active_plan",
    "carried_links",
    "inactive_uids",
    "link_key",
    "scheduling_network",
]
