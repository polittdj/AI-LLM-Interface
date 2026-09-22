"""Can a figure in an extracted workbook be cited and checked?

Everything the operator wants to ask of a cost submission — are these
documents internally inconsistent, what are the top cost risks and what
are their values, is an element of cost missing — is a claim about a
number. A claim about a number that cannot be traced back to a cell is
not evidence; it is an assertion the analyst has to take on faith, in a
tool sold on the opposite.

Two defects stood between the extractor and that, and both were silent.

**Rows had no identity.** The renderer emitted one line per non-blank
row with nothing naming which row it was, so a figure could be cited no
more precisely than to its worksheet. A reader could count lines, but
blank rows are skipped, so the count and the row number diverge by an
amount that changes down the sheet.

**Uncached formulas were dropped, silently, in the case that matters.**
``openpyxl`` cannot evaluate formulas; with ``data_only=True`` a formula
with no cached result is indistinguishable from an empty cell. The
extractor warned only when a sheet rendered *entirely* blank — so a cost
sheet with typed labour rows and formula totals produced no warning at
all, and every extended cost and every total simply vanished. Worse,
because the renderer trims trailing blanks, a dropped total at the end
of a row shortened the row, leaving four column headers above a
three-column row. Measured before the fix, on a four-row sheet:

    Category | Hours | Rate | Extended
    Sr Engineer | 1200 | 185.5
    Technician | 800 | 92.25
    TOTAL

A model reading that will take 185.5 for the extended cost.
"""

from __future__ import annotations

import pathlib
import re
import zipfile

import pytest

from app.documents.xlsx import (
    FORMULA_COORDINATE_REPORT_LIMIT,
    UNCACHED_FORMULA_MARKER,
    XlsxExtractor,
)

openpyxl = pytest.importorskip("openpyxl")


def _cost_sheet(path: pathlib.Path) -> pathlib.Path:
    """Two labour rows and a total. Totals are formulas, as they are in life."""
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "CostVol"
    sheet.append(["Category", "Hours", "Rate", "Extended"])
    sheet.append(["Sr Engineer", 1200, 185.50, "=B2*C2"])
    sheet.append(["Technician", 800, 92.25, "=B3*C3"])
    sheet.append(["TOTAL", "=SUM(B2:B3)", None, "=SUM(D2:D3)"])
    workbook.save(path)
    return path


def _with_cached_result(path: pathlib.Path, target: pathlib.Path) -> pathlib.Path:
    """Forge a workbook where one formula carries a cached result.

    ``openpyxl`` cannot write a formula cache, so the only way to build
    the cached case is to rewrite the sheet XML. The member is addressed
    **by name**, never by searching the archive for a zip signature:
    ``HANDOFF.md §8.1x`` records a fixture that patched the first
    ``PK\\x03\\x04`` it found and hit an inner workbook, because an
    ``.xlsx`` is itself a zip.
    """
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        member = "xl/worksheets/sheet1.xml"
        xml = archive.read(member).decode()
        patched = xml.replace("<f>B2*C2</f><v></v>", "<f>B2*C2</f><v>222600</v>")
        assert patched != xml, "the cache injection did not apply"
        with zipfile.ZipFile(target, "w") as out:
            for name in names:
                payload = (
                    patched.encode() if name == member else archive.read(name)
                )
                out.writestr(name, payload)
    return target


