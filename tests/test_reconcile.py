"""The arithmetic layer, and the false positive that nearly sank it.

This package exists because the operator's five questions are claims
about numbers, and three of them — do these documents contradict each
other, what are the top cost risks worth, are any estimates
unreasonable — are at bottom arithmetic. Asking a language model to
multiply hours by a rate over pipe-delimited text is asking it to do
the one thing it is least reliable at, over the material where being
wrong is most expensive, in a tool whose chat surface then printed *Figures
are computed by the engine, not by the model*.

**The most important test in this file asserts silence.**
``test_an_arithmetic_ramp_is_not_a_total_row`` pins a defect found by
running the engine against a *correct* sheet during development. With
``MIN_RUN_LENGTH = 2``, a detail column reading ``100, 200, 300`` made
the third value the sum of the two above it — because that is what a
ramp does — so two columns "agreed" row 3 was a total row and a third
column that did not ramp was reported as a discrepancy in a sheet with
nothing wrong with it. Cost spreads are full of ramps. An engine that
fires on correct sheets is worse than no engine, because the analyst
stops reading it and believes the sheet was checked.

Every rule here is therefore tested twice: once that it fires on the
broken case, and once that it stays quiet on the sound one. The second
assertion is the one that keeps the first worth having.
"""

from __future__ import annotations

import pytest

from app.reconcile import (
    MAX_FINDINGS_PER_SHEET,
    Finding,
    Grid,
    column_letter,
    find_product_breaks,
    find_total_breaks,
    reconcile,
    render,
)
from app.reconcile import products as products_module
from app.reconcile import tolerance as tolerance_module
from app.reconcile import totals as totals_module


def grid(*rows: tuple[float | None, ...], sheet: str = "S") -> Grid:
    return Grid(rows=tuple(rows), sheet=sheet)


def labour(hours_and_rates, extended=None):
    """A labour table: column B hours, C rate, D extended."""
    built = []
    for index, (hours, rate) in enumerate(hours_and_rates):
        value = hours * rate if extended is None else extended[index]
        built.append((None, float(hours), float(rate), float(value)))
    return grid(*built)


class TestColumnLetter:
    @pytest.mark.parametrize(
        ("index", "letter"),
        [(0, "A"), (1, "B"), (25, "Z"), (26, "AA"), (27, "AB"), (51, "AZ"), (52, "BA")],
    )
    def test_positions_map_to_letters(self, index: int, letter: str) -> None:
        assert column_letter(index) == letter

    def test_the_extractor_uses_this_exact_function(self) -> None:
        """Two definitions of this would drift, and a citation would lie.

        The rendered text says ``D2`` and a finding says ``D2``. If those
        came from two implementations, a divergence past column Z would
        make a finding point at a cell the analyst cannot find.
        """
        from app.documents import xlsx

        assert xlsx._column_letter is column_letter


class TestTheGridRefusesToInventValues:
    def test_out_of_range_reads_are_none_not_errors(self) -> None:
        g = grid((None, 1.0))
        assert g.value(99, 0) is None
        assert g.value(0, 99) is None
        assert g.value(-1, 0) is None

    def test_width_is_the_widest_row(self) -> None:
        assert grid((1.0,), (1.0, 2.0, 3.0)).width == 3

    def test_an_empty_grid_has_no_width(self) -> None:
        assert Grid(rows=()).width == 0

    def test_coordinates_are_one_based_rows(self) -> None:
        assert grid((1.0,)).coordinate(0, 3) == "D1"


class TestFindingArithmetic:
    def _finding(self, stated: float, implied: float) -> Finding:
        return Finding(
            kind="k",
            sheet="S",
            coordinate="D2",
            stated=stated,
            implied=implied,
            inputs=(),
            explanation="",
            support=1,
            tested=1,
        )

    def test_difference_is_signed_from_the_stated_value(self) -> None:
        assert self._finding(110.0, 100.0).difference == pytest.approx(10.0)
        assert self._finding(90.0, 100.0).difference == pytest.approx(-10.0)

    def test_relative_difference_is_zero_when_implied_is_zero(self) -> None:
        """Never a ZeroDivisionError in the middle of an analyst's upload."""
        assert self._finding(5.0, 0.0).relative_difference == 0.0

    def test_magnitude_is_unsigned(self) -> None:
        assert self._finding(90.0, 100.0).magnitude == pytest.approx(10.0)


