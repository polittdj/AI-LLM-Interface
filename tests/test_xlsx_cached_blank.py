"""A formula that calculated to blank is a value, not a hole.

**Reported 2026-09-23.** The operator loaded two proposal archives and
got one warning per BOE narrative sheet — eleven of them, every one
naming the same template cell (``J15`` in one workbook, ``J14`` in the
other) as "no cached result", with the remedy *open the workbook in
Excel and re-save it*.

``openpyxl`` reads a stored value as ``findtext(...) or None``, so an
empty ``<v></v>`` becomes ``None`` — the same ``None`` a formula with no
stored value produces. ``HANDOFF.md §8.1aa`` knew the two were merged
and chose to report both as uncached, because it could not tell them
apart and a false positive costs less than lost totals. **They can be
told apart**, one level below ``openpyxl``: the cell's ``t`` attribute
declares the type of the stored result, and ``t="str"`` with nothing
stored is an empty string somebody calculated.

If the operator's cells are calculated blanks — the common
``=IF(x="","",...)`` pattern, and the only reading consistent with a
workbook whose every other formula carried a cache — then the
prescribed remedy could never have worked: a re-save stores the same
blank, and the analyst re-uploads into the same warning.

**The rule these tests pin is the third draft.** Review broke the first
(a string type alone: Apache POI 3.17 leaves ``t="s"`` over no value on
a formula nobody evaluated) and a producer survey broke the second
(excelize, XlsxWriter's array path, rust_xlsxwriter and others write
``t="str"`` on formulas they never computed). ``TestEveryProducerShape``
carries one negative fixture per measured shape, so a fourth draft that
loosens the rule has to get past each of them.

``openpyxl`` cannot write a cache, so every cached case below is forged
by rewriting the named sheet part, as ``test_xlsx_addressability.py``
does and for the reason it gives: **address the member by name**.
"""

from __future__ import annotations

import pathlib
import re
import zipfile

import pytest

from app.documents.xlsx import UNCACHED_FORMULA_MARKER, XlsxExtractor
from app.documents.xlsx_cache import (
    PRODUCER_NAME_LIMIT,
    StoredResult,
    WorkbookXmlProbe,
)

openpyxl = pytest.importorskip("openpyxl")

_BLANK_IF = '=IF(I15="","",H15*I15)'
_NARRATIVE_SHEETS = ("BOE Narr - HW Dispo", "BOE Narr - PMO", "BOE Narr - HIF DisAssy")
_EMPTY_VALUE = re.compile(r"<v\s*/>|<v></v>")
_CALC_ON_LOAD = ' fullCalcOnLoad="1"'


Edit = tuple[str | re.Pattern[str], str]


def _rewrite(
    source: pathlib.Path,
    target: pathlib.Path,
    edits: dict[str, list[Edit]],
    *,
    renames: dict[str, str] | None = None,
) -> pathlib.Path:
    """Copy ``source`` to ``target``, applying edits to named members.

    An edit is a literal or a compiled pattern. **Every edit must apply**:
    a forged fixture that silently forged nothing would pass every
    assertion about the cached case while exercising the uncached one.
    Patterns exist because ``openpyxl`` spells an empty value ``<v></v>``
    with ``lxml`` and ``<v />`` without it — a literal fixture passed
    here and failed in a runtime without ``lxml``, found by review.
    """
    renames = renames or {}
    with zipfile.ZipFile(source) as archive, zipfile.ZipFile(target, "w") as out:
        for name in archive.namelist():
            payload = archive.read(name)
            for old, new in edits.get(name, []):
                text = payload.decode()
                if isinstance(old, re.Pattern):
                    text, applied = old.subn(new, text)
                    assert applied, f"{name}: pattern {old.pattern!r} did not apply"
                else:
                    assert old in text, f"{name}: edit {old!r} did not apply"
                    text = text.replace(old, new)
                payload = text.encode()
            out.writestr(renames.get(name, name), payload)
    return target


def _narrative_workbook(path: pathlib.Path) -> pathlib.Path:
    """The shape of the operator's workbook: one template formula per sheet.

    Each narrative sheet carries text, a typed quantity, and a formula in
    ``J15`` that yields ``""`` while ``I15`` is empty.
    """
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for title in _NARRATIVE_SHEETS:
        sheet = workbook.create_sheet(title)
        sheet["A1"] = f"Basis of Estimate — {title}"
        sheet["H15"] = 120
        sheet["J15"] = _BLANK_IF
    workbook.save(path)
    return path


def _typed(cell: str, declared: str = "str") -> Edit:
    """Declare a result type on openpyxl's uncached cell."""
    return (f'<c r="{cell}"><f>', f'<c r="{cell}" t="{declared}"><f>')


def _as_excel_saves(**parts: list[Edit]) -> dict[str, list[Edit]]:
    """Edits that make an openpyxl file carry Excel's calculated-blank shape.

    openpyxl declares ``fullCalcOnLoad`` — its own statement that it has
    no results — and Excel, in the surveyed corpus, never does. A forged
    ``t="str"`` over an openpyxl base *with* that flag is a combination
    no calculating producer writes, so the flag is removed here and kept
    only where a test is about the flag.
    """
    edits: dict[str, list[Edit]] = {"xl/workbook.xml": [(_CALC_ON_LOAD, "")]}
    for name, part_edits in parts.items():
        edits[f"xl/worksheets/{name}.xml"] = part_edits
    return edits


def _all_sheets(cell: str = "J15", count: int = 3) -> dict[str, list[Edit]]:
    return _as_excel_saves(**{f"sheet{i}": [_typed(cell)] for i in range(1, count + 1)})


def _calculated_narrative(tmp_path: pathlib.Path) -> pathlib.Path:
    return _rewrite(
        _narrative_workbook(tmp_path / "raw.xlsx"),
        tmp_path / "calculated.xlsx",
        _all_sheets(),
    )


def _uncached_warnings(doc) -> list[str]:
    return [w for w in doc.warnings if "no cached result" in w]


def _markers(doc) -> int:
    return sum(section.text.count(UNCACHED_FORMULA_MARKER) for section in doc.sections)


