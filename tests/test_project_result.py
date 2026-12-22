"""Slack is Microsoft Project's on the dashboard (``BUILD-PLAN.md §2.33``)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.contracts.dashboard_metrics import DashboardMetrics, MetricCard, MetricSeverity
from app.engine import compute_cpm
from app.engine.project_result import (
    compare_critical,
    result_from_project,
    undated_work,
    without_summaries,
)
from app.metrics.dashboard.real_metrics_builder import build_dashboard_metrics
from app.models import Calendar, Relation, Schedule, Task

DAY = 480


def _at(month: int, day: int, hour: int = 8) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


def _task(uid: int, start: datetime, finish: datetime, slack: int = 0, **fields: object) -> Task:
    return Task(
        **{
            "unique_id": uid,
            "task_id": uid,
            "name": f"T{uid}",
            "duration_minutes": 5 * DAY,
            "start": start,
            "finish": finish,
            "early_start": start,
            "early_finish": finish,
            "late_start": start + timedelta(minutes=slack),
            "late_finish": finish + timedelta(minutes=slack),
            "total_slack_minutes": slack,
            "is_critical_from_msp": slack <= 0,
        }
        | fields
    )


def _schedule(*tasks: Task, links: list[tuple[int, int]], **fields: object) -> Schedule:
    return Schedule(
        **{
            "project_calendar_hours_per_day": 8.0,
            "project_start": _at(1, 5),
            "project_finish": max(t.finish for t in tasks),
            "status_date": _at(2, 6, 17),
            "tasks": list(tasks),
            "relations": [
                Relation(predecessor_unique_id=a, successor_unique_id=b) for a, b in links
            ],
            "calendars": [Calendar(name="Standard")],
            "slack_is_from_project": True,
        }
        | fields
    )


def _late(**fields: object) -> Schedule:
    """Finished four weeks late; what follows has missed its deadline by 15 days."""
    return _schedule(
        _task(
            1,
            _at(2, 2),
            _at(2, 6, 17),
            percent_complete=100.0,
            actual_start=_at(2, 2),
            actual_finish=_at(2, 6, 17),
        ),
        _task(2, _at(2, 9), _at(2, 13, 17), slack=-15 * DAY, deadline=_at(1, 23, 17)),
        links=[(1, 2)],
        **fields,
    )


def _in_step(*extra: Task, **fields: object) -> Schedule:
    """Two tasks in a row that both calculations place alike."""
    return _schedule(
        _task(1, _at(1, 5), _at(1, 12)),
        _task(2, _at(1, 12), _at(1, 19)),
        *extra,
        links=[(1, 2)],
        **{"status_date": _at(1, 5)} | fields,
    )


def _dashboard(schedule: Schedule) -> tuple[DashboardMetrics, dict[str, MetricCard]]:
    metrics = build_dashboard_metrics(
        file_id="a" * 32,
        original_filename="x.mpp",
        schedule=schedule,
        cpm_result=compute_cpm(schedule),
    )
    return metrics, {card.slug: card for card in metrics.cards}


def test_a_missed_deadline_is_negative_float_and_not_a_pass() -> None:
    """The defect: this tool's own calculation has neither actuals nor deadlines."""
    schedule = _late()
    assert compute_cpm(schedule).tasks[2].total_slack_minutes == 0
    _, cards = _dashboard(schedule)
    assert cards["dcma_negative_float"].value_display == "100.0%"
    assert cards["dcma_negative_float"].severity is MetricSeverity.FAIL
    assert "Microsoft Project calculated" in (cards["dcma_negative_float"].basis or "")
    # Project's finish against its status date: five days long, fifteen behind.
    assert cards["dcma_cpli"].value_display == "-2.00"


def test_high_float_is_the_slack_project_states() -> None:
    schedule = _in_step(_task(3, _at(1, 5), _at(1, 12), slack=45 * DAY))
    _, cards = _dashboard(schedule)
    assert cards["dcma_high_float"].value_display == "33.3%"


def test_the_critical_path_test_is_left_out_when_the_two_disagree() -> None:
    schedule = _in_step(_task(3, _at(1, 5), _at(1, 12), slack=-DAY))
    metrics, cards = _dashboard(schedule)
    card = cards["dcma_critical_path_test"]
    assert (card.severity, card.value_display) == (MetricSeverity.NOT_APPLICABLE, "n/a")
    assert "Not reported" in (card.basis or "")
    assert "1 of 3 unfinished tasks" in metrics.notices[0]
    assert "1 not reported and not in the score" in metrics.executive_summary
    assert " error" not in metrics.executive_summary


def test_it_is_reported_when_they_agree_and_a_summary_does_not_fail_it() -> None:
    """A summary that spans the project was taken for its finish."""
    summary = _task(9, _at(1, 5), _at(1, 19), is_summary=True, duration_minutes=10 * DAY)
    metrics, cards = _dashboard(_in_step(summary))
    assert cards["dcma_critical_path_test"].value_display == "contiguous"
    assert metrics.notices == ()


