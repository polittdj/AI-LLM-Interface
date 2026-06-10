"""Frozen Pydantic contract for consecutive snapshot-pair analysis.

Where :class:`~app.contracts.dashboard_series.DashboardSeries` carries
the per-file dashboard payloads of a multi-file session, this module
carries the *pairwise* shape: the ordered collection of consecutive
Period A / Period B analyses produced when two or more dated schedule
snapshots are run through the M9 comparator and the M11 manipulation
scoring engine.

Comparative window definition
=============================

Snapshots are ordered by ``status_date`` and paired consecutively —
each pair's Period A status date is the Acumen
``ProjectPreviousTimeNow`` anchor and its Period B status date is the
``ProjectTimeNow`` anchor (``acumen-reference``). Consecutive
status-date pairs ARE the comparative window definition: every window
runs from one status date to the next, with Period A serving as the
but-for reference per BUILD-PLAN §2.9 and
``driving-slack-and-paths §9``.

Contracts importing engine result types
(:class:`~app.engine.delta.ComparatorResult` here) follows the
precedent set by :mod:`app.contracts.manipulation_scoring`, which
imports :class:`~app.engine.driving_path_types.DrivingPathResult`.

CUI posture: this contract carries no schedule content beyond what
the wrapped engine results already expose — the file id, the
display filename, the status-date anchors, and the already-built
frozen engine emissions (``cui-compliance-constraints §2a``).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.contracts.manipulation_scoring import ManipulationScoringSummary
from app.engine.delta import ComparatorResult

__all__ = ["ExcludedSnapshot", "SeriesComparison", "SnapshotPairAnalysis"]


class ExcludedSnapshot(BaseModel):
    """A snapshot that could not participate in period pairing.

    Frozen. Emitted for inputs that cannot be placed on the
    status-date timeline (no ``ProjectTimeNow`` anchor means no
    comparative window per the module-level ordering contract).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    file_id: str
    """32-char lowercase hex id of the analysed file, identical to the
    owning :class:`~app.contracts.uploaded_file.UploadedFile.file_id`."""

    original_filename: str
    """Display-only filename, sourced from the upload record."""

    reason: str
    """Why the snapshot was excluded from pairing. Carries no file
    paths, task names, or exception text — exception class names only
    per the CUI error-string hygiene rule."""


