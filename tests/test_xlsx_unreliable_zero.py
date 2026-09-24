"""A stored ``0`` the workbook itself says nobody calculated is not a figure.

``XlsxWriter`` stores ``<v>0</v>`` for every formula it was given no
result for, and declares ``fullCalcOnLoad`` so Excel computes the real
values on opening — measured, 3.2.9, in this repository's container.
``openpyxl`` hands that ``0`` back as an ordinary integer. Until
2026-09-24 the extractor rendered it as ``0``, the reconcile engine
multiplied with it, and a model asked whether two cost submissions
agree would have compared a total nobody had calculated.

The rule these tests pin: **only on the workbook's own word.** A
formula cell storing numeric zero is marked in position and withdrawn
from the arithmetic when, and only when, the workbook declares
``fullCalcOnLoad`` or carries more than one ``calcPr``
(:meth:`WorkbookXmlProbe.never_calculated`). A workbook that declares
nothing keeps every zero — a blank template's ``=H15*I15`` over empty
inputs is a real ``0``, and Excel writes no such flag.
``forceFullCalc``, ``calcMode="manual"`` and ``calcCompleted="0"`` are
deliberately *not* grounds: the first is taken (from its name; an
inference, ``HANDOFF.md §9``) to be what Excel's
``Workbook.ForceFullCalculation`` persists, which Microsoft documents as
a calculation mode on a workbook Excel did calculate, and under the
other two Excel stores the results it last produced.
``HANDOFF.md §8.1ah``.

Every fixture is forged over an ``openpyxl`` base by rewriting the
named sheet part, as ``test_xlsx_cached_blank.py`` does and for the
reason it gives. ``openpyxl`` declares ``fullCalcOnLoad`` itself, so the
XlsxWriter shape is one edit — the stored value — and Excel's shape is
that plus removing the flag.
"""

from __future__ import annotations

import datetime
import pathlib
import re

import pytest

from app.documents.xlsx import (
    FORMULA_COORDINATE_REPORT_LIMIT,
    UNCACHED_FORMULA_MARKER,
    UNRELIABLE_ZERO_MARKER,
    XlsxExtractor,
)
from app.documents.xlsx_cache import WorkbookXmlProbe
from app.reconcile import RECONCILIATION_LABEL
from tests.test_xlsx_cached_blank import _CALC_ON_LOAD, _EMPTY_VALUE, _rewrite

openpyxl = pytest.importorskip("openpyxl")

_SHEET1 = "xl/worksheets/sheet1.xml"
_WORKBOOK = "xl/workbook.xml"
_CALC_PR = re.compile(r"<calcPr[^>]*/>")
_ZERO = (_EMPTY_VALUE, "<v>0</v>")
_NO_FLAG = (_CALC_ON_LOAD, "")


def _cost_sheet(path: pathlib.Path) -> pathlib.Path:
    """Two labour rows and a total; every extended cost and total a formula."""
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "CostVol"
    sheet.append(["Category", "Hours", "Rate", "Extended"])
    sheet.append(["Sr Engineer", 1200, 185.50, "=B2*C2"])
    sheet.append(["Technician", 800, 92.25, "=B3*C3"])
    sheet.append(["TOTAL", "=SUM(B2:B3)", None, "=SUM(D2:D3)"])
    workbook.save(path)
    return path


def _xlsxwriter_shape(tmp_path: pathlib.Path, *extra) -> pathlib.Path:
    """Every formula stores ``0`` and the workbook declares ``fullCalcOnLoad``."""
    return _rewrite(
        _cost_sheet(tmp_path / "raw.xlsx"),
        tmp_path / "xlsxwriter.xlsx",
        {_SHEET1: [_ZERO, *extra]},
    )


def _excel_shape(tmp_path: pathlib.Path, *extra) -> pathlib.Path:
    """The same stored zeros, and no flag: a workbook whose zeros are real."""
    return _rewrite(
        _cost_sheet(tmp_path / "raw.xlsx"),
        tmp_path / "excel.xlsx",
        {_SHEET1: [_ZERO, *extra], _WORKBOOK: [_NO_FLAG]},
    )


_LABOUR = (
    ("Sr Engineer", 1200, 185.50, 222600),
    ("Technician", 800, 92.25, 73800),
    ("Analyst", 500, 110, 55000),
    ("Drafter", 400, 75, 30000),
    ("Intern", 300, 40, 0),
)


def _labour_table(tmp_path: pathlib.Path, *, flag: bool) -> pathlib.Path:
    """Five labour rows; four store their real product, the last stores ``0``.

    Three holding rows are the smallest pattern the products rule
    believes (``MIN_SUPPORTING_ROWS``), and one break against them is
    a finding whatever the fraction says. With the flag, the ``0`` is a
    placeholder and must not become that finding; without it, the same
    bytes are a real ``0`` and must. **Four holding rows, not three:**
    a mutant that withdrew the wrong grid row (one above) survived a
    three-row table, because the misplaced hole broke the pattern and
    silenced the finding for the wrong reason. With four, the pattern
    survives the misplaced hole and the un-withdrawn ``0`` is reported.
    """
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Labour"
    sheet.append(["Category", "Hours", "Rate", "Extended"])
    # A blank spacer row, so the rendered-row index and the grid-row
    # index diverge: a mutant that confused the two survived every
    # fixture without one (review, 2026-09-24).
    sheet.append([])
    for row, (label, hours, rate, _stored) in enumerate(_LABOUR, start=3):
        sheet.append([label, hours, rate, f"=B{row}*C{row}"])
    raw = tmp_path / "raw.xlsx"
    workbook.save(raw)
    edits: dict[str, list] = {
        _SHEET1: [
            (
                re.compile(rf"<f>B{row}\*C{row}</f>(?:<v\s*/>|<v></v>)"),
                f"<f>B{row}*C{row}</f><v>{stored}</v>",
            )
            for row, (_label, _hours, _rate, stored) in enumerate(_LABOUR, start=3)
            if stored
        ]
        + [_ZERO]
    }
    if not flag:
        edits[_WORKBOOK] = [_NO_FLAG]
    return _rewrite(raw, tmp_path / ("flagged.xlsx" if flag else "excel.xlsx"), edits)