class TestTolerance:
    def test_the_bound_is_the_larger_of_the_two_allowances(self) -> None:
        """Taking the smaller would make the absolute allowance dead."""
        assert tolerance_module.within(
            1_000_100.0, 1_000_000.0, relative=0.001, absolute=1.0
        )
        assert tolerance_module.within(1.5, 1.0, relative=0.0, absolute=1.0)

    def test_reporting_is_far_tighter_than_discovery(self) -> None:
        assert (
            tolerance_module.REPORTING_RELATIVE_TOLERANCE
            < tolerance_module.DISCOVERY_RELATIVE_TOLERANCE
        )

    def test_whole_dollar_rounding_of_a_cents_rate_is_not_reportable(self) -> None:
        exact = 1163 * 185.57
        assert tolerance_module.reportable(round(exact), exact) is False

    def test_the_absolute_allowance_is_what_protects_small_figures(self) -> None:
        """Found by mutation: zeroing the absolute tolerance changed nothing.

        At $215,818 the relative allowance alone absorbs half-dollar
        rounding, so every test using large figures passed with the
        absolute allowance set to zero — it looked protected and was
        not. A small extended cost is where it actually binds: three
        hours at $185.57 is $556.71, rounded to $557, and 0.29 exceeds
        0.0001 x 556.71. Without the absolute floor this reports a
        correctly rounded cell as a discrepancy.
        """
        exact = 3 * 185.57
        assert abs(round(exact) - exact) > (
            tolerance_module.REPORTING_RELATIVE_TOLERANCE * exact
        )
        assert tolerance_module.reportable(round(exact), exact) is False


class TestProductBreaks:
    def test_one_bad_row_among_good_ones_is_found(self) -> None:
        g = labour(
            [(1200, 185.50), (800, 92.25), (450, 145.00), (300, 210.00)],
            extended=[222600.0, 73800.0, 70000.0, 63000.0],
        )
        findings = find_product_breaks(g)
        assert [f.coordinate for f in findings] == ["D3"]
        assert findings[0].inputs == ("B3", "C3")
        assert findings[0].implied == pytest.approx(65250.0)

    def test_a_correct_table_yields_nothing(self) -> None:
        g = labour([(1200, 185.50), (800, 92.25), (450, 145.00), (300, 210.00)])
        assert find_product_breaks(g) == []

    def test_whole_dollar_rounding_does_not_fire(self) -> None:
        """The false positive that would flag every real workbook."""
        g = grid(
            *[
                (None, float(h), 185.57, float(round(h * 185.57)))
                for h in (1163, 947, 1580, 802, 1291)
            ]
        )
        assert find_product_breaks(g) == []

    def test_rounding_on_small_figures_does_not_fire_either(self) -> None:
        """The case the large-figure test above silently failed to cover.

        A short labour line of a few hours rounds to a figure where the
        relative allowance is pennies. This is the row that fires if the
        absolute floor is removed.
        """
        g = grid(
            *[
                (None, float(h), 185.57, float(round(h * 185.57)))
                for h in (3, 4, 6, 7, 9)
            ]
        )
        assert find_product_breaks(g) == []

    def test_a_column_of_ones_establishes_nothing(self) -> None:
        """``x * 1 == x`` holds everywhere and would bury real findings."""
        g = grid(
            (None, 1.0, 500.0, 500.0),
            (None, 1.0, 600.0, 600.0),
            (None, 1.0, 700.0, 700.0),
            (None, 1.0, 800.0, 999.0),
        )
        assert find_product_breaks(g) == []

    def test_two_supporting_rows_are_not_a_pattern(self) -> None:
        g = labour([(10, 20), (30, 40)], extended=[200.0, 9999.0])
        assert find_product_breaks(g) == []

    def test_a_table_that_mostly_disagrees_yields_nothing(self) -> None:
        """Half a sheet breaking is not one broken row; it is no pattern."""
        g = grid(
            *[(None, 10.0 + n, 20.0, (10.0 + n) * 20.0) for n in range(3)],
            *[(None, 10.0 + n, 20.0, 1.0) for n in range(3, 9)],
        )
        assert find_product_breaks(g) == []

    def test_a_lone_exception_in_a_short_table_still_fires(self) -> None:
        """Three correct rows and one wrong is 0.75 — below the fraction.

        Silencing it would make the commonest shape in a subcontractor
        volume permanently unexaminable.
        """
        g = labour([(10, 20), (30, 40), (50, 60), (70, 80)], extended=[200.0, 1200.0, 3000.0, 1.0])
        assert [f.coordinate for f in find_product_breaks(g)] == ["D4"]

    def test_the_pattern_is_verified_beyond_the_discovery_sample(self) -> None:
        """Discovery is sampled; verification is not. A break past the
        sample window must still be found."""
        rows = [(None, float(h), 100.0, float(h) * 100.0) for h in range(2, 90)]
        rows[-1] = (None, 89.0, 100.0, 1.0)
        g = grid(*rows)
        assert len(rows) > products_module.DISCOVERY_SAMPLE_ROWS
        assert [f.coordinate for f in find_product_breaks(g)] == [
            f"D{len(rows)}"
        ]

    def test_a_grid_too_narrow_to_hold_a_triple_is_skipped(self) -> None:
        assert find_product_breaks(grid((None, 2.0), (None, 3.0), (None, 4.0))) == []


