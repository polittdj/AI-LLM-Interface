"""Inactive tasks are out of the plan, and their logic is not.

``HANDOFF.md §8.1aj`` measured the defect: a one-day project with an
inactive hundred-day successor finished 2026-09-08 instead of 2026-04-21.
``BUILD-PLAN.md §2.32`` holds the evidence for what happens to the links.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from itertools import product

import pytest

from app.engine import (
    FocusPointAnchor,
    compute_cpm,
    critical_path_chains,
    driving_slack_to_focus,
    render_acumen_table,
    resolve_focus_point,
    trace_driving_path,
)
from app.engine.exceptions import FocusPointError
from app.engine.network import (
    active_plan,
    carried_links,
    scheduling_network,
)
from app.engine.options import CPMOptions
from app.models.calendar import Calendar
from app.models.enums import ConstraintType, RelationType
from app.models.relation import Relation
from app.models.resource import Resource, ResourceAssignment
from app.models.schedule import Schedule
from app.models.task import Task

ANCHOR = datetime(2026, 4, 20, 8, 0, tzinfo=UTC)
DAY = 480

FS, SS, FF, SF = RelationType.FS, RelationType.SS, RelationType.FF, RelationType.SF


def _task(uid: int, days: float = 1, **fields) -> Task:
    return Task(
        unique_id=uid,
        task_id=uid,
        name=f"T{uid}",
        duration_minutes=int(days * DAY),
        **fields,
    )


def _off(uid: int, days: float = 100, **fields) -> Task:
    return _task(uid, days, is_active=False, **fields)


def _link(
    pred: int, succ: int, relation_type: RelationType = FS, lag_days: float = 0
) -> Relation:
    return Relation(
        predecessor_unique_id=pred,
        successor_unique_id=succ,
        relation_type=relation_type,
        lag_minutes=int(lag_days * DAY),
    )


def _schedule(tasks: list[Task], relations: list[Relation], **fields) -> Schedule:
    return Schedule(
        project_calendar_hours_per_day=8.0,
        project_start=ANCHOR,
        tasks=tasks,
        relations=relations,
        calendars=[Calendar(name="Standard")],
        **fields,
    )


def _dates(schedule: Schedule, uids) -> dict[int, tuple]:
    result = compute_cpm(schedule)
    return {
        uid: (
            r.early_start,
            r.early_finish,
            r.late_start,
            r.late_finish,
            r.total_slack_minutes,
            r.on_critical_path,
        )
        for uid in uids
        for r in [result.tasks[uid]]
    }


# ---- the engine -------------------------------------------------------


def test_the_measured_case_finishes_when_the_active_work_does() -> None:
    result = compute_cpm(_schedule([_task(1), _off(2)], [_link(1, 2)]))

    assert result.project_finish == datetime(2026, 4, 21, 8, tzinfo=UTC)
    assert result.critical_path_uids == {1}


def test_an_inactive_task_has_an_entry_and_no_dates() -> None:
    """Absent would read as "not in the file", zero slack as critical."""
    entry = compute_cpm(_schedule([_task(1), _off(2)], [])).tasks[2]

    assert entry.skipped_inactive
    assert not entry.skipped_due_to_cycle
    assert not entry.on_critical_path
    assert entry.early_start is entry.late_finish is None


def test_the_successor_still_follows_the_predecessor_of_the_inactive_task() -> None:
    """Dropping both links would finish this ten-day chain in five."""
    schedule = _schedule(
        [_task(1, 5), _off(2), _task(3, 5)], [_link(1, 2), _link(2, 3)]
    )
    result = compute_cpm(schedule)

    assert result.tasks[3].early_start == result.tasks[1].early_finish
    assert result.project_finish == datetime(2026, 5, 4, 8, tzinfo=UTC)
    assert result.critical_path_uids == {1, 3}
    assert critical_path_chains(schedule, result) == [[1, 3]]
    assert driving_slack_to_focus(schedule, result, 3) == {1: 0, 3: 0}


def test_an_inactive_task_ignores_its_own_constraint_and_duration() -> None:
    held = _off(
        2,
        constraint_type=ConstraintType.START_NO_EARLIER_THAN,
        constraint_date=datetime(2027, 1, 4, 8, tzinfo=UTC),
    )
    links = [_link(1, 2), _link(2, 3)]
    plain = _schedule([_task(1), _off(2), _task(3)], links)

    assert _dates(_schedule([_task(1), held, _task(3)], links), (1, 3)) == _dates(
        plain, (1, 3)
    )


def test_a_schedule_whose_tasks_are_all_inactive_has_no_finish() -> None:
    result = compute_cpm(_schedule([_off(1), _off(2)], [_link(1, 2)]))

    assert result.project_finish is None
    assert set(result.tasks) == {1, 2}
    assert result.critical_path_uids == frozenset()


def test_without_a_project_start_the_anchor_is_not_an_inactive_date() -> None:
    early = datetime(2020, 1, 6, 8, tzinfo=UTC)
    schedule = _schedule([_task(1, start=ANCHOR), _off(2, start=early)], [])
    schedule = schedule.model_copy(update={"project_start": None})

    assert compute_cpm(schedule).project_start == ANCHOR


# ---- links through inactive tasks -------------------------------------


def _through(*relations: Relation, off=(2,), on=(1, 3)) -> list[tuple]:
    tasks = [_task(u) for u in on] + [_off(u) for u in off]
    return [
        (
            c.relation.predecessor_unique_id,
            c.relation.successor_unique_id,
            c.relation.relation_type,
            c.relation.lag_minutes / DAY,
            c.through,
        )
        for c in carried_links(_schedule(tasks, list(relations)))
    ]


def test_types_take_their_outer_ends_and_lags_add() -> None:
    assert _through(_link(1, 2, SS, 2), _link(2, 3, FF, 1)) == [(1, 3, SF, 3, (2,))]
    assert _through(_link(1, 2, FF, 5), _link(2, 3, SS, -2)) == [(1, 3, FS, 3, (2,))]


def test_a_run_of_inactive_tasks_is_passed_through_in_order() -> None:
    links = [_link(1, 5), _link(5, 4, lag_days=1), _link(4, 3, lag_days=1)]
    assert _through(*links, off=(4, 5)) == [(1, 3, FS, 2, (5, 4))]


def test_of_several_routes_the_longest_lag_is_kept() -> None:
    links = [_link(1, 2), _link(2, 3), _link(1, 4, lag_days=3), _link(4, 3)]
    assert _through(*links, off=(2, 4)) == [(1, 3, FS, 3, (4,))]


def test_a_written_link_that_already_binds_is_not_reported_twice() -> None:
    through = [_link(1, 2), _link(2, 3)]
    assert _through(*through, _link(1, 3)) == []
    assert _through(*through, _link(1, 3, lag_days=1)) == []
    # One that does not bind, or binds the other end, hides nothing.
    assert _through(*through, _link(1, 3, lag_days=-1)) == [(1, 3, FS, 0, (2,))]
    assert _through(*through, _link(1, 3, FF)) == [(1, 3, FS, 0, (2,))]


def test_nothing_is_carried_from_or_to_a_dead_end() -> None:
    assert _through(_link(2, 3)) == []
    assert _through(_link(1, 2)) == []


def test_loops_through_inactive_tasks_do_not_stop_the_engine() -> None:
    assert _through(_link(1, 2), _link(2, 1)) == []
    among_inactive = _schedule(
        [_task(1), _off(2), _off(4), _task(3)],
        [_link(1, 2), _link(2, 4), _link(4, 2), _link(4, 3)],
    )
    result = compute_cpm(among_inactive, CPMOptions(strict_cycles=True))
    assert result.cycles_detected == frozenset()


def _as_zero_duration(schedule: Schedule) -> Schedule:
    """The same file with each inactive task as real work of no duration."""
    return schedule.model_copy(
        update={
            "tasks": [
                t
                if t.is_active
                else t.model_copy(update={"is_active": True, "duration_minutes": 0})
                for t in schedule.tasks
            ]
        }
    )


@pytest.mark.parametrize(("first", "second"), product((FS, SS, FF, SF), repeat=2))
def test_every_pair_of_types_matches_a_zero_duration_task(first, second) -> None:
    schedule = _schedule(
        [_task(1, 3), _off(2), _task(3, 2), _task(4, 9)],
        [_link(1, 2, first, 1), _link(2, 3, second, 2)],
    )
    assert _dates(schedule, (1, 3, 4)) == _dates(_as_zero_duration(schedule), (1, 3, 4))


def test_random_networks_match_zero_duration_tasks() -> None:
    """The link algebra against the engine's own arithmetic.

    Links run from a lower to a higher UID. Lags are not negative, and an
    inactive task that active work does not both reach and leave is dropped:
    there a zero-duration task is held at the project start or finish, and
    an ignored one is not.
    """
    rng = random.Random(20261221)
    carried = 0
    for _ in range(400):
        count = rng.randint(4, 12)
        uids = range(1, count + 1)
        off = {u for u in uids if rng.random() < 0.4}
        links = [
            _link(p, s, rng.choice((FS, SS, FF, SF)), rng.choice((0, 0, 0.5, 1, 3)))
            for p in uids
            for s in range(p + 1, count + 1)
            if rng.random() < 0.3
        ]
        while stray := {
            u
            for u in off
            if not any(r.successor_unique_id == u for r in links)
            or not any(r.predecessor_unique_id == u for r in links)
        }:
            off -= stray
            links = [
                r
                for r in links
                if not stray & {r.predecessor_unique_id, r.successor_unique_id}
            ]
            uids = [u for u in uids if u not in stray]
        schedule = _schedule(
            [_off(u) if u in off else _task(u, rng.randint(0, 6)) for u in uids], links
        )
        on = [u for u in uids if u not in off]
        assert _dates(schedule, on) == _dates(_as_zero_duration(schedule), on)
        carried += len(carried_links(schedule))
    assert carried > 200, "the networks no longer exercise what this checks"


def test_the_views_change_nothing_and_cost_nothing_without_inactive_tasks() -> None:
    plain = _schedule([_task(1), _task(2)], [_link(1, 2)])
    assert active_plan(plain) is plain
    assert scheduling_network(plain) is plain

    mixed = _schedule(
        [_task(1), _off(2), _task(3)],
        [_link(1, 2), _link(2, 3)],
        resources=[Resource(unique_id=9, resource_id=9, name="R")],
        assignments=[
            ResourceAssignment(resource_unique_id=9, task_unique_id=u) for u in (1, 2)
        ],
    )
    before = mixed.model_dump()
    assert [a.task_unique_id for a in active_plan(mixed).assignments] == [1]
    assert active_plan(mixed).relations == []
    assert len(scheduling_network(mixed).relations) == 1
    compute_cpm(mixed)
    assert mixed.model_dump() == before


# ---- driving path and Focus Point -------------------------------------


def test_a_link_the_file_does_not_have_says_so() -> None:
    schedule = _schedule(
        [_task(1, 5), _off(2), _task(3), _task(4), _task(5, 2)],
        [_link(1, 2), _link(2, 3), _link(3, 4), _link(5, 2)],
    )
    path = trace_driving_path(
        schedule, FocusPointAnchor.PROJECT_FINISH, compute_cpm(schedule)
    )

    assert set(path.nodes) == {1, 3, 4}
    assert [
        (e.predecessor_uid, e.successor_uid, e.through_inactive_uids)
        for e in path.edges
    ] == [(1, 3, (2,)), (3, 4, ())]
    (idle,) = path.non_driving_predecessors
    assert (idle.predecessor_uid, idle.through_inactive_uids) == (5, (2,))
    rows = {row["unique_id"]: row for row in render_acumen_table(path)}
    assert rows[3]["driving_predecessors"][0]["through_inactive_uids"] == (2,)


def test_a_constraint_driven_finding_through_inactive_work_says_so() -> None:
    """The drill-down prints this rationale word for word."""
    pinned = _task(
        3,
        constraint_type=ConstraintType.MUST_START_ON,
        constraint_date=datetime(2026, 4, 21, 8, tzinfo=UTC),
    )
    schedule = _schedule([_task(1, 5), _off(2), pinned], [_link(1, 2), _link(2, 3)])
    path = trace_driving_path(schedule, 3, compute_cpm(schedule))

    (finding,) = path.constraint_driven_predecessors
    assert finding.through_inactive_uids == (2,)
    assert finding.rationale.endswith(
        "The file has no such link: the logic passes through inactive task(s) UID 2."
    )


def test_an_inactive_task_is_never_the_focus() -> None:
    late = datetime(2030, 1, 7, 8, tzinfo=UTC)
    schedule = _schedule(
        [
            _task(1, finish=ANCHOR),
            _off(2, 0, is_milestone=True, start=ANCHOR, finish=late),
        ],
        [],
    )
    assert resolve_focus_point(schedule, FocusPointAnchor.PROJECT_FINISH) == 1
    assert resolve_focus_point(schedule, FocusPointAnchor.PROJECT_START) == 1
    with pytest.raises(FocusPointError, match="unique_id=2 is inactive"):
        resolve_focus_point(schedule, 2)
    assert driving_slack_to_focus(schedule, compute_cpm(schedule), 2) == {}


def test_the_finish_is_not_a_milestone_that_only_leads_to_inactive_work() -> None:
    """With the links dropped, milestone 1 would outrank the real finish."""
    schedule = _schedule(
        [_task(1, 0, is_milestone=True), _off(2), _task(3, 5)],
        [_link(1, 2), _link(2, 3)],
    )
    assert resolve_focus_point(schedule, FocusPointAnchor.PROJECT_FINISH) == 3


def test_no_focus_when_every_task_is_inactive() -> None:
    with pytest.raises(FocusPointError, match="every task in the schedule is inactive"):
        resolve_focus_point(_schedule([_off(1)], []), FocusPointAnchor.PROJECT_FINISH)
