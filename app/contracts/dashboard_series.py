"""Frozen Pydantic contract for an ordered multi-file analysis series.

Authority: BUILD-PLAN §5 Milestone 14 (multi-file ingestion core).
Where :class:`~app.contracts.dashboard_metrics.DashboardMetrics` is the
single-file dashboard payload, this module carries the *series* shape:
the ordered collection of per-file snapshots an analyst produces when
several schedule revisions are uploaded in one session.

Phase 1 convention — types only. The provider layer
(:class:`~app.metrics.dashboard.parser_backed_provider.ParserBackedMetricsProvider`)
assembles these; this module carries the immutable shape and its
ordering invariants only. Cross-version trend analysis itself is
deferred to Phase 2 (CLAUDE.md §2); this contract is the
status-date ordering groundwork that later work builds on.

Ordering contract
=================

Snapshots are ordered earliest -> latest by ``status_date``. A snapshot
whose ``status_date`` is ``None`` — either because the parsed schedule
carried no status date, or because the file failed to parse / analyse —
cannot be placed on the timeline, so it is always ordered *after* every
dated snapshot and is flagged via ``ordering_warning``.

CUI posture: this contract carries no schedule content — only the file
id, the display filename, the status date, and the already-built
(non-CUI) :class:`DashboardMetrics`. The schedule bytes never appear
here (``cui-compliance-constraints §2a``).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.contracts.dashboard_metrics import DashboardMetrics

__all__ = ["DashboardSeries", "ScheduleSnapshot"]


class ScheduleSnapshot(BaseModel):
    """One analysed file's place in a :class:`DashboardSeries`.

    Frozen. Exactly one of ``metrics`` / ``error`` is set: a snapshot
    either carries a fully-built :class:`DashboardMetrics` (success) or a
    failure reason (``metrics is None``) — never both, and never neither.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    file_id: str
    """32-char lowercase hex id of the analysed file, identical to the
    owning :class:`~app.contracts.uploaded_file.UploadedFile.file_id`."""

    original_filename: str
    """Display-only filename, sourced from the upload record."""

    status_date: datetime | None
    """The parsed schedule's status date (COM ``Project.StatusDate``),
    tz-aware when present. ``None`` when the schedule carried no status
    date, or when this file failed to parse / analyse — either way the
    snapshot cannot be placed on the timeline and is ordered last."""

    metrics: DashboardMetrics | None
    """The built dashboard payload for this file. ``None`` *only* when
    the file failed to parse / analyse; ``error`` then carries why."""

    error: str | None = None
    """Failure reason. Set iff ``metrics is None`` (see the validator)."""

    ordering_warning: str | None = None
    """Set when ``status_date`` is ``None`` to record that this snapshot
    could not be placed on the timeline and was ordered last."""

    @field_validator("status_date")
    @classmethod
    def _status_date_tz_aware(cls, value: datetime | None) -> datetime | None:
        """Status date must be tz-aware when present (mirrors Schedule G9).

        Guarantees every dated snapshot is mutually comparable, so neither
        the provider's ordering sort nor :meth:`_snapshots_status_date_ordered`
        can ever raise a naive-vs-aware ``TypeError`` when comparing
        ``status_date`` values. A naive datetime from a misbehaving parser
        is rejected here and (in the batch path) isolated as a per-file
        failure rather than aborting the whole series.
        """
        if value is not None and value.tzinfo is None:
            raise ValueError("status_date must be timezone-aware when present.")
        return value

    @model_validator(mode="after")
    def _metrics_xor_error(self) -> ScheduleSnapshot:
        """``metrics is None``  <=>  ``error is not None`` (exactly one)."""
        if (self.metrics is None) != (self.error is not None):
            raise ValueError(
                "exactly one of metrics / error must be set: metrics is "
                "None if and only if error is not None (a snapshot is "
                "either a success with metrics or a failure with a reason)."
            )
        return self


class DashboardSeries(BaseModel):
    """An ordered, status-date-sorted series of per-file snapshots.

    Frozen. The single payload the multi-file dashboard view renders: the
    snapshots are pre-ordered (earliest status date first, undated last)
    so the renderer carries no sorting logic of its own.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    snapshots: tuple[ScheduleSnapshot, ...]
    """Per-file snapshots, ordered earliest -> latest by ``status_date``;
    every ``status_date is None`` snapshot is ordered after all dated
    ones. The model validator enforces this invariant."""

    generated_at: datetime
    """When the series was assembled. Must be tz-aware (UTC)."""

    file_count: int
    """Number of files in the series. Must equal ``len(snapshots)``."""

    warnings: tuple[str, ...] = ()
    """Batch-level advisories (e.g. counts of failed or undated files).
    Per-snapshot detail lives on each snapshot's ``error`` /
    ``ordering_warning``."""

    @field_validator("generated_at")
    @classmethod
    def _generated_at_tz_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("generated_at must be timezone-aware.")
        return value

    @model_validator(mode="after")
    def _file_count_matches_snapshots(self) -> DashboardSeries:
        if self.file_count != len(self.snapshots):
            raise ValueError(
                f"file_count ({self.file_count}) must equal the number of "
                f"snapshots ({len(self.snapshots)})."
            )
        return self

    @model_validator(mode="after")
    def _snapshots_status_date_ordered(self) -> DashboardSeries:
        """Dated snapshots non-decreasing; undated snapshots ordered last.

        Among snapshots with a ``status_date``, the value is
        non-decreasing; every ``status_date is None`` snapshot comes after
        all dated ones.
        """
        seen_undated = False
        previous: datetime | None = None
        for snapshot in self.snapshots:
            if snapshot.status_date is None:
                seen_undated = True
                continue
            if seen_undated:
                raise ValueError(
                    "a snapshot with a status_date follows a snapshot "
                    "without one; undated snapshots must be ordered last."
                )
            if previous is not None and snapshot.status_date < previous:
                raise ValueError(
                    "snapshots are not ordered by non-decreasing status_date."
                )
            previous = snapshot.status_date
        return self