class TestTotalBreaks:
    def test_a_column_that_does_not_foot_is_found(self) -> None:
        g = grid(
            (None, 100.0, 1000.0, 50.0),
            (None, 200.0, 2000.0, 60.0),
            (None, 300.0, 3000.0, 70.0),
            (None, 600.0, 9999.0, 180.0),
        )
        findings = find_total_breaks(g)
        assert [f.coordinate for f in findings] == ["C4"]
        assert findings[0].inputs == ("C1:C3",)
        assert findings[0].implied == pytest.approx(6000.0)

    def test_an_arithmetic_ramp_is_not_a_total_row(self) -> None:
        """THE regression. A correct sheet must produce nothing.

        With ``MIN_RUN_LENGTH = 2`` this grid reported ``D3`` as a
        discrepancy, because ``100 + 200 == 300`` and
        ``1000 + 2000 == 3000`` made two columns agree that row 3 was a
        total row. It is a ramp. Cost spreads are full of ramps.
        """
        g = grid(
            (None, 100.0, 1000.0, 50.0),
            (None, 200.0, 2000.0, 60.0),
            (None, 300.0, 3000.0, 70.0),
            (None, 600.0, 6000.0, 180.0),
        )
        assert find_total_breaks(g) == []

    def test_a_ramp_with_no_total_at_all_is_silent(self) -> None:
        g = grid(*[(None, 100.0 * n, 1000.0 * n, 50.0 * n) for n in range(1, 6)])
        assert find_total_breaks(g) == []

    def test_one_agreeing_column_is_not_enough(self) -> None:
        """A single column footing is a coincidence generator."""
        g = grid(
            (None, 100.0, 7.0),
            (None, 200.0, 11.0),
            (None, 300.0, 13.0),
            (None, 600.0, 999.0),
        )
        assert find_total_breaks(g) == []

    def test_a_run_stops_at_a_gap(self) -> None:
        """A run reading through a blank would add the block above in.

        Rows 1-2 are a previous block. The total at row 6 covers rows
        4-5 only, and a rule that swallowed the gap would call it wrong.
        """
        g = grid(
            (None, 500.0, 5000.0, 900.0),
            (None, 500.0, 5000.0, 900.0),
            (None, None, None, None),
            (None, 10.0, 20.0, 30.0),
            (None, 20.0, 40.0, 60.0),
            (None, 30.0, 60.0, 90.0),
            (None, 60.0, 120.0, 9999.0),
        )
        findings = find_total_breaks(g)
        assert [f.coordinate for f in findings] == ["D7"]
        assert findings[0].inputs == ("D4:D6",)

    def test_an_unreadable_cell_stops_a_rule_and_never_satisfies_one(self) -> None:
        """A formula with no cached result must not be treated as zero."""
        g = grid(
            (None, 100.0, 1000.0, 50.0),
            (None, 200.0, 2000.0, 60.0),
            (None, 300.0, 3000.0, 70.0),
            (None, 600.0, 6000.0, None),
        )
        assert find_total_breaks(g) == []


