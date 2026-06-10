"""Consecutive snapshot-pair orchestration over the M9/M11 engines.

Pairs two or more analysed schedule snapshots into consecutive
Period A / Period B comparative windows and runs each window through
:func:`app.engine.comparator.compare_schedules` and
:func:`app.engine.manipulation_scoring.score_manipulation`, emitting a
frozen :class:`~app.contracts.series_comparison.SeriesComparison`.

Comparative window definition: snapshots are sorted by
``Schedule.status_date`` and paired consecutively — each window runs
from one status date (the Acumen ``ProjectPreviousTimeNow`` anchor,
Period A) to the next (``ProjectTimeNow``, Period B), with Period A as
the but-for reference per BUILD-PLAN §2.9 and
``driving-slack-and-paths §9``.

Invariants:

* Pure orchestration — neither input schedules nor CPM results are
  mutated; both engines are consumed through their frozen public
  signatures (``score_manipulation`` is frozen by BUILD-PLAN
  §2.22(h)).
* Per-pair failure isolation — an exception inside one window's
  comparator or scoring run produces a failure pair carrying only the
  stage label and the exception CLASS NAME (never ``str(exc)``, never
  partial results) and does not abort the remaining windows.
* CUI error-string hygiene — no error or exclusion string emitted
  here embeds file paths, task names, or exception message text.

The contracts import is deferred to call time (``TYPE_CHECKING`` at
module level), mirroring
:mod:`app.engine.constraint_driven_cross_version`: an eager top-level
import would resurrect the contracts/engine package-init cycle locked
in by ``tests/engine/test_no_circular_import_constraint_cross_version``.
The same applies to :func:`score_manipulation`, whose home module
eagerly imports :mod:`app.contracts.manipulation_scoring`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from app.engine.comparator import ComparatorOptions, compare_schedules
from app.engine.driving_path_types import FocusPointAnchor
from app.engine.result import CPMResult
from app.models.schedule import Schedule

if TYPE_CHECKING:
    from app.contracts.series_comparison import (
        SeriesComparison,
        SnapshotPairAnalysis,
    )


@dataclass(frozen=True, slots=True)
class SeriesAnalysisItem:
    """One analysed snapshot queued for consecutive pairing.

    Lightweight input carrier — the caller supplies the parsed
    ``Schedule`` and its engine-produced ``CPMResult`` together so the
    pairing loop never re-runs CPM (the CPM engine is the sole
    producer of CPM data per BUILD-PLAN §2.17).
    """

    file_id: str
    original_filename: str
    schedule: Schedule
    cpm_result: CPMResult


def _analyze_pair(
    item_a: SeriesAnalysisItem,
    item_b: SeriesAnalysisItem,
    *,
    focus_spec: FocusPointAnchor,
    comparator_options: ComparatorOptions | None,
) -> SnapshotPairAnalysis:
    """Run one comparative window, isolating any engine failure.

    On any exception from either stage the pair degrades to a failure
    record carrying ``"<stage> failed: <ExceptionClassName>"`` — the
    exception class name only, never the message (CUI hygiene), and
    never a partial result (a comparator success followed by a
    scoring failure discards the comparator emission).
    """
    from app.contracts.series_comparison import SnapshotPairAnalysis
    from app.engine.manipulation_scoring import score_manipulation

    stage = "comparator"
    try:
        comparator_result = compare_schedules(
            item_a.schedule, item_b.schedule, comparator_options
        )
        stage = "manipulation scoring"
        manipulation_summary = score_manipulation(
            item_a.schedule,
            item_b.schedule,
            item_a.cpm_result,
            item_b.cpm_result,
            focus_spec,
        )
    except Exception as exc:
        return SnapshotPairAnalysis(
            period_a_file_id=item_a.file_id,
            period_a_original_filename=item_a.original_filename,
            period_b_file_id=item_b.file_id,
            period_b_original_filename=item_b.original_filename,
            period_a_status_date=item_a.schedule.status_date,
            period_b_status_date=item_b.schedule.status_date,
            period_a_project_finish=None,
            period_b_project_finish=None,
            comparator_result=None,
            manipulation_summary=None,
            error=f"{stage} failed: {type(exc).__name__}",
        )

    return SnapshotPairAnalysis(
        period_a_file_id=item_a.file_id,
        period_a_original_filename=item_a.original_filename,
        period_b_file_id=item_b.file_id,
        period_b_original_filename=item_b.original_filename,
        period_a_status_date=item_a.schedule.status_date,
        period_b_status_date=item_b.schedule.status_date,
        period_a_project_finish=item_a.cpm_result.project_finish,
        period_b_project_finish=item_b.cpm_result.project_finish,
        comparator_result=comparator_result,
        manipulation_summary=manipulation_summary,
        error=None,
    )


def analyze_consecutive_pairs(
    items: Sequence[SeriesAnalysisItem],
    *,
    focus_spec: FocusPointAnchor = FocusPointAnchor.PROJECT_FINISH,
    comparator_options: ComparatorOptions | None = None,
) -> SeriesComparison:
    """Pair snapshots consecutively by status date and analyse each pair.

    Behaviour:

    1. Items whose ``schedule.status_date`` is ``None`` cannot be
       placed on the timeline and land on ``excluded``.
    2. Dated items are sorted by status date ascending (stable —
       equal dates keep input order) and paired consecutively:
       ``(dated[i], dated[i + 1])`` with the earlier snapshot as
       Period A.
    3. Fewer than two dated items yields an empty ``pairs`` tuple and
       an explanatory series-level warning.
    4. A pair whose two status dates are equal is still analysed; a
       series-level warning names the two filenames and records the
       zero-elapsed-days window.
    5. Each pair runs in isolation — one failing window degrades to a
       failure pair without aborting the others (see
       :func:`_analyze_pair`).

    Determinism: identical inputs produce identical output modulo
    ``generated_at``.

    Args:
        items: analysed snapshots in upload order.
        focus_spec: Focus Point anchor handed to the M11 scoring
            engine; defaults to the project-finish anchor.
        comparator_options: optional M9 comparator knobs; ``None``
            selects the canonical defaults.

    Returns:
        :class:`~app.contracts.series_comparison.SeriesComparison` —
        frozen Pydantic v2 model.

    Raises:
        ValueError: any item carries a ``None`` ``cpm_result``
            (defensive — the dataclass typing notwithstanding); the
            CPM engine is the sole producer of CPM data per
            BUILD-PLAN §2.17, mirroring
            :func:`app.engine.driving_path.trace_driving_path`.
    """
    from app.contracts.series_comparison import ExcludedSnapshot, SeriesComparison

    for item in items:
        if item.cpm_result is None:
            raise ValueError(
                "analyze_consecutive_pairs requires a non-None cpm_result "
                "on every item; the CPM engine is the sole producer of CPM "
                "data per BUILD-PLAN §2.17"
            )

    excluded: list[ExcludedSnapshot] = []
    dated: list[SeriesAnalysisItem] = []
    for item in items:
        if item.schedule.status_date is None:
            excluded.append(
                ExcludedSnapshot(
                    file_id=item.file_id,
                    original_filename=item.original_filename,
                    reason=(
                        "snapshot has no status date and cannot "
                        "participate in period pairing"
                    ),
                )
            )
        else:
            dated.append(item)

    # Stable sort: equal status dates keep input order, so the earlier
    # upload stays Period A inside a zero-elapsed window.
    dated.sort(key=lambda item: item.schedule.status_date)

    warnings: list[str] = []
    if len(dated) < 2:
        warnings.append(
            "at least two dated snapshots are required for consecutive "
            f"period pairing; received {len(dated)}"
        )

    pairs: list[SnapshotPairAnalysis] = []
    for i in range(len(dated) - 1):
        item_a = dated[i]
        item_b = dated[i + 1]
        if item_a.schedule.status_date == item_b.schedule.status_date:
            warnings.append(
                f"snapshots {item_a.original_filename!r} and "
                f"{item_b.original_filename!r} share the same status "
                "date; the period between them has zero elapsed days"
            )
        pairs.append(
            _analyze_pair(
                item_a,
                item_b,
                focus_spec=focus_spec,
                comparator_options=comparator_options,
            )
        )

    return SeriesComparison(
        pairs=tuple(pairs),
        excluded=tuple(excluded),
        generated_at=datetime.now(tz=UTC),
        pair_count=len(pairs),
        warnings=tuple(warnings),
    )


__all__ = [
    "SeriesAnalysisItem",
    "analyze_consecutive_pairs",
]
