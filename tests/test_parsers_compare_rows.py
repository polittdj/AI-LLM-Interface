"""The ten tasks an analyst holds against Microsoft Project's window."""

from __future__ import annotations

from datetime import UTC, datetime

from app.models import ConstraintType, Relation, RelationType, Schedule, Task
from app.parsers.compare_rows import chosen, rows


def _task(uid: int, **fields: object) -> Task:
    return Task(**{"unique_id": uid, "task_id": uid + 100, "name": f"Secret {uid}"} | fields)


def _schedule(tasks: list[Task], relations: list[Relation] | None = None) -> Schedule:
    return Schedule(
        name="Secret", project_calendar_hours_per_day=10.0, tasks=tasks, relations=relations or []
    )


def test_each_kind_of_task_is_shown_once_and_there_are_ten() -> None:
    when = datetime(2026, 3, 2, 8, tzinfo=UTC)
    tasks = [
        _task(1, total_slack_minutes=-600),
        _task(2, total_slack_minutes=6000),
        _task(3, percent_complete=40.0),
        _task(4, percent_complete=100.0),
        _task(5),
        _task(6, constraint_type=ConstraintType.MUST_START_ON, constraint_date=when),
        _task(7, deadline=when),
        _task(8, is_milestone=True),
        _task(9, is_active=False),
        _task(10, is_summary=True),
        *(_task(uid) for uid in range(11, 40)),
    ]
    lag = Relation(predecessor_unique_id=4, successor_unique_id=5, lag_minutes=600)
    picked = chosen(_schedule(tasks, [lag]))
    assert [task.unique_id for _, task in picked] == list(range(1, 11))


def test_a_file_without_a_kind_gets_ordinary_tasks_and_none_twice() -> None:
    picked = [task.unique_id for _, task in chosen(_schedule([_task(u) for u in range(1, 60)]))]
    assert len(picked) == len(set(picked)) == 10
    few = [task.unique_id for _, task in chosen(_schedule([_task(1), _task(2), _task(3)]))]
    assert sorted(few) == [1, 2, 3]
    assert chosen(_schedule([])) == []


def test_values_are_written_the_way_project_shows_them_and_nothing_is_named() -> None:
    late = _task(
        2,
        duration_minutes=1500,
        total_slack_minutes=-600,
        is_critical_from_msp=True,
        finish=datetime(2026, 3, 6, 17, tzinfo=UTC),
        stop=datetime(2026, 3, 3, 17, tzinfo=UTC),
        resume=datetime(2026, 3, 4, 8, tzinfo=UTC),
    )
    links = [
        Relation(predecessor_unique_id=1, successor_unique_id=2, lag_minutes=-1200),
        Relation(
            predecessor_unique_id=3, successor_unique_id=2, relation_type=RelationType.SS
        ),
    ]
    text = "\n".join(rows(_schedule([_task(1), late, _task(3)], links)))
    first = text.split("UNIQUE ID ")[1]
    assert first.startswith("2, row 102 (least slack)")
    shown = {
        line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip()
        for line in first.splitlines()[1:]
        if ":" in line
    }
    # Ten-hour days, as the project's own setting says.
    assert shown["Duration"] == "2.5 days"
    assert shown["Total Slack"] == "-1 days"
    assert shown["Critical"] == "Yes"
    assert shown["Finish"] == "Fri 2026-03-06 17:00"
    assert list(shown)[3:6] == ["Finish", "Stop", "Resume"]
    assert shown["Stop"] == "Tue 2026-03-03 17:00"
    assert shown["Resume"] == "Wed 2026-03-04 08:00"
    without_progress = [line.split() for line in text.split("UNIQUE ID ")[2].splitlines()]
    assert ["Stop:", "NA"] in without_progress
    assert ["Resume:", "NA"] in without_progress
    assert shown["Unique ID Predecessors"] == "1FS-2 days, 3SS"
    assert shown["Deadline"] == "NA"
    assert "Secret" not in text