class TestTheEngineRanksAndBounds:
    def test_the_largest_discrepancy_comes_first(self) -> None:
        """Ranked by magnitude, because the biggest number matters most.

        Twelve rows with two breaks keeps the pattern above its support
        threshold — two breaks in six rows is 0.67 and is correctly
        rejected as "no pattern", which is the thresholds working.
        """
        rows = [(None, float(n), 100.0, float(n) * 100.0) for n in range(2, 14)]
        rows[3] = (None, 5.0, 100.0, 900.0)  # out by 400
        rows[7] = (None, 9.0, 100.0, 9_000_000.0)  # out by ~9M
        findings = reconcile(grid(*rows))
        assert [f.coordinate for f in findings] == ["D8", "D4"]
        assert findings[0].magnitude > findings[1].magnitude

    def test_one_cell_is_reported_once(self) -> None:
        """A hard-typed subtotal breaks a product AND fails to foot.

        Found by mutation: the previous version of this test used a
        grid where no cell could break both rules, so deleting the
        deduplication changed nothing and the test looked like a
        control while guarding an empty case.

        Here ``D6`` is a total row in three columns *and* sits in a
        table where B x C = D. Both rules fire on it. Reported twice it
        reads as two problems in a proposal that has one.
        """
        g = grid(
            (None, 2.0, 10.0, 20.0, 4.0),
            (None, 3.0, 10.0, 30.0, 6.0),
            (None, 4.0, 10.0, 40.0, 8.0),
            (None, 5.0, 10.0, 50.0, 10.0),
            (None, 6.0, 10.0, 60.0, 12.0),
            (None, 20.0, 50.0, 9999.0, 40.0),
        )
        assert len(find_product_breaks(g)) == 1
        assert len(find_total_breaks(g)) == 1

        findings = reconcile(g)
        assert [f.coordinate for f in findings] == ["D6"]
        assert findings[0].kind == "column_total"
        assert findings[0].implied == pytest.approx(200.0)

    def test_the_larger_of_two_rules_on_one_cell_wins(self) -> None:
        """Not an arbitrary tie-break: the bigger discrepancy is the story."""
        g = grid(
            (None, 2.0, 10.0, 20.0, 4.0),
            (None, 3.0, 10.0, 30.0, 6.0),
            (None, 4.0, 10.0, 40.0, 8.0),
            (None, 5.0, 10.0, 50.0, 10.0),
            (None, 6.0, 10.0, 60.0, 12.0),
            (None, 20.0, 50.0, 9999.0, 40.0),
        )
        product = next(f for f in find_product_breaks(g) if f.coordinate == "D6")
        total = next(f for f in find_total_breaks(g) if f.coordinate == "D6")
        assert total.magnitude > product.magnitude
        assert reconcile(g)[0].magnitude == pytest.approx(total.magnitude)

    def test_render_is_empty_when_nothing_fired(self) -> None:
        assert render([], sheet="S") == ""

    def test_render_says_these_are_the_checks_that_fired(self) -> None:
        """Silence means no rule fired, not that the sheet is correct."""
        g = labour([(10, 20), (30, 40), (50, 60), (70, 80)], extended=[200.0, 1200.0, 3000.0, 1.0])
        text = render(reconcile(g), sheet="S")
        assert "FIRED" in text
        assert "no readable value are not checked" in text

    def test_render_says_computed_not_inferred(self) -> None:
        g = labour([(10, 20), (30, 40), (50, 60), (70, 80)], extended=[200.0, 1200.0, 3000.0, 1.0])
        assert "not inferred by a model" in render(reconcile(g), sheet="S")

    def test_every_line_carries_its_support(self) -> None:
        g = labour(
            [(10, 20), (30, 40), (50, 60), (70, 80)],
            extended=[200.0, 1200.0, 3000.0, 1.0],
        )
        rendered = render(reconcile(g), sheet="S").splitlines()
        first = [line for line in rendered if line.startswith("- ")][0]
        assert "comparable rows" in first

    def test_truncation_states_the_true_count(self) -> None:
        """A capped report must never read as a complete one.

        The sheet is sized so the breaks stay within the support
        fraction: 30 breaks need at least 150 rows to remain one broken
        row in a consistent table rather than a table with no pattern.
        """
        breaks = MAX_FINDINGS_PER_SHEET + 5
        rows = [(None, float(n), 100.0, float(n) * 100.0) for n in range(2, 202)]
        for index in range(breaks):
            hours = rows[index][1]
            rows[index] = (None, hours, 100.0, 1.0)
        findings = reconcile(grid(*rows))
        assert len(findings) == breaks
        text = render(findings, sheet="S")
        assert text.count("\n- ") == MAX_FINDINGS_PER_SHEET + 1  # + the notice
        assert f"of {breaks} not listed" in text
        assert f"[{breaks - MAX_FINDINGS_PER_SHEET} further finding" in text