def test_slack_nobody_read_is_not_taken_for_projects() -> None:
    """The model's default slack is zero, which would make every task critical."""
    schedule = _late(slack_is_from_project=False)
    assert result_from_project(schedule) is None
    metrics, cards = _dashboard(schedule)
    assert "not available for every task" in metrics.notices[0]
    for slug in ("high_float", "negative_float", "critical_path_test", "cpli"):
        assert "Calculated by this tool" in (cards[f"dcma_{slug}"].basis or "")


@pytest.mark.parametrize("date", ["early_start", "early_finish", "late_start", "late_finish"])
def test_one_unfinished_task_without_a_date_is_enough_to_use_none(date: str) -> None:
    """It may be the last to finish, and CPLI would measure to another."""

    def missing_from(uid: int, schedule: Schedule) -> Schedule:
        tasks = [
            t.model_copy(update={date: None}) if t.unique_id == uid else t
            for t in schedule.tasks
        ]
        return schedule.model_copy(update={"tasks": tasks})

    late = missing_from(2, _late())
    assert undated_work(late) == (2,)
    assert result_from_project(late) is None
    metrics, _ = _dashboard(late)
    assert "not available for every task" in metrics.notices[0]

    unused = _in_step(
        _task(3, _at(1, 5), _at(1, 12), percent_complete=100.0),
        _task(4, _at(1, 5), _at(1, 12), is_active=False),
        _task(5, _at(1, 5), _at(1, 12), is_summary=True),
    )
    for uid in (3, 4, 5):
        assert result_from_project(missing_from(uid, unused)) is not None


def test_what_was_not_read_is_on_the_dashboard() -> None:
    metrics, _ = _dashboard(_in_step(reader_summary=["Task calendar 'Nights' was not read"]))
    assert metrics.notices == ("Task calendar 'Nights' was not read.",)


def test_only_unfinished_active_work_is_critical() -> None:
    schedule = _in_step(
        _task(3, _at(1, 5), _at(1, 12), percent_complete=100.0),
        _task(4, _at(1, 5), _at(1, 12), is_active=False),
        _task(5, _at(1, 5), _at(1, 12), is_summary=True),
    )
    result = result_from_project(schedule)
    assert result is not None
    assert result.critical_path_uids == {1, 2}
    assert result.tasks[4].skipped_inactive
    assert result.tasks[4].early_start is None
    assert result.project_finish == _at(1, 19)


def test_a_task_in_a_loop_of_links_is_skipped_as_the_other_calculation_does() -> None:
    schedule = _in_step(
        _task(3, _at(1, 5), _at(1, 12), slack=-DAY),
        _task(4, _at(1, 5), _at(1, 12), slack=90 * DAY),
    )
    looped = schedule.model_copy(
        update={
            "relations": schedule.relations
            + [
                Relation(predecessor_unique_id=a, successor_unique_id=b)
                for a, b in ((3, 4), (4, 3))
            ]
        }
    )
    result, own = result_from_project(looped), compute_cpm(looped)
    assert result is not None
    assert result.cycles_detected == own.cycles_detected == {3, 4}
    assert result.critical_path_uids == {1, 2}
    _, cards = _dashboard(looped)
    assert cards["dcma_negative_float"].value_display == "0.0%"
    assert cards["dcma_high_float"].value_display == "0.0%"
    _, without_the_loop = _dashboard(schedule)
    assert without_the_loop["dcma_high_float"].value_display == "25.0%"


def test_the_comparison_counts_both_directions_and_only_what_can_be_critical() -> None:
    schedule = _in_step(
        _task(3, _at(1, 5), _at(1, 12), slack=0),
        _task(4, _at(1, 5), _at(1, 12), is_summary=True),
    )
    project = result_from_project(schedule)
    assert project is not None
    tasks = [
        t.model_copy(update={"total_slack_minutes": 60}) if t.unique_id == 1 else t
        for t in schedule.tasks
    ]
    slackened = result_from_project(schedule.model_copy(update={"tasks": tasks}))
    assert slackened is not None
    own = compute_cpm(without_summaries(schedule))
    assert own.critical_path_uids == {1, 2}
    found = compare_critical(schedule, slackened, own)
    assert (found.compared, found.differing) == (3, (1, 3))
    # A summary that only one of them calls critical is not a disagreement.
    with_summary = replace(own, critical_path_uids=own.critical_path_uids | {4})
    assert compare_critical(schedule, slackened, with_summary) == found


@pytest.mark.parametrize("uids", [(), (9,)])
def test_leaving_summaries_out_takes_their_links_and_nothing_else(uids: tuple[int, ...]) -> None:
    schedule = _in_step(*(_task(u, _at(1, 5), _at(1, 19), is_summary=True) for u in uids))
    linked = schedule.model_copy(
        update={
            "relations": schedule.relations
            + [Relation(predecessor_unique_id=u, successor_unique_id=2) for u in uids]
        }
    )
    work = without_summaries(linked)
    assert [t.unique_id for t in work.tasks] == [1, 2]
    assert [r.predecessor_unique_id for r in work.relations] == [1]
    assert len(linked.tasks) == 2 + len(uids), "the file's own schedule was changed"