class TestEveryFigureCarriesItsRow:
    def test_each_rendered_row_is_prefixed_with_its_number(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc = XlsxExtractor().extract(_cost_sheet(tmp_path / "c.xlsx"))
        text = doc.sections[0].text
        assert "1| Category | Hours | Rate | Extended" in text
        assert "2| Sr Engineer | 1200 | 185.5" in text

    def test_the_number_is_the_worksheet_row_not_the_rendered_line(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The defect that would make every citation wrong by a varying amount.

        Content starts at row 10 and has a gap inside it. Numbering by
        rendered line would call these 1 and 2.
        """
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Gapped"
        sheet["A10"] = "first"
        sheet["A14"] = "second"
        path = tmp_path / "gapped.xlsx"
        workbook.save(path)

        text = XlsxExtractor().extract(path).sections[0].text
        assert "10| first" in text
        assert "14| second" in text
        assert "1| first" not in text
        assert "2| second" not in text

    def test_a_column_guide_heads_each_sheet(self, tmp_path: pathlib.Path) -> None:
        text = XlsxExtractor().extract(_cost_sheet(tmp_path / "c.xlsx")).sections[0].text
        assert text.splitlines()[0] == "#| A | B | C | D"

    def test_the_guide_is_as_wide_as_the_widest_rendered_row(
        self, tmp_path: pathlib.Path
    ) -> None:
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(["a"])
        sheet.append(["a", "b", "c"])
        path = tmp_path / "ragged.xlsx"
        workbook.save(path)

        assert (
            XlsxExtractor().extract(path).sections[0].text.splitlines()[0]
            == "#| A | B | C"
        )

    def test_a_column_letter_past_z_is_two_letters(self) -> None:
        from app.documents.xlsx import _column_letter

        assert _column_letter(0) == "A"
        assert _column_letter(25) == "Z"
        assert _column_letter(26) == "AA"
        assert _column_letter(27) == "AB"
        assert _column_letter(51) == "AZ"
        assert _column_letter(52) == "BA"


class TestAnUncachedFormulaIsMarkedWhereItSits:
    @pytest.fixture
    def doc(self, tmp_path: pathlib.Path):
        return XlsxExtractor().extract(_cost_sheet(tmp_path / "c.xlsx"))

    def test_the_cell_is_not_dropped(self, doc) -> None:
        assert UNCACHED_FORMULA_MARKER in doc.sections[0].text

    def test_the_row_keeps_its_width_so_the_columns_still_line_up(
        self, doc
    ) -> None:
        """The trailing-trim defect. Four headers must not sit over three cells."""
        lines = doc.sections[0].text.splitlines()
        header = next(line for line in lines if line.startswith("1| "))
        labour = next(line for line in lines if line.startswith("2| "))
        assert header.count(" | ") == labour.count(" | ")

    def test_the_marker_lands_in_the_extended_column_not_the_rate_column(
        self, doc
    ) -> None:
        labour = next(
            line
            for line in doc.sections[0].text.splitlines()
            if line.startswith("2| ")
        )
        fields = labour.split("| ", 1)[1].split(" | ")
        assert fields[2] == "185.5"
        assert fields[3] == UNCACHED_FORMULA_MARKER

    def test_the_warning_names_every_coordinate(self, doc) -> None:
        warning = next(w for w in doc.warnings if "no cached result" in w)
        for coordinate in ("D2", "D3", "B4", "D4"):
            assert coordinate in warning

    def test_the_warning_count_agrees_with_the_markers_rendered(self, doc) -> None:
        """Two surfaces, one fact. Assert the agreement, per ``§8.1o``.

        A test pinning only the warning passes identically if the
        renderer stops emitting markers, and vice versa.
        """
        warning = next(w for w in doc.warnings if "no cached result" in w)
        stated = int(re.search(r"(\d+) formula cell\(s\)", warning).group(1))
        assert stated == doc.sections[0].text.count(UNCACHED_FORMULA_MARKER)

    def test_it_says_what_to_do_about_it(self, doc) -> None:
        warning = next(w for w in doc.warnings if "no cached result" in w)
        assert "re-save" in warning and "Excel" in warning


class TestACachedFormulaIsLeftAlone:
    """The marker must never print over a value that is really there."""

    @pytest.fixture
    def doc(self, tmp_path: pathlib.Path):
        raw = _cost_sheet(tmp_path / "raw.xlsx")
        return XlsxExtractor().extract(
            _with_cached_result(raw, tmp_path / "cached.xlsx")
        )

    def test_the_cached_value_is_rendered(self, doc) -> None:
        assert "222600" in doc.sections[0].text

    def test_that_cell_is_not_marked_or_reported(self, doc) -> None:
        warning = next(w for w in doc.warnings if "no cached result" in w)
        assert "D2" not in warning
        assert doc.sections[0].text.count(UNCACHED_FORMULA_MARKER) == 3

    def test_a_literal_zero_is_a_value_not_a_hole(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Zero is the value an under-run most often takes. It is not blank."""
        workbook = openpyxl.Workbook()
        workbook.active.append(["Fee", 0])
        path = tmp_path / "zero.xlsx"
        workbook.save(path)

        text = XlsxExtractor().extract(path).sections[0].text
        assert "1| Fee | 0" in text
        assert UNCACHED_FORMULA_MARKER not in text


class TestTheDiagnosisIsBoundedAndOptional:
    def test_the_coordinate_list_is_capped_but_the_count_is_exact(
        self, tmp_path: pathlib.Path
    ) -> None:
        total = FORMULA_COORDINATE_REPORT_LIMIT + 7
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        for row in range(1, total + 1):
            sheet.cell(row=row, column=1, value=f"=ROW()+{row}")
        path = tmp_path / "many.xlsx"
        workbook.save(path)

        warning = next(
            w
            for w in XlsxExtractor().extract(path).warnings
            if "no cached result" in w
        )
        assert f"{total} formula cell(s)" in warning
        assert "and 7 more" in warning
        assert warning.count("A1,") == 1

    def test_detection_can_be_switched_off(self, tmp_path: pathlib.Path) -> None:
        """The second parse costs a second read of the whole workbook."""
        doc = XlsxExtractor(detect_uncached_formulas=False).extract(
            _cost_sheet(tmp_path / "c.xlsx")
        )
        assert UNCACHED_FORMULA_MARKER not in doc.sections[0].text
        assert not any("no cached result" in w for w in doc.warnings)

    def test_the_all_blank_warning_still_covers_the_switched_off_case(
        self, tmp_path: pathlib.Path
    ) -> None:
        """With detection off, an all-formula sheet renders empty again.

        The older branch is not dead code; it is the fallback, and this
        pins the one path that still reaches it.
        """
        workbook = openpyxl.Workbook()
        workbook.active["A1"] = "=1+1"
        path = tmp_path / "allformula.xlsx"
        workbook.save(path)

        doc = XlsxExtractor(detect_uncached_formulas=False).extract(path)
        assert any("cached results" in w for w in doc.warnings)

    def test_a_failed_second_pass_does_not_cost_the_analyst_the_document(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Losing the diagnosis must not lose the extraction."""
        path = _cost_sheet(tmp_path / "c.xlsx")
        extractor = XlsxExtractor()
        monkeypatch.setattr(
            extractor,
            "_open_formula_pass",
            lambda openpyxl_module, target: None,
        )

        doc = extractor.extract(path)
        assert "Sr Engineer" in doc.sections[0].text
        assert not any("no cached result" in w for w in doc.warnings)


class TestArithmeticReconciliationReachesTheModel:
    """The engine must have a caller, and its output must reach the prompt.

    ``HANDOFF.md §6.8`` records ``app/ai/egress_log.py`` sitting in the
    tree with **no caller anywhere in the application** — written,
    tested, and doing nothing. A reconciliation engine nothing invokes
    would be the same defect with better arithmetic.

    It is emitted as a *section*, not a warning, for the reason the
    uncached-formula marker is rendered in position: warnings reach the
    analyst's screen, and the section text is what a model reasons
    over. Computing the arithmetic is pointless if the model still
    guesses at it.
    """

    @staticmethod
    def _labour(path: pathlib.Path, extended: list[float]) -> pathlib.Path:
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "CostVol"
        sheet.append(["Category", "Hours", "Rate", "Extended"])
        rows = [("Sr Engineer", 1200, 185.50), ("Technician", 800, 92.25),
                ("Designer", 450, 145.00), ("PM", 300, 210.00),
                ("QA", 600, 118.00)]
        for (label, hours, rate), value in zip(rows, extended, strict=True):
            sheet.append([label, hours, rate, value])
        workbook.save(path)
        return path

    def test_a_broken_extended_cost_is_found_and_cited(
        self, tmp_path: pathlib.Path
    ) -> None:
        path = self._labour(
            tmp_path / "broken.xlsx",
            [222600.0, 73800.0, 70000.0, 63000.0, 70800.0],
        )
        section = next(
            s
            for s in XlsxExtractor().extract(path).sections
            if s.label.startswith("Arithmetic reconciliation")
        )
        assert "B4 x C4 = 65,250.00" in section.text
        assert "D4 states 70,000.00" in section.text

    def test_a_correct_workbook_gets_no_reconciliation_section(
        self, tmp_path: pathlib.Path
    ) -> None:
        """No section at all, rather than a section saying nothing."""
        path = self._labour(
            tmp_path / "clean.xlsx",
            [222600.0, 73800.0, 65250.0, 63000.0, 70800.0],
        )
        labels = [s.label for s in XlsxExtractor().extract(path).sections]
        assert not any(label.startswith("Arithmetic") for label in labels)

    def test_the_section_states_the_figures_were_computed_not_inferred(
        self, tmp_path: pathlib.Path
    ) -> None:
        path = self._labour(
            tmp_path / "broken.xlsx",
            [222600.0, 73800.0, 70000.0, 63000.0, 70800.0],
        )
        section = next(
            s
            for s in XlsxExtractor().extract(path).sections
            if s.label.startswith("Arithmetic reconciliation")
        )
        assert "not inferred by a model" in section.text

    def test_reconciliation_can_be_switched_off(
        self, tmp_path: pathlib.Path
    ) -> None:
        path = self._labour(
            tmp_path / "broken.xlsx",
            [222600.0, 73800.0, 70000.0, 63000.0, 70800.0],
        )
        labels = [
            s.label
            for s in XlsxExtractor(reconcile_arithmetic=False)
            .extract(path)
            .sections
        ]
        assert not any(label.startswith("Arithmetic") for label in labels)

    def test_an_uncached_total_is_not_reconciled_as_zero(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The two halves of this unit meeting, and the join that matters.

        ``HANDOFF.md §8.1o``: an unexercised join between two tested
        halves is untested. A formula with no cached result reads
        ``None`` — and a grid that treated ``None`` as ``0`` would
        report every uncached extended cost as a multi-million-dollar
        discrepancy, turning the *first* defect this branch fixed into
        a flood of false findings.
        """
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "CostVol"
        sheet.append(["Category", "Hours", "Rate", "Extended"])
        for label, hours, rate in [
            ("A", 1200, 185.50), ("B", 800, 92.25), ("C", 450, 145.00),
            ("D", 300, 210.00), ("E", 600, 118.00),
        ]:
            sheet.append([label, hours, rate, f"=B{sheet.max_row + 1}*C{sheet.max_row + 1}"])
        path = tmp_path / "uncached.xlsx"
        workbook.save(path)

        document = XlsxExtractor().extract(path)
        assert any("no cached result" in w for w in document.warnings)
        assert not any(
            s.label.startswith("Arithmetic") for s in document.sections
        )

    def test_the_numeric_grid_rows_align_with_the_rendered_row_numbers(
        self, tmp_path: pathlib.Path
    ) -> None:
        """A finding's coordinate must name the same cell the text does.

        Two surfaces, one fact — ``§8.1o``. The renderer skips blank
        rows; the grid must not, or every coordinate past the first gap
        points at the wrong cell.
        """
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Gapped"
        sheet.append(["h", "Hours", "Rate", "Extended"])
        sheet.append([])
        for label, hours, rate, value in [
            ("A", 1200, 185.50, 222600.0), ("B", 800, 92.25, 73800.0),
            ("C", 450, 145.00, 70000.0), ("D", 300, 210.00, 63000.0),
            ("E", 600, 118.00, 70800.0),
        ]:
            sheet.append([label, hours, rate, value])
        path = tmp_path / "gapped.xlsx"
        workbook.save(path)

        sections = XlsxExtractor().extract(path).sections
        finding = next(
            s for s in sections if s.label.startswith("Arithmetic")
        ).text
        rendered = next(
            s for s in sections if s.label.startswith("Worksheet")
        ).text

        # The broken row is worksheet row 5: header, blank, A, B, C.
        assert "B5 x C5" in finding
        assert "5| C | 450 | 145 | 70000" in rendered


class TestWhatCountsAsANumber:
    """Found by mutation: nothing tested this, and it is load-bearing."""

    def test_a_boolean_is_not_a_number(self) -> None:
        """``bool`` is a subclass of ``int``, and that is the whole trap.

        A column of ``TRUE`` flags read as numbers becomes a column of
        ones — and ``x * 1 == x`` holds in every row, so it would
        "establish" a multiplication with every other column and bury
        the real findings under noise. The trivial-operand guard in
        ``app.reconcile.products`` cannot help, because by then the
        damage is a legitimate-looking column of 1.0.
        """
        from app.documents.xlsx import _as_number

        assert _as_number(True) is None
        assert _as_number(False) is None

    def test_ordinary_numbers_survive(self) -> None:
        from app.documents.xlsx import _as_number

        assert _as_number(7) == 7.0
        assert _as_number(7.5) == 7.5
        assert _as_number(0) == 0.0

    def test_text_is_not_parsed_into_a_number(self) -> None:
        """Stated as a limitation, not hidden as a feature.

        ``2024`` in a column may be a year, a quantity or a part
        number. Reading it as an operand invents arithmetic the sheet
        never performed, and an invented finding costs more than a
        missed one.
        """
        from app.documents.xlsx import _as_number

        assert _as_number("1234") is None
        assert _as_number("1,234.56") is None
        assert _as_number(None) is None