class TestTheOperatorsShape:
    """Eleven warnings on the operator's screen; the fixture reproduces three."""

    def test_before_the_edit_every_sheet_is_warned_about(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Control. Without a stored type the cell really is uncached."""
        doc = XlsxExtractor().extract(_narrative_workbook(tmp_path / "raw.xlsx"))
        warnings = _uncached_warnings(doc)
        assert len(warnings) == len(_NARRATIVE_SHEETS)
        assert all("J15" in w for w in warnings)

    def test_a_calculated_blank_on_every_sheet_raises_no_warning(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc = XlsxExtractor().extract(_calculated_narrative(tmp_path))
        assert _uncached_warnings(doc) == []
        assert _markers(doc) == 0

    def test_the_rest_of_each_sheet_is_untouched(self, tmp_path: pathlib.Path) -> None:
        text = XlsxExtractor().extract(_calculated_narrative(tmp_path)).sections[0].text
        assert "1| Basis of Estimate — BOE Narr - HW Dispo" in text
        # J15 is blank and trailing, so row 15 ends at the quantity in H.
        assert "15|  |  |  |  |  |  |  | 120" in text

    def test_the_count_is_recorded_rather_than_announced(
        self, tmp_path: pathlib.Path
    ) -> None:
        """A calculated blank is not a problem, so it is not a warning.

        But it is not nothing either: the metadata says how many formula
        cells were read as stored blanks, so the difference from the old
        behaviour is visible to anyone who looks.
        """
        doc = XlsxExtractor().extract(_calculated_narrative(tmp_path))
        assert doc.metadata["formula_cells_cached_blank"] == str(len(_NARRATIVE_SHEETS))

    def test_only_the_calculated_sheet_is_cleared(self, tmp_path: pathlib.Path) -> None:
        """Sheet-by-sheet, not workbook-wide. One sheet forged, two not."""
        path = _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "one.xlsx",
            _as_excel_saves(sheet2=[_typed("J15")]),
        )
        warnings = _uncached_warnings(XlsxExtractor().extract(path))
        assert len(warnings) == 2
        assert not any(repr("BOE Narr - PMO") in w for w in warnings)


class TestTheRule:
    @pytest.mark.parametrize("stored", ["<v></v>", "<v/>", "<v />"])
    def test_an_empty_value_element_is_a_blank_however_it_is_spelled(
        self, tmp_path: pathlib.Path, stored: str
    ) -> None:
        path = _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "spelled.xlsx",
            _as_excel_saves(sheet1=[_typed("J15"), (_EMPTY_VALUE, stored)]),
        )
        doc = XlsxExtractor().extract(path)
        assert UNCACHED_FORMULA_MARKER not in doc.sections[0].text
        assert doc.metadata["formula_cells_cached_blank"] == "1"

    def test_a_string_type_over_no_value_element_is_still_uncached(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The first draft's false negative: POI 3.17/4.0.1, excelize, EPPlus."""
        path = _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "novalue.xlsx",
            _as_excel_saves(sheet1=[_typed("J15"), (_EMPTY_VALUE, "")]),
        )
        doc = XlsxExtractor().extract(path)
        assert UNCACHED_FORMULA_MARKER in doc.sections[0].text
        assert "J15" in _uncached_warnings(doc)[0]

    @pytest.mark.parametrize("declared", ["n", "b", "d", "e", "s", "inlineStr"])
    def test_any_other_declared_type_with_nothing_stored_is_still_uncached(
        self, tmp_path: pathlib.Path, declared: str
    ) -> None:
        """A number cannot be empty; ``s`` and ``inlineStr`` are never Excel's.

        In the surveyed corpus no formula cell carried ``t="s"`` and one
        carried ``inlineStr``, written by LibreOffice; every producer
        that put ``s`` on a formula did so over a stale or caller-supplied
        value.
        """
        path = _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "typed.xlsx",
            _as_excel_saves(sheet1=[_typed("J15", declared)]),
        )
        doc = XlsxExtractor().extract(path)
        assert UNCACHED_FORMULA_MARKER in doc.sections[0].text
        assert "J15" in _uncached_warnings(doc)[0]

    def test_whitespace_is_not_empty(self) -> None:
        assert not StoredResult("str", " ").is_calculated_blank
        assert StoredResult("str", "").is_calculated_blank
        assert not StoredResult("str", None).is_calculated_blank
        assert not StoredResult("str", "", inline=True).is_calculated_blank
        assert not StoredResult("s", "0").is_calculated_blank

    def test_a_calculated_blank_beside_a_real_hole_leaves_the_hole_marked(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Clearing one cell must not clear its neighbour on the same row."""
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "CostVol"
        sheet.append(["Category", "Hours", "Rate", "Extended", "Note"])
        sheet.append(["Sr Engineer", 1200, 185.5, "=B2*C2", '=IF(B2>0,"","x")'])
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)

        path = _rewrite(raw, tmp_path / "mixed.xlsx", _as_excel_saves(sheet1=[_typed("E2")]))
        doc = XlsxExtractor().extract(path)
        row = next(
            line for line in doc.sections[0].text.splitlines() if line.startswith("2| ")
        )
        fields = row.split("| ", 1)[1].split(" | ")
        assert fields == ["Sr Engineer", "1200", "185.5", UNCACHED_FORMULA_MARKER]
        warning = _uncached_warnings(doc)[0]
        assert "1 formula cell(s)" in warning
        assert "D2" in warning and "E2" not in warning

    def test_a_marker_that_is_cleared_does_not_keep_its_column_open(
        self, tmp_path: pathlib.Path
    ) -> None:
        """A cleared trailing cell must be trimmed like any other blank."""
        doc = XlsxExtractor().extract(_calculated_narrative(tmp_path))
        for line in doc.sections[0].text.splitlines():
            assert not line.endswith("| "), line

    def test_a_sheet_of_nothing_but_calculated_blanks_is_not_called_uncached(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The older all-blank warning blames a missing cache. Here there is one."""
        workbook = openpyxl.Workbook()
        workbook.active["A1"] = '=IF(1=1,"","x")'
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)

        path = _rewrite(raw, tmp_path / "blank.xlsx", _as_excel_saves(sheet1=[_typed("A1")]))
        doc = XlsxExtractor().extract(path)
        assert not any("cached results" in w for w in doc.warnings)
        assert _uncached_warnings(doc) == []


