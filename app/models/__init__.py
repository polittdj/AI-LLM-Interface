"""Public API for the Schedule Forensics core data model.

Importing this package must have **no** side effects beyond module
registration: no COM, no JVM, no network, no disk I/O
(``cui-compliance-constraints §2a``). The module deliberately carries
no import of ``win32com``, ``ollama``, ``anthropic``, ``requests``, or
any cloud SDK (Milestone 2 AC7).
"""

from __future__ import annotations

from app.models.calendar import (
    Calendar,
    CalendarException,
    CalendarInUse,
    DaysThatDiffer,
    SpecialWeek,
    WorkingTime,
)
from app.models.enums import (
    DATE_BEARING_CONSTRAINTS,
    HARD_CONSTRAINTS,
    ConstraintType,
    RelationType,
    ResourceType,
    TaskType,
)
from app.models.read_check import ReadCheck
from app.models.relation import Relation
from app.models.resource import Resource, ResourceAssignment
from app.models.schedule import Schedule
from app.models.task import Task

__all__ = [
    "DATE_BEARING_CONSTRAINTS",
    "HARD_CONSTRAINTS",
    "Calendar",
    "CalendarException",
    "CalendarInUse",
    "ConstraintType",
    "DaysThatDiffer",
    "ReadCheck",
    "Relation",
    "RelationType",
    "Resource",
    "ResourceAssignment",
    "ResourceType",
    "Schedule",
    "SpecialWeek",
    "Task",
    "TaskType",
    "WorkingTime",
]