def _with_calc(tmp_path: pathlib.Path, calc: str) -> pathlib.Path:
    """Stored zeros under an arbitrary ``<calcPr>`` (or none, for ``""``)."""
    return _rewrite(
        _cost_sheet(tmp_path / "raw.xlsx"),
        tmp_path / "calc.xlsx",
        {_SHEET1: [_ZERO], _WORKBOOK: [(_CALC_PR, calc)]},
    )


def _zero_warnings(doc) -> list[str]:
    return [w for w in doc.warnings if w.startswith("Workbook:") and "store a result of 0" in w]


def _markers(doc) -> int:
    return sum(section.text.count(UNRELIABLE_ZERO_MARKER) for section in doc.sections)


def _fields(doc, row: int) -> list[str]:
    line = next(line for line in doc.sections[0].text.splitlines() if line.startswith(f"{row}| "))
    return line.split("| ", 1)[1].split(" | ")


def _reconciliation(doc) -> list[str]:
    return [s.text for s in doc.sections if s.label.startswith(RECONCILIATION_LABEL)]


class TestAPlaceholderZeroIsWithdrawn:
    def test_every_formula_storing_zero_is_marked_in_position(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc = XlsxExtractor().extract(_xlsxwriter_shape(tmp_path))
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", UNRELIABLE_ZERO_MARKER]
        assert _fields(doc, 3) == ["Technician", "800", "92.25", UNRELIABLE_ZERO_MARKER]
        assert _fields(doc, 4) == ["TOTAL", UNRELIABLE_ZERO_MARKER, "", UNRELIABLE_ZERO_MARKER]
        assert _markers(doc) == 4
        assert doc.metadata["formula_cells_zero_unreliable"] == "4"

    def test_one_workbook_warning_names_them_and_the_declaration(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc = XlsxExtractor().extract(_xlsxwriter_shape(tmp_path))
        (warning,) = _zero_warnings(doc)
        assert warning.startswith("Workbook: 4 formula cell(s) store a result of 0 — ")
        assert "Sheet 'CostVol': D2, D3, B4, D4." in warning
        assert "The workbook declares fullCalcOnLoad" in warning
        assert UNRELIABLE_ZERO_MARKER in warning
        assert (
            f"name the application that wrote it as "
            f"'Microsoft Excel Compatible / Openpyxl {openpyxl.__version__}'." in warning
        )
        assert "Ctrl+Alt+F9" in warning

    def test_a_workbook_naming_no_application_gets_no_producer_sentence(
        self, tmp_path: pathlib.Path
    ) -> None:
        path = _rewrite(
            _cost_sheet(tmp_path / "raw.xlsx"),
            tmp_path / "anon.xlsx",
            {
                _SHEET1: [_ZERO],
                "docProps/app.xml": [(re.compile(r"<Application>[^<]*</Application>"), "")],
            },
        )
        (warning,) = _zero_warnings(XlsxExtractor().extract(path))
        assert "name the application" not in warning
        assert "declares fullCalcOnLoad" in warning

    def test_the_real_producer_matches_the_forged_shape(self, tmp_path: pathlib.Path) -> None:
        """The forged fixtures imitate XlsxWriter's bytes; here are the bytes.

        ``python-pptx`` in ``requirements.txt`` depends on XlsxWriter, so
        CI has it (review corrected a note saying it did not).
        """
        xlsxwriter = pytest.importorskip("xlsxwriter")
        path = tmp_path / "real.xlsx"
        workbook = xlsxwriter.Workbook(str(path))
        sheet = workbook.add_worksheet("CostVol")
        sheet.write_row(0, 0, ["Category", "Hours", "Rate", "Extended"])
        sheet.write_row(1, 0, ["Sr Engineer", 1200, 185.50])
        sheet.write_formula("D2", "=B2*C2")
        sheet.write_row(2, 0, ["Technician", 800, 92.25])
        sheet.write_formula("D3", "=B3*C3")
        sheet.write(3, 0, "TOTAL")
        sheet.write_formula("B4", "=SUM(B2:B3)")
        sheet.write_formula("D4", "=SUM(D2:D3)")
        workbook.close()
        doc = XlsxExtractor().extract(path)
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", UNRELIABLE_ZERO_MARKER]
        assert _fields(doc, 4) == ["TOTAL", UNRELIABLE_ZERO_MARKER, "", UNRELIABLE_ZERO_MARKER]
        assert _markers(doc) == 4
        (warning,) = _zero_warnings(doc)
        assert "Sheet 'CostVol': D2, D3, B4, D4." in warning
        assert "declares fullCalcOnLoad" in warning
        assert "wrote it as 'Microsoft Excel'." in warning

    def test_the_warning_count_and_the_markers_on_screen_are_one_fact(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc = XlsxExtractor().extract(_xlsxwriter_shape(tmp_path))
        (warning,) = _zero_warnings(doc)
        stated = int(re.match(r"Workbook: (\d+) formula", warning).group(1))
        assert stated == _markers(doc) == int(doc.metadata["formula_cells_zero_unreliable"])

    def test_the_zero_leaves_the_arithmetic(self, tmp_path: pathlib.Path) -> None:
        """A placeholder must not become a finding.

        The control proves the mechanism is live: the same bytes without
        the flag are a real ``0``, ``300 × 40`` is not ``0``, and the
        products rule says so.
        """
        doc = XlsxExtractor().extract(_labour_table(tmp_path, flag=True))
        assert _fields(doc, 7) == ["Intern", "300", "40", UNRELIABLE_ZERO_MARKER]
        assert _fields(doc, 3) == ["Sr Engineer", "1200", "185.5", "222600"]
        assert _reconciliation(doc) == []
        control = XlsxExtractor().extract(_labour_table(tmp_path, flag=False))
        assert _fields(control, 7) == ["Intern", "300", "40", "0"]
        (findings,) = _reconciliation(control)
        assert "D7" in findings

    def test_a_float_zero_is_a_zero(self, tmp_path: pathlib.Path) -> None:
        """The float spelling is a zero too — under the flag.

        Apache POI SXSSF writes ``<v>0.0</v>`` (measured, 5.3.0) but no
        flag, so on its own output nothing fires; that negative shape is
        pinned separately. Forced recalculation adds the flag, and then
        this is the shape that is marked.
        """
        path = _rewrite(
            _cost_sheet(tmp_path / "raw.xlsx"),
            tmp_path / "float.xlsx",
            {_SHEET1: [(_EMPTY_VALUE, "<v>0.0</v>")]},
        )
        doc = XlsxExtractor().extract(path)
        assert _markers(doc) == 4
        assert doc.metadata["formula_cells_zero_unreliable"] == "4"

    def test_a_zero_under_a_date_or_duration_style_is_a_zero(
        self, tmp_path: pathlib.Path
    ) -> None:
        """``openpyxl`` returns a styled serial ``0`` as ``time(0, 0)`` or ``timedelta(0)``.

        Review measured XlsxWriter writing ``<v>0</v>`` under a date
        format for a finish date it was given no result for; the first
        draft rendered it ``00:00:00`` with no marker. A literal time in
        a typed cell is not a formula and stays.
        """
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Plan"
        sheet.append(["Task", "Start", "Days", "Finish", "Hours", "Shift"])
        sheet.append(
            ["Pour", datetime.datetime(2026, 3, 1), 10, "=B2+C2", "=C2*8", datetime.time(0, 0)]
        )
        sheet["D2"].number_format = "yyyy-mm-dd"
        sheet["E2"].number_format = "[h]:mm"
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)
        doc = XlsxExtractor().extract(_rewrite(raw, tmp_path / "styled.xlsx", {_SHEET1: [_ZERO]}))
        fields = _fields(doc, 2)
        assert fields[3] == UNRELIABLE_ZERO_MARKER
        assert fields[4] == UNRELIABLE_ZERO_MARKER
        assert fields[5] == "00:00:00"
        assert doc.metadata["formula_cells_zero_unreliable"] == "2"
        control = XlsxExtractor().extract(
            _rewrite(raw, tmp_path / "excel.xlsx", {_SHEET1: [_ZERO], _WORKBOOK: [_NO_FLAG]})
        )
        assert _fields(control, 2)[3:] == ["00:00:00", "0:00:00", "00:00:00"]

    def test_the_spill_of_a_range_formula_is_marked_with_its_anchor(
        self, tmp_path: pathlib.Path
    ) -> None:
        """XlsxWriter fills every non-anchor cell of an array range with a plain ``0``.

        No ``<f>`` of their own, so the formula pass sees literals. The
        anchor's ``ref`` says which cells it fills; each stored zero in
        it is a placeholder like the anchor's. A literal ``0`` outside
        any range, and one under a single-cell formula, stays.
        """
        from openpyxl.worksheet.formula import ArrayFormula

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Arr"
        sheet.append(["Category", "Hours", "Rate", "Extended", "Spares", "Q1", "Q2"])
        sheet.append(
            [
                "Sr Engineer",
                1200,
                185.50,
                ArrayFormula("D2:D4", "=B2:B4*C2:C4"),
                0,
                ArrayFormula("F2:G2", "=D2/2"),
                0,
            ]
        )
        sheet.append(["Technician", 800, 92.25, 0, 0, 11, 12])
        sheet.append(["Analyst", 500, 110, 0, 0, 13, 14])
        sheet.append(["Drafter", 400, 75, "=B5*C5", 0, 15, 16])
        sheet.append(["Intern", 300, 40, 0, 0, 17, 18])
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)
        doc = XlsxExtractor().extract(_rewrite(raw, tmp_path / "spill.xlsx", {_SHEET1: [_ZERO]}))
        assert [_fields(doc, row)[3] for row in (2, 3, 4, 5, 6)] == [
            UNRELIABLE_ZERO_MARKER,
            UNRELIABLE_ZERO_MARKER,
            UNRELIABLE_ZERO_MARKER,
            UNRELIABLE_ZERO_MARKER,
            "0",
        ]
        # The horizontal range: its spill sits on the anchor's own row.
        assert _fields(doc, 2)[5:] == [UNRELIABLE_ZERO_MARKER, UNRELIABLE_ZERO_MARKER]
        assert all(_fields(doc, row)[4] == "0" for row in (2, 3, 4, 5, 6))
        assert _fields(doc, 3)[5:] == ["11", "12"]
        (warning,) = _zero_warnings(doc)
        assert "Sheet 'Arr': D2, F2, G2, D3, D4, D5." in warning
        assert doc.metadata["formula_cells_zero_unreliable"] == "6"
        assert _reconciliation(doc) == []

    def test_a_duplicated_calcpr_is_grounds_too(self, tmp_path: pathlib.Path) -> None:
        doc = XlsxExtractor().extract(
            _with_calc(tmp_path, '<calcPr calcId="1"/><calcPr calcId="2"/>')
        )
        assert _markers(doc) == 4
        (warning,) = _zero_warnings(doc)
        assert "carries more than one calcPr, so which calculation flags apply" in warning
        assert "declares" not in warning.split("Ctrl")[0].split("carries")[0]


class TestAZeroTheWorkbookStandsBehindIsKept:
    def test_excel_shape_keeps_its_zeros(self, tmp_path: pathlib.Path) -> None:
        """No flag, no doubt: Excel writes none, and a template's zeros are real."""
        doc = XlsxExtractor().extract(_excel_shape(tmp_path))
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", "0"]
        assert _fields(doc, 4) == ["TOTAL", "0", "", "0"]
        assert _markers(doc) == 0
        assert _zero_warnings(doc) == []
        assert doc.metadata["formula_cells_zero_unreliable"] == "0"

    def test_an_ordinary_workbook_reports_zero_and_no_warning(
        self, tmp_path: pathlib.Path
    ) -> None:
        workbook = openpyxl.Workbook()
        workbook.active["A1"] = "text only"
        path = tmp_path / "plain.xlsx"
        workbook.save(path)
        doc = XlsxExtractor().extract(path)
        assert doc.metadata["formula_cells_zero_unreliable"] == "0"
        assert _zero_warnings(doc) == []

    def test_a_literal_zero_is_never_marked(self, tmp_path: pathlib.Path) -> None:
        """Only a formula can have been left uncalculated."""
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Typed"
        sheet.append(["Spares", 0, "=B1*2"])
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)
        doc = XlsxExtractor().extract(
            _rewrite(raw, tmp_path / "typed.xlsx", {_SHEET1: [_ZERO]})
        )
        assert _fields(doc, 1) == ["Spares", "0", UNRELIABLE_ZERO_MARKER]
        assert doc.metadata["formula_cells_zero_unreliable"] == "1"

    @pytest.mark.parametrize("stored", ["222600", "-7", "0.5"])
    def test_a_non_zero_stored_result_is_shown_as_stored(
        self, tmp_path: pathlib.Path, stored: str
    ) -> None:
        """A producer given a result stores that result; only the zeros are in doubt.

        A negative and a fraction too: review found ``value <= 0``
        surviving a suite whose only stored result was ``222600``.
        """
        doc = XlsxExtractor().extract(
            _xlsxwriter_shape(tmp_path, ("<f>B2*C2</f><v>0</v>", f"<f>B2*C2</f><v>{stored}</v>"))
        )
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", stored]
        assert _markers(doc) == 3
        (warning,) = _zero_warnings(doc)
        assert "Sheet 'CostVol': D3, B4, D4." in warning
        assert "Formula cells storing any other figure are shown as stored." in warning

    def test_a_false_result_is_a_boolean_not_a_placeholder(
        self, tmp_path: pathlib.Path
    ) -> None:
        """``t="b"`` ``<v>0</v>`` is ``FALSE``; ``bool`` is a subclass of ``int``."""
        doc = XlsxExtractor().extract(
            _xlsxwriter_shape(
                tmp_path,
                ('<c r="D2"><f>B2*C2</f>', '<c r="D2" t="b"><f>B2&gt;C2</f>'),
            )
        )
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", "FALSE"]
        assert _markers(doc) == 3

    def test_a_text_zero_is_a_string_not_a_number(self, tmp_path: pathlib.Path) -> None:
        """``t="str"`` ``<v>0</v>`` is the text ``"0"``, a result somebody supplied."""
        doc = XlsxExtractor().extract(
            _xlsxwriter_shape(
                tmp_path,
                ('<c r="D2"><f>B2*C2</f>', '<c r="D2" t="str"><f>B2*C2</f>'),
            )
        )
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", "0"]
        assert _markers(doc) == 3

    @pytest.mark.parametrize(
        "calc",
        [
            pytest.param('<calcPr calcId="191029" forceFullCalc="1"/>', id="forceFullCalc"),
            pytest.param('<calcPr calcId="191029" calcMode="manual"/>', id="manual"),
            pytest.param(
                '<calcPr calcId="124519" calcMode="manual" calcOnSave="0"/>',
                id="xlsxwriter-manual",
            ),
            pytest.param(
                '<calcPr iterateCount="100" refMode="A1" iterate="false" iterateDelta="0.0001"/>',
                id="libreoffice",
            ),
            pytest.param('<calcPr calcId="191029" calcCompleted="0"/>', id="incomplete"),
            pytest.param('<calcPr calcId="191029" fullCalcOnLoad="0"/>', id="flag-off"),
            pytest.param('<calcPr calcId="191029"/>', id="bare"),
            pytest.param("", id="no-calcPr"),
        ],
    )
    def test_a_declaration_that_is_not_never_calculated_is_not_grounds(
        self, tmp_path: pathlib.Path, calc: str
    ) -> None:
        """Manual mode and an interrupted calculation store results Excel produced.

        ``forceFullCalc`` is ``Workbook.ForceFullCalculation``, a mode on
        a workbook Excel did calculate. The blanks rule doubts on all of
        these because doubting an empty result costs nothing; doubting a
        stored number withdraws it, and needs the producer's own
        statement that no result was produced.

        Two of these pin a measured residual rather than a principle.
        ``xlsxwriter-manual`` is exactly what ``XlsxWriter`` 3.2.9 writes
        after ``set_calc_mode('manual')`` — placeholder zeros under a
        flag Excel also writes for a calculated workbook, so the zeros
        are shown as stored. ``libreoffice`` is what LibreOffice 24.2.7.2
        writes on every export: it keeps a XlsxWriter placeholder (the
        file claims to be Excel, so it is not recalculated) and strips
        ``fullCalcOnLoad``, laundering the one declaration this rule
        reads. Both measured in this container, 2026-09-24.
        """
        doc = XlsxExtractor().extract(_with_calc(tmp_path, calc))
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", "0"]
        assert _markers(doc) == 0
        assert _zero_warnings(doc) == []
        assert doc.metadata["formula_cells_zero_unreliable"] == "0"


    def test_a_placeholder_that_declares_nothing_is_shown_as_stored(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Apache POI SXSSF writes ``t="n"`` ``<v>0.0</v>`` and no ``calcPr`` at all.

        Measured with POI 5.3.0 in this container, 2026-09-24. Nothing in
        the file says the zeros were not computed, so nothing here can
        doubt them: the residual `HANDOFF.md §8.1ah` states, pinned so a
        later session knows the shape is known and not caught.
        """
        path = _rewrite(
            _cost_sheet(tmp_path / "raw.xlsx"),
            tmp_path / "sxssf.xlsx",
            {
                _SHEET1: [
                    ('<c r="D2"><f>', '<c r="D2" t="n"><f>'),
                    (_EMPTY_VALUE, "<v>0.0</v>"),
                ],
                _WORKBOOK: [(_CALC_PR, "")],
            },
        )
        doc = XlsxExtractor().extract(path)
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", "0.0"]
        assert _markers(doc) == 0
        assert _zero_warnings(doc) == []


class TestTheEnumerationIsBounded:
    def _two_sheets(self, tmp_path: pathlib.Path, first: int, second: int) -> pathlib.Path:
        workbook = openpyxl.Workbook()
        one = workbook.active
        one.title = "Alpha"
        for row in range(1, first + 1):
            one.cell(row=row, column=1, value=row)
            one.cell(row=row, column=2, value=f"=A{row}*2")
        two = workbook.create_sheet("Beta")
        for row in range(1, second + 1):
            two.cell(row=row, column=1, value=row)
            two.cell(row=row, column=2, value=f"=A{row}*3")
        workbook.create_sheet("Notes")["A1"] = "no formulas here"
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)
        edits = {_SHEET1: [_ZERO]}
        if second:
            edits["xl/worksheets/sheet2.xml"] = [_ZERO]
        return _rewrite(raw, tmp_path / "many.xlsx", edits)

    def test_the_count_is_exact_and_the_enumeration_is_cut(
        self, tmp_path: pathlib.Path
    ) -> None:
        first, second = 30, FORMULA_COORDINATE_REPORT_LIMIT
        doc = XlsxExtractor().extract(self._two_sheets(tmp_path, first, second))
        total = first + second
        (warning,) = _zero_warnings(doc)
        assert warning.startswith(f"Workbook: {total} formula cell(s) store a result of 0 — ")
        assert f", and {total - FORMULA_COORDINATE_REPORT_LIMIT} more." in warning
        assert len(re.findall(r"\bB\d+\b", warning)) == FORMULA_COORDINATE_REPORT_LIMIT
        assert "Sheet 'Alpha': B1, B2," in warning
        assert "Sheet 'Beta': B1," in warning
        assert "Notes" not in warning
        assert _markers(doc) == total
        assert doc.metadata["formula_cells_zero_unreliable"] == str(total)

    def test_an_exactly_full_enumeration_names_no_further_sheet(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Review: ``room < 0`` would emit a nameless ``Sheet 'Beta':`` entry."""
        first, second = FORMULA_COORDINATE_REPORT_LIMIT, 5
        doc = XlsxExtractor().extract(self._two_sheets(tmp_path, first, second))
        (warning,) = _zero_warnings(doc)
        assert warning.startswith(f"Workbook: {first + second} formula cell(s)")
        assert f"B{first}, and {second} more." in warning
        assert "Beta" not in warning

    def test_a_sheet_without_zeros_is_not_named(self, tmp_path: pathlib.Path) -> None:
        doc = XlsxExtractor().extract(self._two_sheets(tmp_path, 3, 0))
        (warning,) = _zero_warnings(doc)
        assert "Sheet 'Alpha': B1, B2, B3." in warning
        assert "Beta" not in warning


class TestTheProbeIsAskedOnceAndNeverFatally:
    def test_a_workbook_with_no_stored_zero_formula_never_opens_the_probe(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The cheap path is the common path: a third read of the bytes only when needed."""
        opened: list[object] = []

        class Recording(WorkbookXmlProbe):
            def __init__(self, path):
                opened.append(path)
                super().__init__(path)

        monkeypatch.setattr("app.documents.xlsx.WorkbookXmlProbe", Recording)
        path = _rewrite(
            _cost_sheet(tmp_path / "raw.xlsx"),
            tmp_path / "computed.xlsx",
            {_SHEET1: [(_EMPTY_VALUE, "<v>7</v>")]},
        )
        doc = XlsxExtractor().extract(path)
        assert opened == []
        assert doc.metadata["formula_cells_zero_unreliable"] == "0"

    def test_the_probe_is_opened_once_for_every_sheet(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        opened: list[object] = []

        class Recording(WorkbookXmlProbe):
            def __init__(self, path):
                opened.append(path)
                super().__init__(path)

        monkeypatch.setattr("app.documents.xlsx.WorkbookXmlProbe", Recording)
        doc = XlsxExtractor().extract(
            TestTheEnumerationIsBounded()._two_sheets(tmp_path, 2, 2)
        )
        assert len(opened) == 1
        assert _markers(doc) == 4

    def test_a_probe_that_cannot_open_leaves_the_zero_as_stored(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without the workbook's own declaration there is nothing to doubt a number on."""

        def refuse(path):
            raise OSError("no zip for you")

        monkeypatch.setattr("app.documents.xlsx.WorkbookXmlProbe", refuse)
        doc = XlsxExtractor().extract(_xlsxwriter_shape(tmp_path))
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", "0"]
        assert _markers(doc) == 0
        assert _zero_warnings(doc) == []
        assert doc.metadata["formula_cells_zero_unreliable"] == "0"

    def test_a_probe_that_raises_on_the_question_leaves_the_zero_as_stored(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode(self):
            raise RuntimeError("workbook.xml is a mess")

        monkeypatch.setattr(WorkbookXmlProbe, "never_calculated", explode)
        doc = XlsxExtractor().extract(_xlsxwriter_shape(tmp_path))
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", "0"]
        assert _zero_warnings(doc) == []


class TestWhenTheFormulaPassStopsPartway:
    def _stopping_after(self, monkeypatch: pytest.MonkeyPatch, rows: int) -> None:
        """Make the formula pass raise after ``rows`` rows of every sheet."""

        class Sheet:
            def __init__(self, real):
                self._real = real

            def reset_dimensions(self):
                self._real.reset_dimensions()

            def iter_rows(self, values_only=True):
                for index, row in enumerate(self._real.iter_rows(values_only=values_only)):
                    if index >= rows:
                        raise ValueError("translator gave up")
                    yield row

        class Workbook:
            def __init__(self, real):
                self._real = real
                self.sheetnames = real.sheetnames

            def __getitem__(self, name):
                return Sheet(self._real[name])

            def close(self):
                self._real.close()

        original = XlsxExtractor._open_formula_pass

        def wrapped(self, openpyxl_module, path):
            real = original(self, openpyxl_module, path)
            return None if real is None else Workbook(real)

        monkeypatch.setattr(XlsxExtractor, "_open_formula_pass", wrapped)

    def test_zeros_past_the_stop_are_shown_and_the_warning_says_so(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Review: the warning named blanks only; placeholders past the stop were figures."""
        self._stopping_after(monkeypatch, 2)
        doc = XlsxExtractor().extract(_labour_table(tmp_path, flag=True))
        assert _fields(doc, 7) == ["Intern", "300", "40", "0"]
        (stopped,) = [w for w in doc.warnings if "stopped partway" in w]
        assert "ValueError" in stopped
        assert "a 0 among them may be a formula nobody calculated" in stopped
        assert "declares fullCalcOnLoad" in stopped
        assert _zero_warnings(doc) == []
        assert doc.metadata["formula_cells_zero_unreliable"] == "0"

    def test_without_the_flag_the_warning_speaks_of_blanks_only(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._stopping_after(monkeypatch, 2)
        doc = XlsxExtractor().extract(_labour_table(tmp_path, flag=False))
        (stopped,) = [w for w in doc.warnings if "stopped partway" in w]
        assert "nobody calculated" not in stopped


class TestBesideTheUncachedRule:
    def test_an_empty_result_and_a_stored_zero_are_two_different_holes(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Both warnings, each counting its own cells; neither absorbs the other."""
        doc = XlsxExtractor().extract(
            _xlsxwriter_shape(tmp_path, ("<f>B2*C2</f><v>0</v>", "<f>B2*C2</f><v></v>"))
        )
        assert UNCACHED_FORMULA_MARKER != UNRELIABLE_ZERO_MARKER
        assert _fields(doc, 2) == ["Sr Engineer", "1200", "185.5", UNCACHED_FORMULA_MARKER]
        assert _fields(doc, 3) == ["Technician", "800", "92.25", UNRELIABLE_ZERO_MARKER]
        assert doc.sections[0].text.count(UNCACHED_FORMULA_MARKER) == 1
        assert _markers(doc) == 3
        (uncached,) = [w for w in doc.warnings if "no cached result" in w]
        assert "1 formula cell(s) have no cached result" in uncached
        assert "D2" in uncached
        (zeros,) = _zero_warnings(doc)
        assert zeros.startswith("Workbook: 3 formula cell(s)")
        assert "D2" not in zeros.split(".")[0]
        assert doc.metadata["formula_cells_zero_unreliable"] == "3"
        assert doc.metadata["formula_cells_cached_blank"] == "0"

    def test_under_a_row_cap_the_warning_names_only_what_is_on_screen(
        self, tmp_path: pathlib.Path
    ) -> None:
        """§8.1o: the count and the markers stay one fact, as for uncached cells."""
        doc = XlsxExtractor(max_rows_per_sheet=2).extract(_xlsxwriter_shape(tmp_path))
        (warning,) = _zero_warnings(doc)
        assert warning.startswith("Workbook: 1 formula cell(s) store a result of 0 — ")
        assert "Sheet 'CostVol': D2." in warning
        assert _markers(doc) == 1
        assert doc.metadata["formula_cells_zero_unreliable"] == "1"

    def test_a_zero_in_a_row_the_cap_cut_still_leaves_the_arithmetic(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Cut rows enter the grid (a finding names a cell the analyst opens in Excel).

        So a placeholder in a cut row is withdrawn there too, or the
        engine would build a finding on it that nothing on screen
        explains. It is not counted — there is no marker for it to
        agree with, and the truncation note already says rows were cut.
        The control shows the cut row would otherwise be a finding.
        """
        doc = XlsxExtractor(max_rows_per_sheet=2).extract(_labour_table(tmp_path, flag=True))
        assert _zero_warnings(doc) == []
        assert doc.metadata["formula_cells_zero_unreliable"] == "0"
        assert _reconciliation(doc) == []
        control = XlsxExtractor(max_rows_per_sheet=2).extract(
            _labour_table(tmp_path, flag=False)
        )
        (findings,) = _reconciliation(control)
        assert "D7" in findings


class TestNeverCalculated:
    """The probe's narrower question, on its own."""

    @pytest.mark.parametrize(
        ("calc", "expected"),
        [
            pytest.param('<calcPr calcId="1" fullCalcOnLoad="1"/>', "fullCalcOnLoad", id="1"),
            pytest.param('<calcPr calcId="1" fullCalcOnLoad="true"/>', "fullCalcOnLoad", id="true"),
            pytest.param(
                '<calcPr calcId="1" fullCalcOnLoad=" TRUE "/>', "fullCalcOnLoad", id="TRUE"
            ),
            pytest.param(
                '<calcPr calcId="1"/><calcPr calcId="2"/>', "more than one calcPr", id="two"
            ),
            pytest.param(
                '<calcPr calcId="1" fullCalcOnLoad="1"/><calcPr calcId="2"/>',
                "more than one calcPr",
                id="two-first-flagged",
            ),
            pytest.param('<calcPr calcId="1" fullCalcOnLoad="0"/>', None, id="off"),
            pytest.param('<calcPr calcId="1" FullCalcOnLoad="1"/>', None, id="wrong-case"),
            pytest.param('<calcPr calcId="1" forceFullCalc="1"/>', None, id="forceFullCalc"),
            pytest.param('<calcPr calcId="1" calcMode="manual"/>', None, id="manual"),
            pytest.param('<calcPr calcId="1" calcCompleted="0"/>', None, id="incomplete"),
            pytest.param('<calcPr calcId="1"/>', None, id="bare"),
            pytest.param("", None, id="absent"),
        ],
    )
    def test_the_declaration_it_names(
        self, tmp_path: pathlib.Path, calc: str, expected: str | None
    ) -> None:
        with WorkbookXmlProbe(_with_calc(tmp_path, calc)) as probe:
            assert probe.never_calculated() == expected

    @pytest.mark.parametrize(
        "calc",
        [
            '<calcPr calcId="1" fullCalcOnLoad="1"/>',
            '<calcPr calcId="1"/><calcPr calcId="2"/>',
            '<calcPr calcId="1" forceFullCalc="1"/>',
            '<calcPr calcId="1" calcMode="manual"/>',
            '<calcPr calcId="1" calcCompleted="0"/>',
            '<calcPr calcId="1"/>',
            "",
        ],
    )
    def test_it_never_doubts_a_workbook_the_wider_question_trusts(
        self, tmp_path: pathlib.Path, calc: str
    ) -> None:
        """Agreement between the two surfaces, not each verdict alone (§8.1o)."""
        with WorkbookXmlProbe(_with_calc(tmp_path, calc)) as probe:
            narrow = probe.never_calculated()
            wide = probe.calculation_distrust()
            assert narrow is None or wide is not None
            if narrow == "fullCalcOnLoad":
                assert wide == "fullCalcOnLoad"

    def test_a_flag_read_before_the_part_failed_to_parse_is_not_believed(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Review: the accumulator kept a flag from a part the probe calls unreadable."""
        path = _rewrite(
            _cost_sheet(tmp_path / "raw.xlsx"),
            tmp_path / "truncated.xlsx",
            {_WORKBOOK: [("</workbook>", "")]},
        )
        with WorkbookXmlProbe(path) as probe:
            assert probe.sheet_parts() == {}
            assert probe.never_calculated() is None
            assert probe.calculation_distrust() is None

    def test_a_calcpr_inside_an_extension_is_not_the_workbooks(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Only a direct child of ``<workbook>`` counts; nested ones neither flag nor duplicate."""
        path = _rewrite(
            _cost_sheet(tmp_path / "raw.xlsx"),
            tmp_path / "nested.xlsx",
            {
                _WORKBOOK: [
                    (
                        _CALC_PR,
                        '<calcPr calcId="1"/><extLst><ext uri="u">'
                        '<calcPr fullCalcOnLoad="1"/></ext></extLst>',
                    )
                ]
            },
        )
        with WorkbookXmlProbe(path) as probe:
            assert probe.never_calculated() is None


class TestAPlaceholderInsideARun:
    def _typed_total(self, tmp_path: pathlib.Path, *, flag: bool) -> pathlib.Path:
        """Four detail rows and a hand-typed total that is correct.

        Hours and Trips are literals and their totals are literals, so
        the totals rule believes row 6 is a total row on two columns'
        evidence. Extended is a formula per row; three store their real
        product and ``D4`` stores ``0``. ``D6`` is typed and equals the
        real sum.
        """
        rows = (
            ("Sr Engineer", 1200, 2, 185.50, 222600),
            ("Technician", 800, 1, 92.25, 73800),
            ("Analyst", 500, 3, 110, 0),
            ("Drafter", 400, 1, 75, 30000),
        )
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Run"
        sheet.append(["Category", "Hours", "Trips", "Rate", "Extended"])
        for row, (label, hours, trips, rate, _stored) in enumerate(rows, start=2):
            sheet.append([label, hours, trips, rate, f"=B{row}*D{row}"])
        sheet.append(["TOTAL", 2900, 7, None, 222600 + 73800 + 55000 + 30000])
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)
        edits: dict[str, list] = {
            _SHEET1: [
                (
                    re.compile(rf"<f>B{row}\*D{row}</f>(?:<v\s*/>|<v></v>)"),
                    f"<f>B{row}*D{row}</f><v>{stored}</v>",
                )
                for row, (_l, _h, _t, _r, stored) in enumerate(rows, start=2)
                if stored
            ]
            + [_ZERO]
        }
        if not flag:
            edits[_WORKBOOK] = [_NO_FLAG]
        return _rewrite(raw, tmp_path / ("flagged.xlsx" if flag else "excel.xlsx"), edits)

    def test_a_withdrawn_zero_no_longer_blames_the_typed_total(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Measured by a reader on the pre-change tree, 2026-09-24.

        With ``D4`` read as ``0`` the Extended column sums to less than
        the correct typed total, and the finding named ``E6`` — a cell
        that is right — because the placeholder sat inside its run. As
        ``None`` the placeholder ends the run, the run above the total is
        too short to check, and no finding blames anything. Without the
        flag the same bytes are a real ``0`` and the finding stands.
        """
        doc = XlsxExtractor().extract(self._typed_total(tmp_path, flag=True))
        assert _fields(doc, 4) == ["Analyst", "500", "3", "110", UNRELIABLE_ZERO_MARKER]
        assert _reconciliation(doc) == []
        control = XlsxExtractor().extract(self._typed_total(tmp_path, flag=False))
        (findings,) = _reconciliation(control)
        assert "E6" in findings


class TestTheUncachedWarningDoesNotContradictThisRule:
    """One document must not say a flag means "not to be relied on" and then rely on it."""

    def _both(self, tmp_path: pathlib.Path, calc: str):
        path = _rewrite(
            _cost_sheet(tmp_path / "raw.xlsx"),
            tmp_path / "both.xlsx",
            {
                _SHEET1: [_ZERO, ("<f>B2*C2</f><v>0</v>", "<f>B2*C2</f><v></v>")],
                _WORKBOOK: [(_CALC_PR, calc)],
            },
        )
        doc = XlsxExtractor().extract(path)
        (uncached,) = [w for w in doc.warnings if "no cached result" in w]
        return doc, uncached

    def test_under_never_calculated_the_verdict_is_stated_once_and_agrees(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc, uncached = self._both(tmp_path, '<calcPr calcId="1" fullCalcOnLoad="1"/>')
        assert "declares fullCalcOnLoad, which says its stored formula results" in uncached
        assert "no empty result in it is read as a calculated blank" in uncached
        assert _markers(doc) == 3

    @pytest.mark.parametrize(
        "calc",
        [
            '<calcPr calcId="1" forceFullCalc="1"/>',
            '<calcPr calcId="1" calcMode="manual"/>',
            '<calcPr calcId="1" calcCompleted="0"/>',
        ],
    )
    def test_under_a_weaker_flag_the_blank_is_withheld_without_a_verdict(
        self, tmp_path: pathlib.Path, calc: str
    ) -> None:
        doc, uncached = self._both(tmp_path, calc)
        assert "no empty result in it is read as a calculated blank" in uncached
        assert "not to be relied on" not in uncached
        assert _markers(doc) == 0
        assert _fields(doc, 3)[3] == "0"

    def test_a_duplicated_calcpr_is_carried_not_declared_here_too(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc, uncached = self._both(tmp_path, '<calcPr calcId="1"/><calcPr calcId="2"/>')
        assert "carries more than one calcPr, so which calculation flags apply" in uncached
        assert "declares more than one" not in uncached
        assert _markers(doc) == 3


class TestSheetCountCountsWorksheets:
    def test_a_reconciliation_section_is_not_a_sheet(self, tmp_path: pathlib.Path) -> None:
        """Pre-existing, found on the way: ``sheet_count`` counted every section.

        A one-sheet workbook whose products rule fires carries two
        sections and reported ``sheet_count`` ``2``. The labour table
        without the flag is exactly that workbook.
        """
        control = XlsxExtractor().extract(_labour_table(tmp_path, flag=False))
        assert len(_reconciliation(control)) == 1
        assert len(control.sections) == 2
        assert control.metadata["sheet_count"] == "1"
        assert control.metadata["sheet_names"] == "Labour"

    def test_a_chart_sheet_is_listed_but_not_counted(self, tmp_path: pathlib.Path) -> None:
        """It holds no cells and is not read; ``sheet_names`` still names it."""
        from openpyxl.chart import BarChart, Reference

        workbook = openpyxl.Workbook()
        workbook.active.title = "Data"
        workbook.active["A1"] = 5
        chart = BarChart()
        chart.add_data(Reference(workbook.active, min_col=1, min_row=1, max_row=1))
        workbook.create_chartsheet("Chart").add_chart(chart)
        path = tmp_path / "chart.xlsx"
        workbook.save(path)
        doc = XlsxExtractor().extract(path)
        assert doc.metadata["sheet_count"] == "1"
        assert doc.metadata["sheet_names"] == "Data, Chart"