class TestTheWorkbooksOwnCalculationFlags:
    """Condition 4. What separates Excel's blanks from every mimic surveyed."""

    def test_full_calc_on_load_withholds_every_blank(self, tmp_path: pathlib.Path) -> None:
        """openpyxl, XlsxWriter, rust_xlsxwriter and EPPlus all declare it."""
        path = _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "flagged.xlsx",
            {f"xl/worksheets/sheet{i}.xml": [_typed("J15")] for i in (1, 2, 3)},
        )
        doc = XlsxExtractor().extract(path)
        warnings = _uncached_warnings(doc)
        assert len(warnings) == len(_NARRATIVE_SHEETS)
        assert all("fullCalcOnLoad" in w for w in warnings)

    @pytest.mark.parametrize(
        ("calc", "named"),
        [
            ('<calcPr calcId="191029" calcMode="manual"/>', "calcMode=manual"),
            ('<calcPr calcId="191029" forceFullCalc="1"/>', "forceFullCalc"),
            ('<calcPr calcId="191029" fullCalcOnLoad="true"/>', "fullCalcOnLoad"),
        ],
    )
    def test_manual_or_forced_calculation_withholds_them_too(
        self, tmp_path: pathlib.Path, calc: str, named: str
    ) -> None:
        path = _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "flagged.xlsx",
            {
                "xl/workbook.xml": [(re.compile(r"<calcPr[^>]*/>"), calc)],
                "xl/worksheets/sheet1.xml": [_typed("J15")],
            },
        )
        warning = _uncached_warnings(XlsxExtractor().extract(path))[0]
        assert "J15" in warning and named in warning

    def test_an_ordinary_calc_id_is_no_objection(self, tmp_path: pathlib.Path) -> None:
        """The DECM reference file in this repository, saved by Excel 16, says only this."""
        path = _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "excel.xlsx",
            {
                "xl/workbook.xml": [(re.compile(r"<calcPr[^>]*/>"), '<calcPr calcId="191028"/>')],
                "xl/worksheets/sheet1.xml": [_typed("J15")],
            },
        )
        assert "BOE Narr - HW Dispo" not in " ".join(
            _uncached_warnings(XlsxExtractor().extract(path))
        )


class TestEveryProducerShape:
    """One negative fixture per shape the survey measured on an uncomputed formula.

    Each is a formula whose true value is unknown. Each must stay marked.
    """

    @pytest.mark.parametrize(
        ("cell", "flag"),
        [
            pytest.param('<c r="A2" t="str"><f>B1*2</f></c>', False, id="excelize"),
            pytest.param('<c r="A2" t="s"><f>B1*2</f><v/></c>', False, id="npoi-keeps-s"),
            pytest.param('<c r="A2" t="s"><f>B1*2</f></c>', False, id="poi-3.17-unsetV"),
            pytest.param(
                '<c r="A2" t="inlineStr"><f>B1*2</f><is><t/></is></c>',
                False,
                id="poi-inlineStr",
            ),
            pytest.param(
                '<c r="A2" t="str"><f>B1*2</f><is><t></t></is><v></v></c>',
                False,
                id="inline-beside-value",
            ),
            pytest.param('<c r="A2" t="str"><f>B1*2</f><v></v></c>', True, id="rust_xlsxwriter"),
            pytest.param(
                '<c r="A2" t="str"><f t="array" ref="A2">B1*2</f><v></v></c>',
                True,
                id="xlsxwriter-array",
            ),
        ],
    )
    def test_the_shape_stays_uncached(
        self, tmp_path: pathlib.Path, cell: str, flag: bool
    ) -> None:
        source = tmp_path / "shape.xlsx"
        _minimal_package(
            source,
            {
                "xl/worksheets/sheet1.xml": (
                    '<worksheet xmlns="http://schemas.openxmlformats.org/'
                    'spreadsheetml/2006/main"><sheetData>'
                    f'<row r="2">{cell}</row></sheetData></worksheet>'
                )
            },
            calc='<calcPr calcId="124519" fullCalcOnLoad="1"/>' if flag else "",
        )
        with WorkbookXmlProbe(source) as probe:
            found = probe.result_types("Only", ["A2"])
        assert not any(result.is_calculated_blank for result in found.values())


class TestArrayFormulas:
    """An uncalculated array total used to render blank with no warning."""

    def test_an_uncached_array_anchor_is_marked(self, tmp_path: pathlib.Path) -> None:
        from openpyxl.worksheet.formula import ArrayFormula

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet["B1"], sheet["B2"] = 1, 2
        sheet["A1"] = ArrayFormula("A1", "=SUM(B1:B2)")
        path = tmp_path / "array.xlsx"
        workbook.save(path)

        doc = XlsxExtractor().extract(path)
        assert UNCACHED_FORMULA_MARKER in doc.sections[0].text
        assert "A1" in _uncached_warnings(doc)[0]

    def test_an_array_anchor_excel_calculated_to_blank_is_cleared(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Excel's dynamic-array shape from the corpus: t="str" on <c>, <v/>."""
        from openpyxl.worksheet.formula import ArrayFormula

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet["B1"] = ""
        sheet["A1"] = ArrayFormula("A1", "=T(B1)")
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)

        path = _rewrite(
            raw,
            tmp_path / "array.xlsx",
            _as_excel_saves(sheet1=[('<c r="A1"><f t="array"', '<c r="A1" t="str"><f t="array"')]),
        )
        doc = XlsxExtractor().extract(path)
        assert _uncached_warnings(doc) == []
        assert doc.metadata["formula_cells_cached_blank"] == "1"


