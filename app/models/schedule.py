"""Schedule model — top-level container.

Maps to MS Project's ``Project`` COM object plus its ``Tasks``,
``TaskDependencies`` (across all tasks), ``Resources``, and
``Calendars`` collections.

Cross-model invariants enforced here:

* G9  — ``status_date`` is timezone-aware when present.
* G10 — every ``Task.unique_id`` is unique within the schedule.
* G11 — every ``Relation`` refers to tasks that exist.
* G12 — a schedule with zero tasks is legal (a fresh / empty file).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models._validators import require_tz_aware
from app.models.calendar import Calendar, CalendarInUse
from app.models.read_check import ReadCheck
from app.models.relation import Relation
from app.models.resource import Resource, ResourceAssignment
from app.models.task import Task


class Schedule(BaseModel):
    """A parsed, validated schedule file.

    Produced by the Milestone 3 COM adapter (``parse_mpp``) and
    consumed read-only by the CPM engine (M4), the DCMA metric modules
    (M5–M7), the NASA overlay (M8), the comparator (M9), the driving-
    path tracer (M10), and the manipulation engine (M11). Any
    downstream mutation is performed via ``model_copy(update=...)``
    per BUILD-PLAN §5 M7 AC1 (CPT no-mutation invariant).
    """

    model_config = ConfigDict(extra="forbid")

    name: str = ""
    """COM property: ``Project.Name`` (usually the file stem).
    CUI-bearing — never logged."""

    status_date: datetime | None = None
    """COM property: ``Project.StatusDate``. tz-aware when present.

    ``None`` here means the project has no status date set; the
    Milestone 3 adapter converts the ``"NA"`` / OLE-zero /
    MSP-epoch sentinels per ``mpp-parsing-com-automation §3.6``
    (Gotcha 6) to ``None`` before populating this model.
    """

    project_start: datetime | None = None
    """COM property: ``Project.ProjectStart``. tz-aware."""

    project_finish: datetime | None = None
    """COM property: ``Project.ProjectFinish``. tz-aware."""

    default_calendar_name: str = "Standard"
    """COM property: ``Project.Calendar.Name``. The project's default
    working-time calendar; its ``hours_per_day`` drives the minutes →
    working-days conversion (G5,
    ``mpp-parsing-com-automation §3.5``)."""

    project_calendar_hours_per_day: float = Field(
        ...,
        gt=0,
        description=(
            "Hours-per-day factor from the project's default calendar. "
            "Required on every Schedule. Populated at parse time by the "
            "COM parser by reading MS Project's Options.HoursPerDay on "
            "the project's default calendar. Forensic audit trail for "
            "downstream days-denominated contract output. Used when a "
            "task has no task-specific calendar override."
        ),
    )

    tasks: list[Task] = Field(default_factory=list)
    """All detail and summary tasks, keyed internally by
    ``Task.unique_id``."""

    relations: list[Relation] = Field(default_factory=list)
    """All logic links, each keyed by
    ``(predecessor_unique_id, successor_unique_id, relation_type)``.
    A single task pair may carry multiple links of different types."""

    resources: list[Resource] = Field(default_factory=list)
    """All resources defined on the project."""

    assignments: list[ResourceAssignment] = Field(default_factory=list)
    """All (resource, task) assignments."""

    calendars: list[Calendar] = Field(default_factory=list)
    """All calendars defined on the project, including ``Standard``
    and any base / task calendars. Their names, with the project's own
    hours on every one of them; ``calendars_in_use`` has the real ones."""

    calendars_in_use: list[CalendarInUse] = Field(default_factory=list)
    """The project's calendar and each one a task names, with their hours,
    holidays and tasks. One whose hours could not be read is not here and
    is in ``reader_notes``. Shown, and used for the driving path
    (:mod:`app.engine.driving_trace`), not by the CPM pass."""

    tasks_with_unread_calendars: list[int] = Field(default_factory=list)
    """UniqueIDs of tasks that name a calendar that was not read. They do
    not follow the project's, and are in no list of ``calendars_in_use``."""

    reader_notes: list[str] = Field(default_factory=list)
    """What the reader met and could not carry into this model.

    A link in a form it does not read, a constraint whose date was
    unreadable, a value replaced by a default. Without them a substituted
    zero looks like a zero the file states. The document path prints
    them. CUI-bearing, like the fields they describe."""

    reader_summary: list[str] = Field(default_factory=list)
    """``reader_notes`` with one sentence for each kind of thing and no
    UniqueIDs, for a person to read on a screen. CUI-bearing: it can name
    a calendar."""

    slack_is_from_project: bool = False
    """``True`` when Microsoft Project answered for every task's early and
    late dates and slack. The answer for a date can still be that there is
    none; ``app.engine.project_result`` looks for that. ``False`` is the
    safe default: a zero nobody read must not be taken for no slack."""

    tasks_with_unread_links: list[int] = Field(default_factory=list)
    """UniqueIDs whose predecessor list had a link the reader left out.
    Such a task may look like an open end and not be one."""

    tasks_delayed_by_leveling: list[int] = Field(default_factory=list)
    """UniqueIDs of active tasks with a resource-leveling delay stored in
    the file (COM property: ``Task.LevelingDelay``). Their dates include
    it, and no link or constraint explains it."""

    read_check: ReadCheck | None = None
    """How the read was held against Project's own counts. ``None`` when the
    reader has none to be held to, as with a schedule saved as XML."""

    @field_validator("status_date", "project_start", "project_finish")
    @classmethod
    def _tz_aware(cls, v: datetime | None) -> datetime | None:
        """G9 (status_date) plus the two project-level dates."""
        return require_tz_aware(v)

    @model_validator(mode="after")
    def _cross_model_checks(self) -> Schedule:
        """G10, G11 — schedule-level referential integrity.

        * G10 — every ``Task.unique_id`` must be unique.
        * G11 — every ``Relation`` must reference ``unique_id`` values
          that exist in ``tasks``.

        G12 is implicit: ``tasks == []`` passes every check.
        """
        # G10 — Task UniqueID uniqueness.
        uid_counts: dict[int, int] = {}
        for t in self.tasks:
            uid_counts[t.unique_id] = uid_counts.get(t.unique_id, 0) + 1
        duplicates = sorted(uid for uid, c in uid_counts.items() if c > 1)
        if duplicates:
            raise ValueError(f"duplicate Task.unique_id values: {duplicates} (G10)")

        # G11 — Relation predecessor / successor must resolve.
        known_uids = set(uid_counts.keys())
        dangling: list[tuple[int, int]] = []
        for r in self.relations:
            if (
                r.predecessor_unique_id not in known_uids
                or r.successor_unique_id not in known_uids
            ):
                dangling.append((r.predecessor_unique_id, r.successor_unique_id))
        if dangling:
            raise ValueError(
                f"Relation references {dangling} not in tasks (G11)"
            )

        # Assignment task UIDs must also resolve (cross-model hygiene).
        resource_uids = {res.unique_id for res in self.resources}
        for a in self.assignments:
            if a.task_unique_id not in known_uids:
                raise ValueError(
                    f"ResourceAssignment task_unique_id {a.task_unique_id} not in tasks"
                )
            if resource_uids and a.resource_unique_id not in resource_uids:
                raise ValueError(
                    "ResourceAssignment resource_unique_id "
                    f"{a.resource_unique_id} not in resources"
                )

        return self