class SnapshotPairAnalysis(BaseModel):
    """One consecutive Period A / Period B comparative window.

    Frozen. Period A is the earlier snapshot and the but-for
    reference per BUILD-PLAN §2.9 / ``driving-slack-and-paths §9``;
    its status date is the Acumen ``ProjectPreviousTimeNow`` anchor
    while Period B's is ``ProjectTimeNow``. Exactly one of
    {success, failure} holds: a success pair carries both engine
    results and no error; a failure pair carries neither result and a
    non-empty error string — never both, never a mixed state.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    period_a_file_id: str
    """``file_id`` of the Period A (earlier) snapshot."""

    period_a_original_filename: str
    """Display-only filename of the Period A snapshot."""

    period_b_file_id: str
    """``file_id`` of the Period B (later) snapshot."""

    period_b_original_filename: str
    """Display-only filename of the Period B snapshot."""

    period_a_status_date: datetime
    """Period A's ``Schedule.status_date`` — the Acumen
    ``ProjectPreviousTimeNow`` anchor. tz-aware required."""

    period_b_status_date: datetime
    """Period B's ``Schedule.status_date`` — the Acumen
    ``ProjectTimeNow`` anchor. tz-aware required; never earlier than
    ``period_a_status_date`` (validator-enforced)."""

    period_a_project_finish: datetime | None
    """``CPMResult.project_finish`` for Period A. tz-aware when
    present; ``None`` when the CPM pass produced no finish (e.g. an
    empty schedule) or on a failure pair."""

    period_b_project_finish: datetime | None
    """``CPMResult.project_finish`` for Period B. tz-aware when
    present; ``None`` when the CPM pass produced no finish or on a
    failure pair."""

    comparator_result: ComparatorResult | None
    """The M9 cross-version comparator emission for this window.
    ``None`` on a failure pair."""

    manipulation_summary: ManipulationScoringSummary | None
    """The M11 manipulation-scoring emission for this window.
    ``None`` on a failure pair."""

    error: str | None
    """Failure reason — ``"<stage> failed: <ExceptionClassName>"``.
    Non-empty iff this is a failure pair; never carries file paths,
    task names, or exception message text."""

    @field_validator("period_a_status_date", "period_b_status_date")
    @classmethod
    def _status_dates_tz_aware(cls, value: datetime) -> datetime:
        """Status-date anchors must be tz-aware (mirrors Schedule G9).

        Guarantees the pair-ordering comparison below and the
        series-level ordering validator on :class:`SeriesComparison`
        never raise a naive-vs-aware ``TypeError``.
        """
        if value.tzinfo is None:
            raise ValueError("status-date anchors must be timezone-aware.")
        return value

    @field_validator("period_a_project_finish", "period_b_project_finish")
    @classmethod
    def _project_finishes_tz_aware(cls, value: datetime | None) -> datetime | None:
        """Project finishes must be tz-aware when present (G1 parity)."""
        if value is not None and value.tzinfo is None:
            raise ValueError("project finishes must be timezone-aware when present.")
        return value

    @model_validator(mode="after")
    def _status_dates_ordered(self) -> SnapshotPairAnalysis:
        """Period B's anchor is never earlier than Period A's.

        Equal anchors are legal (a zero-elapsed-days window); the
        producer flags those with a series-level warning instead.
        """
        if self.period_b_status_date < self.period_a_status_date:
            raise ValueError(
                "period_b_status_date must be on or after "
                "period_a_status_date; Period A is the earlier snapshot "
                "by the consecutive status-date pairing contract."
            )
        return self

    @model_validator(mode="after")
    def _success_xor_failure(self) -> SnapshotPairAnalysis:
        """Exactly one of {success, failure} (mirrors ScheduleSnapshot).

        Success: both engine results present and ``error is None``.
        Failure: both engine results ``None`` and ``error`` a
        non-empty string. Any mixed state — including a partial
        result alongside an error — raises.
        """
        success = (
            self.comparator_result is not None
            and self.manipulation_summary is not None
            and self.error is None
        )
        failure = (
            self.comparator_result is None
            and self.manipulation_summary is None
            and self.error is not None
            and len(self.error) > 0
        )
        if not (success or failure):
            raise ValueError(
                "exactly one of {success, failure} must hold: a success "
                "pair carries comparator_result and manipulation_summary "
                "with error None; a failure pair carries neither result "
                "and a non-empty error. Mixed or partial states are "
                "forbidden."
            )
        return self


class SeriesComparison(BaseModel):
    """An ordered series of consecutive snapshot-pair analyses.

    Frozen. The pairs are pre-ordered by Period A status date
    (non-decreasing) so renderers carry no sorting logic; each pair is
    one comparative window per the module-level consecutive
    status-date pairing contract, with Period A as the but-for
    reference (BUILD-PLAN §2.9).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    pairs: tuple[SnapshotPairAnalysis, ...]
    """Consecutive comparative windows, ordered by
    ``period_a_status_date`` non-decreasing (validator-enforced)."""

    excluded: tuple[ExcludedSnapshot, ...]
    """Snapshots that could not participate in pairing, with the
    reason each was excluded."""

    generated_at: datetime
    """When the series was assembled. Must be tz-aware (UTC)."""

    pair_count: int
    """Number of pairs in the series. Must equal ``len(pairs)``."""

    warnings: tuple[str, ...]
    """Series-level advisories (e.g. too few dated snapshots, or
    zero-elapsed-days windows). Per-pair detail lives on each pair's
    ``error``."""

    @field_validator("generated_at")
    @classmethod
    def _generated_at_tz_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("generated_at must be timezone-aware.")
        return value

    @model_validator(mode="after")
    def _pair_count_matches_pairs(self) -> SeriesComparison:
        if self.pair_count != len(self.pairs):
            raise ValueError(
                f"pair_count ({self.pair_count}) must equal the number of "
                f"pairs ({len(self.pairs)})."
            )
        return self

    @model_validator(mode="after")
    def _pairs_status_date_ordered(self) -> SeriesComparison:
        """Pairs are ordered by non-decreasing Period A status date."""
        previous: datetime | None = None
        for pair in self.pairs:
            if previous is not None and pair.period_a_status_date < previous:
                raise ValueError(
                    "pairs are not ordered by non-decreasing "
                    "period_a_status_date."
                )
            previous = pair.period_a_status_date
        return self