class TestThresholdsAreNamedNotBuried:
    """Every judgment call is a module constant an operator can change."""

    def test_each_threshold_is_exposed(self) -> None:
        assert products_module.MIN_SUPPORTING_ROWS >= 3
        assert products_module.MIN_SUPPORT_FRACTION > 0
        assert products_module.TRIVIAL_OPERAND_LIMIT >= 1.0
        assert totals_module.MIN_AGREEING_COLUMNS >= 2
        assert totals_module.MIN_RUN_LENGTH >= 3


class TestTheTightBoundIsNotDeadCode:
    """Found by mutation: deleting the reporting filter changed nothing.

    The first draft excluded rows that conformed within the *discovery*
    bound from reporting at all. Since discovery is fifty times looser,
    every row that reached the reporting check had already failed a
    stricter test — so the reporting bound could be deleted with no
    test going red, and, worse, the findings it existed to catch could
    never be produced.

    A $10,000,000 line out by 0.4% is out by $40,000. That is well
    inside the discovery bound and nothing like rounding, and it is
    precisely the sort of number a cost analyst is looking for.
    """

    def test_a_deviation_inside_the_discovery_bound_is_still_reported(
        self,
    ) -> None:
        exact = 10_000_000.0
        stated = exact * 1.004  # 0.4% — inside discovery, far outside rounding
        rows = [(None, 100_000.0, 100.0, exact) for _ in range(9)]
        rows.append((None, 100_000.0, 100.0, stated))
        findings = find_product_breaks(grid(*rows))
        assert [f.coordinate for f in findings] == ["D10"]
        assert findings[0].magnitude == pytest.approx(40_000.0)

    def test_that_row_still_counts_toward_the_pattern(self) -> None:
        """It conforms enough to show the pattern exists, and still deviates.

        Both are true and the finding states both, so the reader is not
        asked to take the threshold on trust.
        """
        exact = 10_000_000.0
        rows = [(None, 100_000.0, 100.0, exact) for _ in range(9)]
        rows.append((None, 100_000.0, 100.0, exact * 1.004))
        finding = find_product_breaks(grid(*rows))[0]
        assert finding.support == finding.tested == 10

    def test_rounding_at_that_scale_is_still_silent(self) -> None:
        """The tight bound scales, so a rounded ten-million-dollar line
        is not swept up with the 0.4% one."""
        rows = [
            (None, 100_000.0, 100.007, float(round(100_000.0 * 100.007)))
            for _ in range(10)
        ]
        assert find_product_breaks(grid(*rows)) == []

    def test_a_subtotal_inside_the_discovery_bound_is_reported_too(self) -> None:
        g = grid(
            (None, 1_000_000.0, 2_000_000.0, 50.0),
            (None, 1_000_000.0, 2_000_000.0, 60.0),
            (None, 1_000_000.0, 2_000_000.0, 70.0),
            (None, 3_000_000.0, 6_012_000.0, 180.0),
        )
        findings = find_total_breaks(g)
        assert [f.coordinate for f in findings] == ["C4"]
        assert findings[0].magnitude == pytest.approx(12_000.0)