class TestTheRowCapCountsWhatRenders:
    def test_rows_cleared_by_the_probe_do_not_use_up_the_cap(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Found by review: the cap once counted rows the probe then emptied."""
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(["Header", "Val"])
        for row in (2, 3, 4):
            sheet.cell(row=row, column=2, value='=IF(1=1,"","x")')
        for row in (5, 6, 7, 8):
            sheet.cell(row=row, column=1, value=f"data {row}")
        raw = tmp_path / "raw.xlsx"
        workbook.save(raw)
        path = _rewrite(
            raw,
            tmp_path / "capped.xlsx",
            _as_excel_saves(sheet1=[_typed(f"B{row}") for row in (2, 3, 4)]),
        )

        doc = XlsxExtractor(max_rows_per_sheet=3).extract(path)
        rendered = [
            line
            for line in doc.sections[0].text.splitlines()
            if line[:1].isdigit()
        ]
        assert [line.split("|")[0] for line in rendered] == ["1", "5", "6"]
        assert any("only the first 3 row(s)" in w for w in doc.warnings)

    def test_under_a_cap_the_warning_counts_only_rendered_markers(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Two surfaces, one fact (§8.1o), with a cap as without one."""
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        for row in range(1, 7):
            sheet.cell(row=row, column=1, value=f"=ROW()*{row}")
        path = tmp_path / "many.xlsx"
        workbook.save(path)

        doc = XlsxExtractor(max_rows_per_sheet=4).extract(path)
        warning = _uncached_warnings(doc)[0]
        stated = int(re.search(r"(\d+) formula cell\(s\)", warning).group(1))
        assert stated == _markers(doc) == 4


class TestTheProbeFindsTheRightCell:
    def test_sheets_are_found_through_relationships_not_file_order(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Nothing requires sheet N to live in ``sheetN.xml``.

        The parts are swapped and the relationships updated to match, so
        a probe that guessed by position would classify the wrong sheet's
        cell — and clear the warning on the sheet that still has a hole.
        """
        source = _narrative_workbook(tmp_path / "raw.xlsx")
        swap = [
            ("/xl/worksheets/sheet1.xml", "/xl/worksheets/TMP.xml"),
            ("/xl/worksheets/sheet3.xml", "/xl/worksheets/sheet1.xml"),
            ("/xl/worksheets/TMP.xml", "/xl/worksheets/sheet3.xml"),
        ]
        edits = _as_excel_saves(sheet1=[_typed("J15")])
        edits["xl/_rels/workbook.xml.rels"] = list(swap)
        edits["[Content_Types].xml"] = list(swap)
        path = _rewrite(
            source,
            tmp_path / "swapped.xlsx",
            edits,
            renames={
                "xl/worksheets/sheet1.xml": "xl/worksheets/sheet3.xml",
                "xl/worksheets/sheet3.xml": "xl/worksheets/sheet1.xml",
            },
        )
        warned = {
            re.search(r"Sheet '([^']+)'", w).group(1)
            for w in _uncached_warnings(XlsxExtractor().extract(path))
        }
        # "HW Dispo" now resolves to sheet3.xml, which holds the forged
        # (calculated) part; the other two hold real holes.
        assert warned == {"BOE Narr - PMO", "BOE Narr - HIF DisAssy"}

    def test_cells_without_a_reference_are_counted_into_place(
        self, tmp_path: pathlib.Path
    ) -> None:
        """``r`` is optional on ``<row>`` and ``<c>``. Count, as openpyxl does."""
        source = tmp_path / "bare.xlsx"
        _minimal_package(
            source,
            {
                "xl/worksheets/sheet1.xml": _sheet(
                    "<row><c><v>1</v></c></row>"
                    '<row><c t="str"><f>IF(1,"","x")</f><v></v></c>'
                    "<c><f>A1*2</f><v></v></c></row>"
                )
            },
        )
        with WorkbookXmlProbe(source) as probe:
            found = probe.result_types("Only", ["A2", "B2"])
        assert found["A2"].is_calculated_blank
        assert found["B2"].declared_type == "n"

    def test_a_cell_whose_reference_names_another_row_is_not_classified(
        self, tmp_path: pathlib.Path
    ) -> None:
        """openpyxl places it by the row; a reader of ``r`` would not. Ambiguous."""
        source = tmp_path / "conflict.xlsx"
        _minimal_package(
            source,
            {
                "xl/worksheets/sheet1.xml": _sheet(
                    '<row r="2"><c r="B3" t="str"><f>""</f><v/></c></row>'
                )
            },
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["B2", "B3"]) == {}

    def test_a_coordinate_that_appears_twice_is_not_classified(
        self, tmp_path: pathlib.Path
    ) -> None:
        source = tmp_path / "dup.xlsx"
        _minimal_package(
            source,
            {
                "xl/worksheets/sheet1.xml": _sheet(
                    '<row r="1"><c r="B1" t="str"><f>""</f><v/></c>'
                    '<c r="B1"><f>SUM(A1:A9)</f><v></v></c></row>'
                )
            },
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["B1"]) == {}

    def test_strict_namespaces_are_read_by_local_name(
        self, tmp_path: pathlib.Path
    ) -> None:
        source = tmp_path / "strict.xlsx"
        _minimal_package(
            source,
            {
                "xl/worksheets/sheet1.xml": (
                    '<worksheet xmlns="http://purl.oclc.org/ooxml/'
                    'spreadsheetml/main"><sheetData><row r="3">'
                    '<c r="C3" t="str"><f>""</f><v/></c>'
                    "</row></sheetData></worksheet>"
                )
            },
            main_ns="http://purl.oclc.org/ooxml/spreadsheetml/main",
            rel_ns="http://purl.oclc.org/ooxml/officeDocument/relationships",
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["C3"])["C3"].is_calculated_blank

    def test_it_stops_reading_at_the_end_of_the_last_wanted_row(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A flagged cell near the top of a large sheet costs kilobytes.

        Measured in bytes handed to the parser, because the first draft
        of this test asserted only that garbage after the cell did not
        lose the classification — and that passes with the early stop
        deleted, since the parse error is caught and the same answer
        returned. It was mutation-tested and survived; this replaced it.
        """
        filler = "".join(
            f'<row r="{n}"><c r="A{n}"><v>{n}</v></c></row>' for n in range(2, 60_000)
        )
        source = tmp_path / "large.xlsx"
        _minimal_package(
            source,
            {
                "xl/worksheets/sheet1.xml": _sheet(
                    '<row r="1"><c r="A1" t="str"><f>""</f><v></v></c></row>' + filler
                )
            },
        )
        with zipfile.ZipFile(source) as archive:
            part_size = archive.getinfo("xl/worksheets/sheet1.xml").file_size
        assert part_size > 2_000_000

        consumed: list[int] = []
        real_open = zipfile.ZipFile.open

        class Counting:
            def __init__(self, handle) -> None:
                self._handle = handle

            def read(self, size: int = -1) -> bytes:
                chunk = self._handle.read(size)
                consumed.append(len(chunk))
                return chunk

            def __enter__(self):
                return self

            def __exit__(self, *exc: object) -> None:
                self._handle.close()

        monkeypatch.setattr(
            zipfile.ZipFile,
            "open",
            lambda self, name, *a, **k: Counting(real_open(self, name, *a, **k)),
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["A1"])["A1"].is_calculated_blank
        assert sum(consumed) < part_size // 4

    def test_a_fault_past_the_last_wanted_row_does_not_lose_it(
        self, tmp_path: pathlib.Path
    ) -> None:
        source = tmp_path / "tail.xlsx"
        _minimal_package(
            source,
            {
                "xl/worksheets/sheet1.xml": (
                    '<worksheet xmlns="http://schemas.openxmlformats.org/'
                    'spreadsheetml/2006/main"><sheetData><row r="1">'
                    '<c r="A1" t="str"><f>""</f><v></v></c></row>'
                    "<row r='2'><c r='A2'><<<not xml"
                )
            },
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["A1"])["A1"].is_calculated_blank

    def test_a_cell_that_holds_no_formula_is_not_classified(
        self, tmp_path: pathlib.Path
    ) -> None:
        source = tmp_path / "plain.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _sheet('<row r="1"><c r="A1" t="str"><v></v></c></row>')},
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["A1"]) == {}

    def test_an_unknown_sheet_is_nothing_known(self, tmp_path: pathlib.Path) -> None:
        source = tmp_path / "plain.xlsx"
        _minimal_package(source, {"xl/worksheets/sheet1.xml": "<worksheet/>"})
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Missing", ["A1"]) == {}


_DOCTYPE_SHEET = (
    '<?xml version="1.0" encoding="{enc}"?><!DOCTYPE worksheet [<!ENTITY e "x">]>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<sheetData><row r="1"><c r="A1" t="str"><f>""</f><v></v></c></row>'
    "</sheetData></worksheet>"
)


class TestDeclarationsAreRefusedInAnyEncoding:
    """Found by review: a byte search for ``<!DOCTYPE`` misses UTF-16."""

    @pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
    def test_a_doctype_in_the_sheet_part_is_refused(
        self, tmp_path: pathlib.Path, encoding: str
    ) -> None:
        source = tmp_path / "doctype.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _DOCTYPE_SHEET.format(enc=encoding).encode(encoding)},
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["A1"]) == {}

    @pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
    def test_a_doctype_in_the_properties_part_is_refused(
        self, tmp_path: pathlib.Path, encoding: str
    ) -> None:
        app = (
            f'<?xml version="1.0" encoding="{encoding}"?>'
            '<!DOCTYPE Properties [<!ENTITY a "AAAAAAAAAA"><!ENTITY b "&a;&a;&a;&a;">]>'
            '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/'
            '2006/extended-properties"><Application>&b;&b;</Application></Properties>'
        )
        source = tmp_path / "app.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _sheet(""), "docProps/app.xml": app.encode(encoding)},
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.producer() is None

    def test_a_bare_doctype_with_no_entities_is_refused_too(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The DOCTYPE itself is refused, not only what it declares.

        Every fixture above also declares an entity, so each let the
        other handler catch it and the mutation run showed the DOCTYPE
        handler could be deleted unnoticed. This one declares nothing.
        """
        sheet = _DOCTYPE_SHEET.replace('[<!ENTITY e "x">]', "")
        source = tmp_path / "bare-doctype.xlsx"
        _minimal_package(
            source, {"xl/worksheets/sheet1.xml": sheet.format(enc="utf-8").encode()}
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["A1"]) == {}

    def test_the_same_part_without_the_declaration_is_read(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Control: UTF-16 itself is not what is refused."""
        sheet = _DOCTYPE_SHEET.replace('<!DOCTYPE worksheet [<!ENTITY e "x">]>', "")
        source = tmp_path / "utf16.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": sheet.format(enc="utf-16").encode("utf-16")},
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.result_types("Only", ["A1"])["A1"].is_calculated_blank


