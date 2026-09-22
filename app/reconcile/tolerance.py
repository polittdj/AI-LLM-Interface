"""How close is close enough, and why the answer is stated not hidden.

Cost workbooks round. An extended cost carried to whole dollars from a
rate quoted in cents disagrees with the exact product by up to fifty
cents *and is correct*. An engine that flags that flags every row, and
an engine that flags every row is one the analyst stops reading — which
is worse than no engine, because it costs the findings that were real.

So there are two tolerances, and they are deliberately different:

* **Discovery** is loose. It is answering *does this sheet appear to
  compute this column from those two?* — a question about shape, where
  a few rounded rows must not veto the pattern.
* **Reporting** is tight. It is answering *does this particular cell
  disagree by more than rounding can explain?* — and a false positive
  here is a sentence in front of a contracting officer.

**The two are applied to the same rows, and the first draft did not do
that.** Discovery originally *excluded* conforming rows from reporting,
so a row within the loose bound was never tested against the tight one
— which made the tight bound dead code, and hid exactly the findings it
was written for. A $10,000,000 line out by 0.4% is out by **$40,000**,
comfortably inside the discovery bound and nothing like rounding. It
now votes for the pattern *and* is reported. The behaviour survived
every test until the reporting filter was deleted as a mutation and
nothing went red.

**These numbers are a judgment call, not a measurement, and no primary
source is cited because none was verified.** They are exposed as module
constants so an operator who finds them wrong can change them, and
every finding carries its own absolute and relative difference so the
analyst weighs the magnitude rather than trusting the threshold.
"""

from __future__ import annotations

DISCOVERY_RELATIVE_TOLERANCE = 0.005
"""0.5% — loose enough that rounded rows still vote for a pattern."""

DISCOVERY_ABSOLUTE_TOLERANCE = 1.0
"""One unit, for the small numbers where a relative bound is useless."""

REPORTING_RELATIVE_TOLERANCE = 0.0001
"""0.01% — a $10M figure may be out by $1,000 before it is a finding.

Tighter than discovery by a factor of fifty. A cell that merely rounds
is not reported; a cell that is wrong is.
"""

REPORTING_ABSOLUTE_TOLERANCE = 1.0
"""One unit. Whole-dollar rounding of a cents-precision product cannot
exceed this, so it absorbs the honest case and nothing else."""


def within(
    stated: float,
    implied: float,
    *,
    relative: float,
    absolute: float,
) -> bool:
    """Is ``stated`` close enough to ``implied``?

    The bound is the *larger* of the two allowances, so a small number
    is judged absolutely and a large one proportionally. Taking the
    smaller would make the absolute allowance meaningless the moment
    the relative one exceeded it, which is the bug this shape avoids.
    """
    return abs(stated - implied) <= max(absolute, relative * abs(implied))


def discovered(stated: float, implied: float) -> bool:
    """Loose comparison, for deciding a pattern exists."""
    return within(
        stated,
        implied,
        relative=DISCOVERY_RELATIVE_TOLERANCE,
        absolute=DISCOVERY_ABSOLUTE_TOLERANCE,
    )


def reportable(stated: float, implied: float) -> bool:
    """Tight comparison, inverted: True when the gap is worth reporting."""
    return not within(
        stated,
        implied,
        relative=REPORTING_RELATIVE_TOLERANCE,
        absolute=REPORTING_ABSOLUTE_TOLERANCE,
    )


__all__ = [
    "DISCOVERY_ABSOLUTE_TOLERANCE",
    "DISCOVERY_RELATIVE_TOLERANCE",
    "REPORTING_ABSOLUTE_TOLERANCE",
    "REPORTING_RELATIVE_TOLERANCE",
    "discovered",
    "reportable",
    "within",
]