class TestDiscoveryLooksBeyondTheFirstRow:
    """Found by mutation: cutting the sample to one row changed nothing.

    Every grid in this file had its pattern visible in the first usable
    row, so a sample of one found it. A sheet whose opening rows are the
    broken ones is the case that needs a window.
    """

    def test_a_coincidence_in_row_one_must_not_consume_the_window(
        self,
    ) -> None:
        """The sharp case, and the first version of this test missed it.

        A broken opening row that proposes *nothing* never consumes the
        sample, so shrinking the window to one row still reached the
        real pattern and the mutation survived. The case that bites is
        an opening row proposing a **different, coincidental** triple:
        here ``B1 x C1`` lands on ``E1`` by accident. With a window of
        one, that coincidence is the only hypothesis ever tested, it
        fails verification, and the genuine break at ``D12`` is never
        found.
        """
        rows = [(None, 2.0, 3.0, 99.0, 6.0)]
        rows += [(None, float(n), 11.0, float(n) * 11.0, 7.0) for n in range(3, 13)]
        rows.append((None, 13.0, 11.0, 9999.0, 7.0))

        findings = find_product_breaks(grid(*rows))
        assert "D12" in {f.coordinate for f in findings}

    def test_the_coincidental_triple_itself_is_never_reported(self) -> None:
        """It holds in one row of twelve. That is not a pattern."""
        rows = [(None, 2.0, 3.0, 99.0, 6.0)]
        rows += [(None, float(n), 11.0, float(n) * 11.0, 7.0) for n in range(3, 13)]
        rows.append((None, 13.0, 11.0, 9999.0, 7.0))

        assert not any(
            f.coordinate.startswith("E") for f in find_product_breaks(grid(*rows))
        )


class TestTheCarriedRunMatchesReWalkingIt:
    """The totals scan keeps a running block rather than re-walking.

    Re-walking the unbroken run above every cell is quadratic in the
    sheet's height: profiled on one 800-row, 40-column worksheet it made
    twenty-five million value reads and took 25 seconds. Carrying the
    block start, sum and length forward makes it one read per cell —
    measured at 0.017s for the same sheet.

    The optimisation is only safe if it computes the same thing, so
    these pin the behaviour a re-walk would have produced, including
    the parts that are arguably odd.
    """

    def test_a_total_row_joins_the_block_beneath_it(self) -> None:
        """Odd but deliberate, and unchanged from the re-walking version.

        A subtotal is a number in the column, so the block continuing
        past it includes it. Re-walking found exactly this, and quietly
        "improving" it here would change results while claiming to be a
        speed-up.
        """
        g = grid(
            (None, 10.0, 100.0, 1.5),
            (None, 20.0, 200.0, 2.5),
            (None, 30.0, 300.0, 3.5),
            (None, 60.0, 600.0, 7.5),  # subtotal of the three above
            (None, 40.0, 400.0, 4.5),
            (None, 50.0, 500.0, 5.5),
            # B and C foot over the whole block *including* the
            # subtotal at row 4 — 210 and 2100, not the detail-only 150
            # and 1500. That double count is what a re-walk produced and
            # is therefore what this must produce.
            (None, 210.0, 2100.0, 99.0),
        )
        findings = find_total_breaks(g)
        assert [f.coordinate for f in findings] == ["D7"]
        assert findings[0].inputs == ("D1:D6",)
        assert findings[0].implied == pytest.approx(25.0)

    def test_a_gap_resets_the_block_in_that_column_only(self) -> None:
        """Columns keep independent blocks. A hole in one must not
        truncate the run in another."""
        g = grid(
            (None, 500.0, 5.0, 7.0),
            (None, 500.0, 6.0, 8.0),
            (None, None, 7.0, 9.0),
            (None, 10.0, 8.0, 10.0),
            (None, 20.0, 9.0, 11.0),
            (None, 30.0, 10.0, 12.0),
            (None, 60.0, 45.0, 9999.0),
        )
        findings = find_total_breaks(g)
        assert [f.coordinate for f in findings] == ["D7"]
        # B restarted after the gap; C never did.
        assert "B7" in findings[0].explanation
        assert "C7" in findings[0].explanation
        assert findings[0].implied == pytest.approx(57.0)

    def test_a_tall_sheet_completes_without_quadratic_blowup(self) -> None:
        """Not a timing assertion — a shape assertion.

        Timings are flaky in CI. What is pinned is that a tall sheet
        yields the one planted finding and not a cascade, which a run
        that lost its boundaries would produce.
        """
        rows = [(None, 1.0, 10.0, 100.0) for _ in range(2000)]
        rows.append((None, 2000.0, 20000.0, 999.0))
        findings = find_total_breaks(grid(*rows))
        assert [f.coordinate for f in findings] == ["D2001"]
