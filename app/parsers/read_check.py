"""When a read is whole, and how the check says so.

Pure: it is given the figures of a read and touches nothing. Every sentence
here is made of fixed words and counts, so all of it may be shown, logged
and pasted.
"""

from __future__ import annotations

from app.models import ReadCheck


def shortfall(check: ReadCheck) -> str:
    """Why the rows read are not all the rows there are, or "".

    Project's count is what tells a blank row from a lost one, and either way
    of not agreeing is a reason. Three designs refused only when tasks
    were missing, and a file whose count leaves a row out for a good reason
    could then lose a real one and read like an honest file
    (``docs/STATE/READER-UNIT-DESIGN.md``, B3).
    """
    for table, before, after in (
        ("task", check.rows_before, check.rows_after),
        ("resource", check.resource_rows_before, check.resource_rows_after),
    ):
        if before != after:
            return (
                f"the {table} table changed while it was being read: {before} rows "
                f"before and {after} after"
            )
    for what, read, counted, blank, unanswered, external in (
        (
            "tasks",
            check.tasks,
            check.tasks_counted or 0,
            check.rows_blank,
            check.rows_unanswered,
            check.external_tasks,
        ),
        (
            "resources",
            check.resources,
            check.resources_counted or 0,
            check.resource_rows_blank,
            check.resource_rows_unanswered,
            0,
        ),
    ):
        if not blank and not unanswered:
            # Every row of the table gave one, so none can be missing from it,
            # and what Project's count takes in is not documented: the project's
            # own summary task, perhaps, or no inactive ones. Both figures are
            # shown (``ReadCheck.not_settled``).
            continue
        if read not in (counted, counted + external):
            return _difference(what, read, counted, blank, unanswered)
        if unanswered and external:
            # The count may leave out the rows for other projects' tasks, so it
            # can close by chance with one of them lost, or a row of this file's.
            return (
                f"{unanswered} row(s) would not answer and {external} row(s) stand for "
                f"tasks in other projects, so this tool cannot tell whether the rows that "
                f"did not answer are blank"
            )
    return ""


def _difference(what: str, read: int, counted: int, blank: int, unanswered: int) -> str:
    if read < counted:
        return (
            f"Microsoft Project counts {counted} {what} and {read} were read; {blank} "
            f"row(s) were blank and {unanswered} would not answer"
        )
    return (
        f"{read} {what} were read and Microsoft Project counts {counted}; this tool "
        f"cannot account for the difference"
    )


def _or_not_reached(figure: int | None) -> str:
    return "not reached" if figure is None else str(figure)


def block(check: ReadCheck) -> list[str]:
    """The figures, one line for each kind of thing."""
    unanswered = (
        " and are blank by Microsoft Project's count"
        if check.rows_unanswered and not shortfall(check)
        else ""
    )
    left_out = (
        f", which leaves out the {check.external_tasks} row(s) that stand for tasks in "
        f"other projects"
        if check.leaves_out_external_tasks and not shortfall(check)
        else ""
    )
    return [
        "Read check, against Microsoft Project's own counts:",
        f"  task rows: {_or_not_reached(check.rows_before)} in the table before the read "
        f"and {_or_not_reached(check.rows_after)} after; {check.tasks} gave a task, "
        f"{check.rows_blank} were blank, {check.rows_unanswered} would not answer"
        f"{unanswered}",
        f"  tasks: {check.tasks} read; Microsoft Project counts "
        f"{_or_not_reached(check.tasks_counted)}{left_out}",
        f"  resource rows: {_or_not_reached(check.resource_rows_before)} in the table "
        f"before the read and {_or_not_reached(check.resource_rows_after)} after; "
        f"{check.resources} gave a resource, {check.resource_rows_blank} were blank, "
        f"{check.resource_rows_unanswered} would not answer",
        f"  resources: {check.resources} read; Microsoft Project counts "
        f"{_or_not_reached(check.resources_counted)}",
        f"  resource assignments: the tasks that were read list "
        f"{check.assignments_listed}; {check.assignments_read} were read, "
        f"{check.assignments_without_resource} of them name no resource; the resources "
        + (
            "did not all give theirs"
            if check.assignments_on_resources is None
            else f"list {check.assignments_on_resources}"
        ),
        f"  calendars: {check.calendars} read with their hours, of the project's own and "
        f"those that tasks name; {check.calendar_exceptions} exceptions and "
        f"{check.work_weeks} special work weeks, each as many as Microsoft Project lists",
        f"  values: {check.values_refused} that Microsoft Project would not give; "
        f"{check.asked_again} asked again after a refusal; "
        f"{check.values_shown_another_way} answered and shown another way",
        f"  links: {check.predecessor_lists} predecessor lists read; "
        f"{_or_not_reached(check.links_followed)} links followed; "
        f"{_or_not_reached(check.links_not_followed)} written in a form this tool does "
        f"not follow",
        f"  row numbers: {check.rows_numbered_as_fetched} of {check.tasks} tasks carry "
        f"the row number they were fetched at",
    ]


def verdict(check: ReadCheck) -> str:
    """The last line for a read that was delivered."""
    if check.not_settled:
        return " ".join(
            [
                "READ IN FULL for tasks, resources and resource assignments.",
                *check.not_settled,
            ]
        )
    return (
        "READ IN FULL: every task row, resource and resource assignment that Microsoft "
        "Project lists was read, and every value this tool asks for was given."
    )


__all__ = ["block", "shortfall", "verdict"]
