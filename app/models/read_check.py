"""What a reader read, held against what Microsoft Project says there is."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ReadCheck(BaseModel):
    """The figures of one read. Counts only, so they may be shown and logged.

    A figure that is ``None`` had not been reached when the read stopped.
    The rule that decides from them whether a read is whole is
    ``app.parsers.read_check.shortfall``.
    """

    model_config = ConfigDict(extra="forbid")

    rows_before: int | None = None
    """COM property: ``Tasks.Count``, before the rows were read. It counts
    blank rows."""
    rows_after: int | None = None
    """The same, asked again after them."""
    tasks: int = 0
    rows_blank: int = 0
    """Rows Project answered with nothing."""
    rows_unanswered: int = 0
    """Rows that still raised at the last try."""
    tasks_counted: int | None = None
    """COM property: ``Project.NumberOfTasks``, "not including blank entries"."""
    external_tasks: int = 0
    """Rows that stand for a task in another project (``Task.ExternalTask``)."""
    rows_numbered_as_fetched: int = 0
    """Tasks whose ``Task.ID`` is the number they were fetched by. Reported
    only: Microsoft does not say that the two are the same."""

    resource_rows_before: int | None = None
    resource_rows_after: int | None = None
    resources: int = 0
    resource_rows_blank: int = 0
    resource_rows_unanswered: int = 0
    resources_counted: int | None = None
    """COM property: ``Project.NumberOfResources``."""

    assignments_listed: int = 0
    """The sum of ``Task.Assignments.Count`` over the tasks read."""
    assignments_read: int = 0
    assignments_without_resource: int = 0
    """Of those read, the ones that name no resource. They are not in
    ``Schedule.assignments``."""
    assignments_on_resources: int | None = 0
    """The sum of ``Resource.Assignments.Count``, or ``None`` when Project
    would not give one of them. Reported only: what that collection holds is
    not documented well enough to refuse a file over."""

    calendars: int = 0
    """The project's calendar and those a task names, read with their hours."""
    calendar_exceptions: int = 0
    """The sum of ``Calendar.Exceptions.Count`` over them. All were read."""
    work_weeks: int = 0
    """The sum of ``Calendar.WorkWeeks.Count`` over them. All were read."""

    asked_again: int = 0
    values_refused: int = 0
    values_shown_another_way: int = 0
    """Answers that could not be shown as given, each in a reader note."""

    predecessor_lists: int = 0
    links_followed: int | None = None
    links_not_followed: int | None = None
    """Links in a form the reader does not follow, quoted in the reader notes."""

    inserted_projects: int | None = 0
    """COM property: ``Project.Subprojects.Count``, or ``None`` when it was not
    given. Each has a row in this file, and its own tasks are in none."""

    @property
    def leaves_out_external_tasks(self) -> bool:
        """Is Project's count short by the rows for other projects' tasks?

        Microsoft does not say whether it counts them, so both answers pass.
        """
        return (
            self.external_tasks > 0
            and self.tasks_counted is not None
            and self.tasks - self.tasks_counted == self.external_tasks
        )

    @property
    def counts_agree(self) -> bool:
        """Are the tasks and the resources read as many as Project counts?"""
        return self.resources == self.resources_counted and (
            self.tasks == self.tasks_counted or self.leaves_out_external_tasks
        )

    @property
    def not_settled(self) -> list[str]:
        """What a read that was delivered may not be called plainly whole over.

        The operator, 2026-12-23, of a link that is not followed: such a read
        is "never called plainly 'read in full'". The others are of its kind.
        """
        said = []
        if self.links_not_followed:
            said.append(
                f"{self.links_not_followed} link(s) are written in a form this tool does "
                f"not follow; they are quoted in the text and not followed."
            )
        if self.inserted_projects:
            said.append(
                f"{self.inserted_projects} project(s) are inserted in this file, and "
                f"their own tasks are not read."
            )
        unanswered = self.rows_unanswered + self.resource_rows_unanswered
        if unanswered:
            said.append(
                f"{unanswered} row(s) would not answer and are blank by Microsoft "
                f"Project's own count."
            )
        if not self.counts_agree:
            said.append(
                f"Every row of both tables was read, and Microsoft Project's own count is "
                f"{self.tasks_counted} tasks and {self.resources_counted} resources, which "
                f"this tool cannot account for."
            )
        more = (self.assignments_on_resources or 0) - (
            self.assignments_read - self.assignments_without_resource
        )
        if more > 0:
            said.append(f"The resources list {more} assignment(s) more than the tasks do.")
        return said


__all__ = ["ReadCheck"]