class TestEveryFailureFallsBackToTheOldWarning:
    """A probe failure can only leave the old report in place."""

    def test_a_probe_that_cannot_open_leaves_every_cell_marked(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _calculated_narrative(tmp_path)

        def refuse(*_args: object, **_kwargs: object) -> None:
            raise OSError("simulated")

        monkeypatch.setattr("app.documents.xlsx.WorkbookXmlProbe", refuse)
        doc = XlsxExtractor().extract(path)
        assert len(_uncached_warnings(doc)) == len(_NARRATIVE_SHEETS)
        assert "Basis of Estimate" in doc.sections[0].text

    def test_a_probe_that_raises_mid_question_leaves_every_cell_marked(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _calculated_narrative(tmp_path)

        def explode(self, sheet: str, cells: object) -> dict[str, StoredResult]:
            raise RuntimeError("simulated")

        monkeypatch.setattr(WorkbookXmlProbe, "result_types", explode)
        doc = XlsxExtractor().extract(path)
        assert len(_uncached_warnings(doc)) == len(_NARRATIVE_SHEETS)

    def test_a_workbook_with_no_empty_formula_never_opens_the_probe(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No flagged cell, no third read of the bytes."""
        workbook = openpyxl.Workbook()
        workbook.active.append(["Fee", 0, "text"])
        path = tmp_path / "plain.xlsx"
        workbook.save(path)

        opened: list[object] = []

        def record(*args: object, **kwargs: object) -> None:
            opened.append(args)
            raise AssertionError("the probe was opened")

        monkeypatch.setattr("app.documents.xlsx.WorkbookXmlProbe", record)
        XlsxExtractor().extract(path)
        assert opened == []


class TestTheWarningThatRemainsSaysMore:
    @staticmethod
    def _claiming(tmp_path: pathlib.Path, application: str) -> pathlib.Path:
        """Write a known claim, rather than relying on what openpyxl writes.

        openpyxl before 3.1.4 wrote ``Microsoft Excel`` there, found by
        review; a test asserting ``Openpyxl`` failed on it.
        """
        return _rewrite(
            _narrative_workbook(tmp_path / "raw.xlsx"),
            tmp_path / "claiming.xlsx",
            {
                "docProps/app.xml": [
                    (
                        re.compile(r"<Application>[^<]*</Application>"),
                        f"<Application>{application}</Application>",
                    )
                ]
            },
        )

    def test_it_names_the_application_the_file_claims(self, tmp_path: pathlib.Path) -> None:
        doc = XlsxExtractor().extract(self._claiming(tmp_path, "Acme Pricer 7"))
        warning = _uncached_warnings(doc)[0]
        assert "'Acme Pricer 7'" in warning
        assert "properties name the application" in warning

    def test_the_claim_is_bounded_and_stripped(self, tmp_path: pathlib.Path) -> None:
        """The name is the file author's text. Found unbounded by review."""
        # Tab, line feed and U+0085 are legal XML 1.0 and are control
        # characters. (``&#7;`` is not legal XML at all: expat refuses the
        # part, and the claim is simply absent.)
        doc = XlsxExtractor().extract(
            self._claiming(tmp_path, "Acme&#9;&#10;&#133;" + "X" * 5000)
        )
        warnings = _uncached_warnings(doc)
        assert warnings
        for warning in warnings:
            claimed = re.search(r"as '([^']*)'", warning).group(1)
            assert len(claimed) <= PRODUCER_NAME_LIMIT
            assert claimed.startswith("Acme X")
            assert not any(ch in claimed for ch in "\t\n\x85")

    def test_the_claim_is_read_once_per_workbook(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Found by review: it was re-parsed for every sheet's warning."""
        reads: list[str] = []
        real = WorkbookXmlProbe._scan_small

        def counting(self, name, *args, **kwargs):
            reads.append(name)
            return real(self, name, *args, **kwargs)

        monkeypatch.setattr(WorkbookXmlProbe, "_scan_small", counting)
        XlsxExtractor().extract(_narrative_workbook(tmp_path / "raw.xlsx"))
        assert reads.count("docProps/app.xml") == 1

    def test_no_claim_is_invented_when_the_file_makes_none(
        self, tmp_path: pathlib.Path
    ) -> None:
        source = _narrative_workbook(tmp_path / "raw.xlsx")
        path = tmp_path / "anonymous.xlsx"
        with zipfile.ZipFile(source) as archive, zipfile.ZipFile(path, "w") as out:
            for name in archive.namelist():
                if name != "docProps/app.xml":
                    out.writestr(name, archive.read(name))
        warning = _uncached_warnings(XlsxExtractor().extract(path))[0]
        assert "properties name the application" not in warning

    def test_it_forces_a_full_recalculation_rather_than_a_bare_save(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc = XlsxExtractor().extract(_narrative_workbook(tmp_path / "raw.xlsx"))
        warning = _uncached_warnings(doc)[0]
        assert "Ctrl+Alt+F9" in warning
        assert "copy" in warning

    def test_it_says_a_calculated_blank_is_not_what_it_is_reporting(
        self, tmp_path: pathlib.Path
    ) -> None:
        doc = XlsxExtractor().extract(_narrative_workbook(tmp_path / "raw.xlsx"))
        warning = _uncached_warnings(doc)[0]
        assert "calculated blank" in warning
        assert "is not listed here" in warning


def _sheet(rows: str) -> str:
    return (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{rows}</sheetData></worksheet>"
    )


def _minimal_package(
    path: pathlib.Path,
    parts: dict[str, str | bytes],
    *,
    main_ns: str = "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    rel_ns: str = (
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ),
    calc: str = "",
    sheets: str = '<sheet name="Only" sheetId="1" r:id="rId7"/>',
    workbook_extra: str = "",
    content_types: str | None = None,
) -> pathlib.Path:
    """Just enough of a package for :class:`WorkbookXmlProbe` to resolve a sheet.

    Not a workbook ``openpyxl`` would open — the probe is tested on its
    own here, against the parts it actually reads.
    """
    package_rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
        'relationships"><Relationship Id="rId1" Type="http://schemas.'
        'openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )
    workbook = (
        f'<workbook xmlns="{main_ns}" xmlns:r="{rel_ns}"><sheets>'
        f"{sheets}</sheets>{calc}{workbook_extra}</workbook>"
    )
    workbook_rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
        'relationships"><Relationship Id="rId7" Type="x/worksheet" '
        'Target="worksheets/sheet1.xml"/><Relationship Id="rId8" '
        'Type="x/worksheet" Target="worksheets/sheet2.xml"/></Relationships>'
    )
    with zipfile.ZipFile(path, "w") as out:
        if content_types is not None:
            out.writestr("[Content_Types].xml", content_types)
        out.writestr("_rels/.rels", package_rels)
        out.writestr("xl/workbook.xml", workbook)
        out.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        for name, content in parts.items():
            out.writestr(name, content)
    return path


# --- second review round: every way two readers can disagree about a cell ---

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_ONE_BLANK = (
    f'<worksheet xmlns="{_MAIN}"><sheetData>'
    '<row r="1"><c r="A1" t="str"><f>""</f><v/></c></row></sheetData></worksheet>'
)


def _with_sheet_data(tmp_path: pathlib.Path, body: str, *, before: str = "") -> pathlib.Path:
    """An openpyxl workbook whose one sheet is replaced by hand-written XML.

    The calculation flag openpyxl writes is removed, so these files carry
    what a calculating producer would declare — nothing — and the probe
    is actually consulted.
    """
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "placeholder"
    raw = tmp_path / "raw.xlsx"
    workbook.save(raw)
    sheet = (
        f'<worksheet xmlns="{_MAIN}" xmlns:x="urn:x">{before}'
        f"<sheetData>{body}</sheetData></worksheet>"
    )
    return _rewrite(
        raw,
        tmp_path / "crafted.xlsx",
        {
            "xl/workbook.xml": [(_CALC_ON_LOAD, "")],
            "xl/worksheets/sheet1.xml": [(re.compile(r"(?s)^.*$"), sheet)],
        },
    )


def _rendered(path: pathlib.Path, **options) -> tuple[str, list[str], str]:
    doc = XlsxExtractor(**options).extract(path)
    return (
        doc.sections[0].text if doc.sections else "",
        _uncached_warnings(doc),
        doc.metadata["formula_cells_cached_blank"],
    )


class TestTheTwoReadersMustAgree:
    """Found by the second review: crafted XML that reads differently to each."""

    def test_a_row_number_openpyxl_parses_as_a_float_is_the_same_row(
        self, tmp_path: pathlib.Path
    ) -> None:
        path = _with_sheet_data(
            tmp_path,
            '<row r="1"><c r="A1"><v>1</v></c></row>'
            '<row r="3.0"><c><f>SUM(9,9)</f></c></row>'
            '<row><c t="str"><f>IF(1,"",1)</f><v/></c></row>',
        )
        text, warnings, cleared = _rendered(path)
        assert f"3| {UNCACHED_FORMULA_MARKER}" in text
        assert "A3" in warnings[0] and "A4" not in warnings[0]
        assert cleared == "1"

    def test_a_cell_reference_is_parsed_as_leniently_as_openpyxl_parses_it(
        self, tmp_path: pathlib.Path
    ) -> None:
        """``coordinate_to_tuple`` ``int()``s the digits, so "A2 " is A2 to openpyxl.

        A stricter probe errs safe — the cell stays marked — but it is not
        the same cell-reading, and survived its mutant until this test.
        """
        path = _with_sheet_data(
            tmp_path,
            '<row r="1"><c r="A1"><v>1</v></c></row>'
            '<row r="2"><c r="A2 " t="str"><f>IF(1,"",1)</f><v/></c></row>',
        )
        _text, warnings, cleared = _rendered(path)
        assert warnings == []
        assert cleared == "1"

    def test_every_child_of_a_row_advances_the_column(self, tmp_path: pathlib.Path) -> None:
        path = _with_sheet_data(
            tmp_path,
            '<row r="1"><x:pad/><c><f>SUM(9,9)</f></c>'
            '<c t="str"><f>IF(1,"",1)</f><v/></c></row>',
        )
        text, warnings, cleared = _rendered(path)
        assert "B1" in warnings[0] and "C1" not in warnings[0]
        assert cleared == "1"

    @pytest.mark.parametrize(
        "cell",
        [
            pytest.param('<c r="B1" t="str"><f>SUM(9,9)</f><x:v/></c>', id="foreign-v"),
            pytest.param('<c r="B1" t="str"><f>SUM(9,9)<v/></f></c>', id="v-inside-f"),
            pytest.param(
                '<c r="B1" t="str"><f>SUM(9,9)</f><extLst><ext uri="u"><v/></ext></extLst></c>',
                id="v-inside-extLst",
            ),
        ],
    )
    @pytest.mark.filterwarnings("ignore:Unknown extension is not supported")
    def test_a_value_that_is_not_the_cells_own_is_not_its_value(
        self, tmp_path: pathlib.Path, cell: str
    ) -> None:
        path = _with_sheet_data(tmp_path, f'<row r="1"><c r="A1"><v>1</v></c>{cell}</row>')
        text, warnings, cleared = _rendered(path)
        assert UNCACHED_FORMULA_MARKER in text
        assert "B1" in warnings[0]
        assert cleared == "0"

    def test_a_row_in_a_foreign_namespace_is_not_a_row(self, tmp_path: pathlib.Path) -> None:
        path = _with_sheet_data(
            tmp_path,
            '<x:row><c t="str"><f>IF(1,"",1)</f><v/></c></x:row>'
            '<row><c><f>SUM(9,9)</f></c></row>',
        )
        text, warnings, _cleared = _rendered(path)
        assert UNCACHED_FORMULA_MARKER in text
        assert warnings

    def test_a_probe_answering_about_a_different_formula_is_not_believed(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The general guard, tested on its own: whatever the cause of the mismatch."""
        path = _calculated_narrative(tmp_path)

        def elsewhere(self, sheet: str, cells) -> dict[str, StoredResult]:
            return {cell: StoredResult("str", "", False, "SUM(A1:A9)") for cell in cells}

        monkeypatch.setattr(WorkbookXmlProbe, "result_types", elsewhere)
        doc = XlsxExtractor().extract(path)
        assert len(_uncached_warnings(doc)) == len(_NARRATIVE_SHEETS)
        assert doc.metadata["formula_cells_cached_blank"] == "0"

    def test_agreement_compares_the_whole_formula(self) -> None:
        from openpyxl.worksheet.formula import ArrayFormula

        stored = StoredResult("str", "", formula='IF(I15="","",1)')
        assert stored.agrees_with('=IF(I15="","",1)')
        assert not stored.agrees_with('=IF(I15="","",2)')
        assert not stored.agrees_with(None)
        assert stored.agrees_with(ArrayFormula("A1", '=IF(I15="","",1)'))
        assert StoredResult("str", "", formula="").agrees_with("=anything")


class TestSheetsAndCalculationAreReadWhereOpenpyxlReadsThem:
    def test_a_sheet_name_used_twice_maps_to_nothing(self, tmp_path: pathlib.Path) -> None:
        source = tmp_path / "dup.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _sheet(""), "xl/worksheets/sheet2.xml": _sheet("")},
            sheets=(
                '<sheet name="S" sheetId="1" r:id="rId7"/>'
                '<sheet name="S" sheetId="2" r:id="rId8"/>'
            ),
        )
        with WorkbookXmlProbe(source) as probe:
            assert "S" not in probe.sheet_parts()

    def test_only_the_relationship_id_attribute_counts(self, tmp_path: pathlib.Path) -> None:
        source = tmp_path / "nsid.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _sheet(""), "xl/worksheets/sheet2.xml": _sheet("")},
            sheets='<sheet xmlns:x="urn:x" name="S" sheetId="1" x:id="rId8" r:id="rId7"/>',
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.sheet_parts() == {"S": "xl/worksheets/sheet1.xml"}

    def test_a_sheet_element_outside_sheets_is_ignored(self, tmp_path: pathlib.Path) -> None:
        source = tmp_path / "extsheet.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _sheet(""), "xl/worksheets/sheet2.xml": _sheet("")},
            workbook_extra='<extLst><ext uri="u"><sheet name="Only" r:id="rId8"/></ext></extLst>',
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.sheet_parts() == {"Only": "xl/worksheets/sheet1.xml"}

    def test_a_package_that_names_two_workbooks_gets_no_answer(
        self, tmp_path: pathlib.Path
    ) -> None:
        source = tmp_path / "twowb.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _ONE_BLANK},
            content_types=(
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Override PartName="/xl/other.xml" ContentType="application/'
                'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>'
            ),
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.sheet_parts() == {}
            assert probe.result_types("Only", ["A1"]) == {}

    @pytest.mark.parametrize(
        ("calc", "extra", "named"),
        [
            pytest.param(
                '<calcPr fullCalcOnLoad="1"/>',
                '<extLst><ext uri="u"><calcPr/></ext></extLst>',
                "fullCalcOnLoad",
                id="flag-not-erased-by-nested-calcPr",
            ),
            pytest.param(
                '<calcPr calcId="1"/><calcPr calcId="2"/>', "", "more than one calcPr", id="two"
            ),
            pytest.param('<calcPr calcCompleted="0"/>', "", "calcCompleted=0", id="incomplete"),
        ],
    )
    def test_the_calculation_flags_are_the_workbooks_own(
        self, tmp_path: pathlib.Path, calc: str, extra: str, named: str
    ) -> None:
        source = tmp_path / "calc.xlsx"
        _minimal_package(
            source,
            {"xl/worksheets/sheet1.xml": _ONE_BLANK},
            calc=calc,
            workbook_extra=extra,
        )
        with WorkbookXmlProbe(source) as probe:
            assert probe.calculation_distrust() == named
            assert probe.result_types("Only", ["A1"]) == {}

    def test_a_damaged_member_is_nothing_known_not_an_exception(
        self, tmp_path: pathlib.Path
    ) -> None:
        """zlib.error and EOFError escaped the first draft's except clauses (review)."""
        source = tmp_path / "damaged.xlsx"
        app = (
            '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
            'extended-properties"><Application>' + "Excel " * 200 + "</Application></Properties>"
        )
        sheet = _sheet('<row r="1"><c r="A1" t="str"><f>""</f><v/></c></row>' * 50)
        with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as out:
            out.writestr("_rels/.rels", "")
            out.writestr("docProps/app.xml", app)
        _minimal_package(tmp_path / "base.xlsx", {"xl/worksheets/sheet1.xml": sheet})
        with zipfile.ZipFile(tmp_path / "base.xlsx") as base, zipfile.ZipFile(
            source, "w", zipfile.ZIP_DEFLATED
        ) as out:
            for name in base.namelist():
                out.writestr(name, base.read(name))
            out.writestr("docProps/app.xml", app)
        raw = bytearray(source.read_bytes())
        with zipfile.ZipFile(source) as archive:
            for name in ("docProps/app.xml", "xl/worksheets/sheet1.xml"):
                info = archive.getinfo(name)
                start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
                for offset in range(2, 12):
                    raw[start + offset] ^= 0xFF
        source.write_bytes(bytes(raw))

        with WorkbookXmlProbe(source) as probe:
            assert probe.producer() is None
            assert probe.result_types("Only", ["A1"]) == {}


class TestPreExistingHolesClosedOnTheWay:
    def test_a_sheet_whose_dimension_lies_is_read_in_full(self, tmp_path: pathlib.Path) -> None:
        """excelize writes <dimension ref="A1"/> whatever the sheet holds (survey).

        Read-only openpyxl trusted it and dropped every other cell with no
        warning, on ``main`` as on the first draft of this change.
        """
        path = _with_sheet_data(
            tmp_path,
            '<row r="1"><c r="A1" t="inlineStr"><is><t>Item</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>Cost</t></is></c></row>'
            '<row r="2"><c r="A2" t="inlineStr"><is><t>Widget</t></is></c>'
            '<c r="B2"><v>1250</v></c></row>',
            before='<dimension ref="A1"/>',
        )
        text, _warnings, _cleared = _rendered(path)
        assert "2| Widget | 1250" in text

    def test_an_uncached_data_table_is_marked(self, tmp_path: pathlib.Path) -> None:
        """openpyxl's round trip of an Excel data table loses its cache (review)."""
        path = _with_sheet_data(
            tmp_path,
            '<row r="1"><c r="A1"><v>1</v></c>'
            '<c r="B1"><f t="dataTable" ref="B1:B2" dt2D="0" dtr="0" r1="A1"/><v></v></c></row>',
        )
        text, warnings, _cleared = _rendered(path)
        assert UNCACHED_FORMULA_MARKER in text
        assert "B1" in warnings[0]

    def test_a_chart_sheet_does_not_cost_the_workbook(self, tmp_path: pathlib.Path) -> None:
        from openpyxl.chart import BarChart, Reference

        workbook = openpyxl.Workbook()
        workbook.active["A1"] = "data"
        workbook.active["A2"] = 5
        chart = BarChart()
        chart.add_data(Reference(workbook.active, min_col=1, min_row=2, max_row=2))
        workbook.create_chartsheet("Chart").add_chart(chart)
        path = tmp_path / "chart.xlsx"
        workbook.save(path)

        doc = XlsxExtractor().extract(path)
        assert "1| data" in doc.sections[0].text
        assert any("'Chart' is a chart sheet" in w for w in doc.warnings)

    def test_a_formula_pass_that_fails_partway_keeps_the_document(
        self, tmp_path: pathlib.Path
    ) -> None:
        """openpyxl's shared-formula translator raises on cells with no r (review)."""
        path = _with_sheet_data(
            tmp_path,
            '<row><c><v>1</v></c><c><f t="shared" si="0" ref="B1:B2">A1*2</f><v>2</v></c></row>'
            '<row><c><v>3</v></c><c><f t="shared" si="0"/><v>6</v></c></row>',
        )
        doc = XlsxExtractor().extract(path)
        assert "1| 1 | 2" in doc.sections[0].text
        assert "2| 3 | 6" in doc.sections[0].text
        assert any("stopped partway" in w for w in doc.warnings)

    def test_data_only_past_the_column_cap_is_still_reported(
        self, tmp_path: pathlib.Path
    ) -> None:
        """A row whose only data lies past the cap: a regression in the first draft."""
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet["A1"], sheet["B1"] = "label", 10
        sheet["E2"] = 5000
        sheet["A3"], sheet["B3"] = "total", 20
        path = tmp_path / "wide.xlsx"
        workbook.save(path)

        doc = XlsxExtractor(max_columns=2).extract(path)
        assert any("columns beyond the first 2 held data" in w for w in doc.warnings)
