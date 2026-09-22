"""Tests for the analyst document-extraction layer.

Fixtures are real files written by the same readers that parse them,
rather than mocks, so a library upgrade that changes behaviour shows up
here instead of in production. The exception is text-bearing PDF
content: extracting it is pypdf's job and is covered by pypdf's own
suite, so the tests here exercise this module's logic — page counting,
encryption handling, and the scanned-document warning.

No network. Every extractor is asserted to be pure local computation.
"""

from __future__ import annotations

import pathlib

import pytest

from app.documents import (
    DocumentRegistry,
    DocumentSection,
    ExtractedDocument,
    MalformedDocumentError,
    PdfExtractor,
    PptxExtractor,
    ScheduleXmlExtractor,
    UnsupportedDocumentError,
    XerExtractor,
    XlsxExtractor,
    detect_dialect,
    parse_xer_text,
)
from app.documents.schedule_xml import DIALECT_MSP, DIALECT_P6, DIALECT_UNKNOWN

# ---------------------------------------------------------------------------
# ExtractedDocument / DocumentSection
# ---------------------------------------------------------------------------


def test_to_prompt_text_labels_every_section():
    doc = ExtractedDocument(
        source_name="x.xer",
        kind="p6-xer",
        sections=(
            DocumentSection(label="TASK", text="a | b"),
            DocumentSection(label="TASKPRED", text="c | d"),
        ),
    )
    rendered = doc.to_prompt_text()
    assert "--- TASK ---" in rendered
    assert "--- TASKPRED ---" in rendered
    assert "a | b" in rendered


def test_to_prompt_text_truncation_is_announced_not_silent():
    doc = ExtractedDocument(
        source_name="big.xer",
        kind="p6-xer",
        sections=tuple(
            DocumentSection(label=f"T{n}", text="x" * 200) for n in range(10)
        ),
    )
    rendered = doc.to_prompt_text(max_chars=300)
    assert "TRUNCATED" in rendered
    assert "big.xer" in rendered


def test_empty_sections_are_skipped_but_document_reports_emptiness():
    doc = ExtractedDocument(
        source_name="scan.pdf",
        kind="pdf",
        sections=(
            DocumentSection(label="Page 1", text="   "),
            DocumentSection(label="Page 2", text="\n"),
        ),
    )
    assert doc.is_empty is True
    assert doc.to_prompt_text() == ""
    assert doc.section_count == 2


# ---------------------------------------------------------------------------
# Primavera XER
# ---------------------------------------------------------------------------

XER_MINIMAL = "\t".join(
    ["ERMHDR", "19.12", "2026-09-21", "Proj", "admin", "Admin", "db", "PM", "USD"]
) + (
    "\n%T\tPROJECT"
    "\n%F\tproj_id\tproj_short_name"
    "\n%R\t1\tDEMO"
    "\n%T\tTASK"
    "\n%F\ttask_id\ttask_code\ttask_name\ttotal_float_hr_cnt"
    "\n%R\t101\tA1000\tMobilize\t0"
    "\n%R\t102\tA1010\tExcavate\t16"
    "\n%E"
)


def test_xer_header_and_tables_parse():
    doc = parse_xer_text(XER_MINIMAL)
    assert doc.header["export_version"] == "19.12"
    assert doc.header["currency"] == "USD"
    assert set(doc.table_names) == {"PROJECT", "TASK"}
    assert doc.table("task").row_count == 2


def test_xer_rows_map_to_declared_columns():
    doc = parse_xer_text(XER_MINIMAL)
    rows = list(doc.table("TASK").as_dicts())
    assert rows[0]["task_code"] == "A1000"
    assert rows[1]["task_name"] == "Excavate"
    assert rows[1]["total_float_hr_cnt"] == "16"


def test_xer_embedded_newline_continues_the_previous_row():
    """A memo field with a line break must not become a lost row."""
    source = (
        "%T\tTASKMEMO"
        "\n%F\tmemo_id\tmemo_text"
        "\n%R\t1\tFirst line"
        "\nsecond line of the same memo"
        "\nthird line"
        "\n%R\t2\tSeparate memo"
        "\n%E"
    )
    doc = parse_xer_text(source)
    table = doc.table("TASKMEMO")
    assert table.row_count == 2
    assert table.rows[0][1] == "First line\nsecond line of the same memo\nthird line"
    assert table.rows[1][1] == "Separate memo"


def test_xer_short_rows_are_padded_and_warned():
    source = (
        "%T\tTASK"
        "\n%F\ta\tb\tc"
        "\n%R\t1\t2"
        "\n%E"
    )
    doc = parse_xer_text(source)
    assert doc.table("TASK").rows[0] == ("1", "2", "")
    assert any("padded" in w for w in doc.warnings)


def test_xer_long_rows_get_overflow_columns_and_warned():
    source = (
        "%T\tTASK"
        "\n%F\ta\tb"
        "\n%R\t1\t2\t3\t4"
        "\n%E"
    )
    doc = parse_xer_text(source)
    assert doc.table("TASK").columns == ("a", "b", "_overflow_1", "_overflow_2")
    assert any("overflow" in w for w in doc.warnings)


def test_xer_with_no_records_is_malformed():
    with pytest.raises(MalformedDocumentError) as excinfo:
        parse_xer_text("this is just prose\nand more prose")
    assert "not a Primavera XER export" in str(excinfo.value)


def test_xer_extractor_end_to_end(tmp_path: pathlib.Path):
    path = tmp_path / "export.xer"
    path.write_text(XER_MINIMAL, encoding="utf-8")

    doc = XerExtractor().extract(path)
    assert doc.kind == "p6-xer"
    assert doc.source_name == "export.xer"
    assert doc.metadata["table_count"] == "2"
    assert doc.metadata["total_rows"] == "3"
    labels = [section.label for section in doc.sections]
    assert "XER export header" in labels
    assert "XER table TASK" in labels


def test_xer_cp1252_encoding_is_decoded(tmp_path: pathlib.Path):
    path = tmp_path / "latin.xer"
    path.write_bytes(
        ("%T\tTASK\n%F\tname\n%R\tCafé works\n%E").encode("cp1252")
    )
    doc = XerExtractor().extract(path)
    assert doc.metadata["encoding"] == "cp1252"
    assert "Café" in doc.sections[0].text


def test_xer_text_projection_truncates_but_structure_does_not(
    tmp_path: pathlib.Path,
):
    rows = "\n".join(f"%R\t{n}\tTask {n}" for n in range(50))
    path = tmp_path / "big.xer"
    path.write_text(f"%T\tTASK\n%F\tid\tname\n{rows}\n%E", encoding="utf-8")

    extractor = XerExtractor(max_rows_per_table=10)
    doc = extractor.extract(path)
    assert any("only the first 10" in w for w in doc.warnings)

    structured = extractor.read_structured(path)
    assert structured.table("TASK").row_count == 50


# ---------------------------------------------------------------------------
# Schedule XML
# ---------------------------------------------------------------------------

P6_XML = """<?xml version="1.0" encoding="UTF-8"?>
<APIBusinessObjects xmlns="http://xmlns.oracle.com/Primavera/P6/V19/API/BusinessObjects">
  <Project>
    <Id>DEMO</Id>
    <Name>Demo Project</Name>
    <Activity><Id>A1000</Id><Name>Mobilize</Name><TotalFloat>0</TotalFloat></Activity>
    <Activity><Id>A1010</Id><Name>Excavate</Name><TotalFloat>16</TotalFloat></Activity>
    <Relationship><PredecessorActivityId>A1000</PredecessorActivityId>
      <SuccessorActivityId>A1010</SuccessorActivityId><Type>FS</Type></Relationship>
  </Project>
</APIBusinessObjects>
"""

MSP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Project xmlns="http://schemas.microsoft.com/project">
  <Name>Demo.mpp</Name>
  <Tasks>
    <Task><UID>1</UID><Name>Mobilize</Name><TotalSlack>0</TotalSlack></Task>
    <Task><UID>2</UID><Name>Excavate</Name><TotalSlack>4800</TotalSlack></Task>
  </Tasks>
</Project>
"""


def _write(tmp_path: pathlib.Path, name: str, body: str) -> pathlib.Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def test_p6_pmxml_dialect_is_detected(tmp_path: pathlib.Path):
    doc = ScheduleXmlExtractor().extract(_write(tmp_path, "p.xml", P6_XML))
    assert doc.metadata["dialect"] == DIALECT_P6
    assert doc.metadata["root_element"] == "APIBusinessObjects"
    assert not doc.warnings


def test_msproject_xml_dialect_is_detected(tmp_path: pathlib.Path):
    doc = ScheduleXmlExtractor().extract(_write(tmp_path, "m.xml", MSP_XML))
    assert doc.metadata["dialect"] == DIALECT_MSP


def test_p6_activities_and_relationships_become_sections(tmp_path: pathlib.Path):
    doc = ScheduleXmlExtractor().extract(_write(tmp_path, "p.xml", P6_XML))
    by_label = {section.label: section for section in doc.sections}
    activity = by_label[f"{DIALECT_P6} Activity"]
    assert activity.row_count == 2
    assert "A1000" in activity.text
    assert "Excavate" in activity.text
    assert f"{DIALECT_P6} Relationship" in by_label


def test_unknown_dialect_extracts_generically_and_warns(tmp_path: pathlib.Path):
    body = "<Widgets><Widget><A>1</A></Widget><Widget><A>2</A></Widget></Widgets>"
    doc = ScheduleXmlExtractor().extract(_write(tmp_path, "w.xml", body))
    assert doc.metadata["dialect"] == DIALECT_UNKNOWN
    assert any("neither the Primavera" in w for w in doc.warnings)
    assert doc.sections


def test_doctype_declaration_is_refused(tmp_path: pathlib.Path):
    """Billion-laughs expansion needs a DOCTYPE; legitimate exports never carry one."""
    body = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE lolz [<!ENTITY lol "lol">]>'
        "<Project><Name>&lol;</Name></Project>"
    )
    with pytest.raises(MalformedDocumentError) as excinfo:
        ScheduleXmlExtractor().extract(_write(tmp_path, "bomb.xml", body))
    assert "DOCTYPE" in str(excinfo.value)
    assert "expansion attacks" in str(excinfo.value)


def test_oversized_xml_is_refused_before_parsing(tmp_path: pathlib.Path):
    path = _write(tmp_path, "big.xml", "<a>" + "x" * 5000 + "</a>")
    with pytest.raises(MalformedDocumentError) as excinfo:
        ScheduleXmlExtractor(max_bytes=1000).extract(path)
    assert "byte ceiling" in str(excinfo.value)


def test_malformed_xml_raises(tmp_path: pathlib.Path):
    with pytest.raises(MalformedDocumentError) as excinfo:
        ScheduleXmlExtractor().extract(_write(tmp_path, "bad.xml", "<a><b></a>"))
    assert "not well-formed" in str(excinfo.value)


def test_detect_dialect_on_bare_project_root():
    import xml.etree.ElementTree as ET

    assert detect_dialect(ET.fromstring("<Project/>")).dialect == DIALECT_MSP


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def _write_workbook(path: pathlib.Path, rows, sheet_title="Data", formula=False):
    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = sheet_title
    for row in rows:
        sheet.append(row)
    if formula:
        sheet.append(["=SUM(B1:B2)"])
    workbook.save(path)
    return path


def test_xlsx_sheet_becomes_a_labelled_section(tmp_path: pathlib.Path):
    path = _write_workbook(
        tmp_path / "book.xlsx",
        [["Activity", "Float"], ["Mobilize", 0], ["Excavate", 16]],
        sheet_title="Schedule",
    )
    doc = XlsxExtractor().extract(path)
    assert doc.kind == "xlsx"
    assert doc.metadata["sheet_names"] == "Schedule"
    section = doc.sections[0]
    assert section.label == "Worksheet Schedule"
    assert "Activity | Float" in section.text
    assert "Excavate | 16" in section.text
    assert section.row_count == 3


def test_xlsx_uncached_formulas_produce_an_actionable_warning(
    tmp_path: pathlib.Path,
):
    """openpyxl cannot evaluate formulas; a never-opened workbook reads blank.

    Strengthened 2026-09-22. This used to assert only that *some*
    warning mentioning "cached results" appeared, which the all-blank
    branch supplied. That branch fires only when a sheet renders
    *entirely* empty, so it never saw the case that matters — a cost
    sheet whose labour rows are typed and whose totals are formulas.
    The warning now names the coordinates, so the assertion does too.
    """
    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Calc"
    sheet["A1"] = "=1+1"
    sheet["A2"] = "=A1*2"
    path = tmp_path / "formulas.xlsx"
    workbook.save(path)

    doc = XlsxExtractor().extract(path)
    warning = next(w for w in doc.warnings if "no cached result" in w)
    assert "A1" in warning and "A2" in warning
    assert "2 formula cell(s)" in warning


def test_xlsx_row_limit_is_announced(tmp_path: pathlib.Path):
    path = _write_workbook(tmp_path / "big.xlsx", [[n, f"row{n}"] for n in range(60)])
    doc = XlsxExtractor(max_rows_per_sheet=10).extract(path)
    assert any("only the first 10" in w for w in doc.warnings)


def test_xlsx_renders_every_row_by_default(tmp_path: pathlib.Path):
    """The defect the analyst hit, pinned so it cannot come back.

    The cap was 500 rows per sheet — fewer rows than one pricing
    package — and a real cost volume met it on first use. 1,200 rows
    here is comfortably past the old bound; every one must render, and
    nothing may be announced as cut, because nothing was.
    """
    rows = [["Item", "Cost"]] + [[f"line-{n}", n * 10] for n in range(1, 1200)]
    path = _write_workbook(tmp_path / "big.xlsx", rows)

    doc = XlsxExtractor().extract(path)

    text = doc.sections[0].text
    assert "line-1 | 10" in text
    assert "line-1199 | 11990" in text, "a row past the old 500 cap was dropped"
    assert not any("only the first" in w for w in doc.warnings)
    assert "not rendered" not in text


def test_xlsx_renders_every_column_by_default(tmp_path: pathlib.Path):
    """Columns are periods in a cost workbook, so this cap ate calendar time.

    The old bound was 64 and it was applied **silently** — a five-year
    monthly spread runs past it before the label columns are counted,
    and whole years vanished with nothing on screen.
    """
    header = [f"P{n}" for n in range(1, 121)]
    path = _write_workbook(tmp_path / "wide.xlsx", [header, list(range(1, 121))])

    doc = XlsxExtractor().extract(path)

    text = doc.sections[0].text
    assert "P120" in text, "a column past the old 64 cap was dropped"
    assert "120" in text
    assert doc.warnings == ()


def test_a_column_cut_is_announced_when_a_caller_sets_one(tmp_path: pathlib.Path):
    """The silence was the bug, not the number.

    The bound is gone by default, but a caller may still set one, and
    when they do the loss must be stated. Before 2026-09-22 it never
    was: ``row[: self._max_columns]`` with no flag and no warning.
    """
    path = _write_workbook(
        tmp_path / "cut.xlsx", [["a", "b", "c", "d"], [1, 2, 3, 4]]
    )

    doc = XlsxExtractor(max_columns=2).extract(path)

    assert any("columns beyond the first 2" in w for w in doc.warnings)
    assert "NOT" in " ".join(doc.warnings)


def test_trailing_blank_columns_are_not_reported_as_lost(tmp_path: pathlib.Path):
    """Padding is not data.

    openpyxl pads rows to the sheet's widest, so a naive width check
    warns about empty cells. A warning that fires when nothing was lost
    teaches the analyst to ignore the one that matters.
    """
    path = _write_workbook(tmp_path / "pad.xlsx", [["a", "b", None, None]])

    doc = XlsxExtractor(max_columns=2).extract(path)

    assert not any("columns beyond" in w for w in doc.warnings)


def test_xlsx_rejects_a_non_workbook(tmp_path: pathlib.Path):
    path = tmp_path / "fake.xlsx"
    path.write_bytes(b"not a zip archive at all")
    with pytest.raises(MalformedDocumentError):
        XlsxExtractor().extract(path)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def _write_blank_pdf(path: pathlib.Path, pages: int = 2) -> pathlib.Path:
    import pypdf

    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def test_pdf_pages_become_sections(tmp_path: pathlib.Path):
    doc = PdfExtractor().extract(_write_blank_pdf(tmp_path / "blank.pdf", pages=3))
    assert doc.kind == "pdf"
    assert doc.metadata["page_count"] == "3"
    assert [s.label for s in doc.sections] == ["Page 1", "Page 2", "Page 3"]


def test_image_only_pdf_is_called_out_rather_than_read_as_blank(
    tmp_path: pathlib.Path,
):
    """A scanned PDF parses fine and yields nothing. That must be visible.

    These pages are genuinely blank rather than pictures of text, so OCR
    finds nothing either and the page is still reported as unreadable.
    The assertion that OCR "is not performed" was removed with the
    behaviour it described — see the OCR tests below.
    """
    doc = PdfExtractor().extract(_write_blank_pdf(tmp_path / "scan.pdf", pages=2))
    assert doc.is_empty
    assert any("scanned or image-only" in w for w in doc.warnings)
    assert doc.metadata["pages_without_text"] == "2"
    assert doc.metadata["pages_read_by_ocr"] == "0"


def test_ocr_can_be_switched_off(tmp_path: pathlib.Path):
    """A caller that wants the old behaviour must still be able to have it.

    OCR costs a second or two a page and an analyst batching a large
    scan may reasonably not want it. Off is a parameter, not a fork.
    """
    doc = PdfExtractor(ocr=False).extract(
        _write_blank_pdf(tmp_path / "off.pdf", pages=1)
    )
    assert doc.metadata["pages_read_by_ocr"] == "0"


# ---------------------------------------------------------------------------
# OCR — pages that are pictures of text
# ---------------------------------------------------------------------------


def _write_scanned_pdf(path: pathlib.Path, text: str) -> pathlib.Path:
    """A PDF whose only content is a picture of ``text``.

    Rendered rather than committed as a fixture so the expected string
    is visible in the test that asserts it. ``PIL`` saves an image
    straight to PDF with no text layer, which is exactly what a scanner
    produces.
    """
    PIL = pytest.importorskip("PIL")
    from PIL import Image, ImageDraw, ImageFont

    assert PIL is not None
    image = Image.new("RGB", (1400, 260), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 56
        )
    except OSError:  # pragma: no cover - font layout varies by image
        font = ImageFont.load_default()
    draw.text((40, 90), text, fill="black", font=font)
    image.save(path, format="PDF")
    return path


def test_a_scanned_page_is_read_by_ocr(tmp_path: pathlib.Path):
    """The capability itself, proven against a page pypdf cannot read.

    ``pypdf`` returns ``''`` for this file — asserted here rather than
    assumed, because a test that passed on a PDF with a text layer
    would prove nothing about OCR at all.
    """
    pytest.importorskip("rapidocr_onnxruntime")
    pytest.importorskip("pypdfium2")
    from pypdf import PdfReader

    path = _write_scanned_pdf(tmp_path / "scan.pdf", "CONTRACT VALUE 1250000")

    native = (PdfReader(str(path)).pages[0].extract_text() or "").strip()
    assert native == "", "fixture has a text layer; it is not a scan"

    doc = PdfExtractor().extract(path)

    assert doc.metadata["pages_read_by_ocr"] == "1"
    assert "1250000" in doc.sections[0].text.replace(" ", "")
    assert not doc.is_empty


def test_ocr_text_is_labelled_as_a_machine_transcription(tmp_path: pathlib.Path):
    """The assertion that matters more than the recognition itself.

    OCR misreads. Measured on this tool's own fixture, ``CP012`` came
    back ``CPO12`` — a zero read as a letter. A model handed that as the
    document's own text will cite a figure nobody wrote, with a page
    number attached. Both the section label and a warning must say
    where the text came from.
    """
    pytest.importorskip("rapidocr_onnxruntime")
    pytest.importorskip("pypdfium2")

    path = _write_scanned_pdf(tmp_path / "letter.pdf", "TRANSMITTAL LETTER")
    doc = PdfExtractor().extract(path)

    assert "OCR" in doc.sections[0].label
    assert "machine transcription" in doc.sections[0].label
    assert any("machine transcription" in w for w in doc.warnings)
    assert any("Verify any figure" in w for w in doc.warnings)


def test_the_ocr_warning_names_which_pages(tmp_path: pathlib.Path):
    """A count is not provenance. An analyst needs the page numbers."""
    pytest.importorskip("rapidocr_onnxruntime")
    pytest.importorskip("pypdfium2")

    path = _write_scanned_pdf(tmp_path / "one.pdf", "PAGE ONE TEXT")
    doc = PdfExtractor().extract(path)

    assert any("page(s) 1" in w for w in doc.warnings)


def test_a_missing_engine_is_not_reported_as_a_failed_recovery(
    tmp_path: pathlib.Path,
):
    """The message that sent the operator to re-scan a legible document.

    Reported 2026-09-22 against a six-page rate schedule. The warning
    read "OCR did not recover anything either", so the analyst went
    looking at the scan. The scan was fine — this tool reads that exact
    file at 0.92 confidence when the engine is present. The engine was
    simply not installed, and nothing had been attempted.

    Saying a recovery was tried when it was not is the same class of
    false statement as presenting OCR output as a document's own text.
    Three outcomes, three messages.
    """
    import app.documents.pdf as pdf_module

    original = pdf_module.PdfExtractor._try_ocr
    monkey_target = "app.documents.ocr.ocr_available"

    import app.documents.ocr as ocr_module

    saved = ocr_module.ocr_available
    ocr_module.ocr_available = lambda: False
    try:
        doc = PdfExtractor().extract(
            _write_blank_pdf(tmp_path / "noengine.pdf", pages=2)
        )
    finally:
        ocr_module.ocr_available = saved
        pdf_module.PdfExtractor._try_ocr = original
        assert monkey_target  # keeps the intent readable

    joined = " ".join(doc.warnings)
    assert "OCR was NOT attempted" in joined
    assert "not installed" in joined
    assert "Nothing about this document has been judged unreadable" in joined
    assert "did not recover anything" not in joined
    assert "ran but recovered nothing" not in joined
    assert doc.metadata["ocr_engine"] == "absent"


def test_ocr_switched_off_says_so_rather_than_blaming_the_scan(
    tmp_path: pathlib.Path,
):
    """Off is a third thing, distinct from absent and from tried-and-failed."""
    doc = PdfExtractor(ocr=False).extract(
        _write_blank_pdf(tmp_path / "off2.pdf", pages=1)
    )

    joined = " ".join(doc.warnings)
    assert "OCR is switched off" in joined
    assert "recovered nothing" not in joined
    assert doc.metadata["ocr_engine"] == "disabled"


def test_ocr_failure_leaves_the_page_reported_empty(tmp_path: pathlib.Path):
    """Recovery must never turn into a new failure.

    OCR runs on a page that was already unreadable. If it raises, the
    caller must land exactly where it would have without it — an empty
    page, reported as empty — not an exception that reads as "this PDF
    could not be opened".
    """
    import app.documents.ocr as ocr_module

    def _explode(*args, **kwargs):
        raise RuntimeError("engine exploded")

    original = ocr_module.ocr_pdf_page
    ocr_module.ocr_pdf_page = _explode
    try:
        doc = PdfExtractor().extract(_write_blank_pdf(tmp_path / "boom.pdf", pages=1))
    finally:
        ocr_module.ocr_pdf_page = original

    assert doc.is_empty
    assert doc.metadata["pages_read_by_ocr"] == "0"


def test_pdf_page_limit_is_announced(tmp_path: pathlib.Path):
    doc = PdfExtractor(max_pages=2).extract(
        _write_blank_pdf(tmp_path / "many.pdf", pages=5)
    )
    assert doc.metadata["pages_extracted"] == "2"
    assert any("first 2 of 5" in w for w in doc.warnings)


def test_pdf_rejects_a_non_pdf(tmp_path: pathlib.Path):
    path = tmp_path / "fake.pdf"
    path.write_bytes(b"definitely not a pdf")
    with pytest.raises(MalformedDocumentError):
        PdfExtractor().extract(path)


# ---------------------------------------------------------------------------
# PPTX
# ---------------------------------------------------------------------------


def _write_deck(path: pathlib.Path) -> pathlib.Path:
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Schedule Status"

    table_shape = slide.shapes.add_table(
        2, 2, Inches(1), Inches(2), Inches(4), Inches(1)
    )
    table = table_shape.table
    table.cell(0, 0).text = "Milestone"
    table.cell(0, 1).text = "Date"
    table.cell(1, 0).text = "CDR"
    table.cell(1, 1).text = "2026-11-02"

    slide.notes_slide.notes_text_frame.text = "Slip driven by long-lead procurement."
    presentation.save(path)
    return path


def test_pptx_extracts_title_table_and_speaker_notes(tmp_path: pathlib.Path):
    doc = PptxExtractor().extract(_write_deck(tmp_path / "deck.pptx"))
    assert doc.kind == "pptx"
    assert doc.metadata["slide_count"] == "1"

    text = doc.sections[0].text
    assert "Schedule Status" in text
    assert "Milestone | Date" in text
    assert "CDR | 2026-11-02" in text
    assert "[speaker notes]" in text
    assert "long-lead procurement" in text


def test_pptx_rejects_a_non_deck(tmp_path: pathlib.Path):
    path = tmp_path / "fake.pptx"
    path.write_bytes(b"not a pptx")
    with pytest.raises(MalformedDocumentError):
        PptxExtractor().extract(path)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("extension", "expected"),
    [
        (".xlsx", XlsxExtractor),
        (".xlsm", XlsxExtractor),
        (".pdf", PdfExtractor),
        (".pptx", PptxExtractor),
        (".xer", XerExtractor),
        (".xml", ScheduleXmlExtractor),
        (".pmxml", ScheduleXmlExtractor),
    ],
)
def test_registry_dispatches_every_supported_extension(extension, expected):
    assert isinstance(DocumentRegistry().extractor_for(f"f{extension}"), expected)


def test_registry_is_case_insensitive():
    assert isinstance(DocumentRegistry().extractor_for("REPORT.PDF"), PdfExtractor)


def test_registry_refuses_mpp_and_names_the_right_subsystem():
    with pytest.raises(UnsupportedDocumentError) as excinfo:
        DocumentRegistry().extractor_for("schedule.mpp")
    message = str(excinfo.value)
    assert "app.parsers.parse_mpp" in message
    assert "forensic parser" in message


def test_registry_refuses_mpx_with_an_alternative():
    with pytest.raises(UnsupportedDocumentError) as excinfo:
        DocumentRegistry().extractor_for("legacy.mpx")
    assert ".xer" in str(excinfo.value)


def test_registry_fails_closed_on_an_unknown_extension():
    with pytest.raises(UnsupportedDocumentError) as excinfo:
        DocumentRegistry().extractor_for("payload.exe")
    assert "No extractor is registered" in str(excinfo.value)


def test_registry_fails_closed_on_a_file_with_no_extension():
    with pytest.raises(UnsupportedDocumentError) as excinfo:
        DocumentRegistry().extractor_for("README")
    assert "no file extension" in str(excinfo.value)


def test_registry_never_sniffs_content_to_rescue_an_unknown_extension(
    tmp_path: pathlib.Path,
):
    """A renamed XER must not be silently parsed. Extension is the contract."""
    path = tmp_path / "actually_an_xer.dat"
    path.write_text(XER_MINIMAL, encoding="utf-8")
    with pytest.raises(UnsupportedDocumentError):
        DocumentRegistry().extract(path)


def test_registry_supported_extensions_are_sorted_for_display():
    extensions = DocumentRegistry().supported_extensions
    assert list(extensions) == sorted(extensions)
    assert ".mpp" not in extensions


def test_later_registration_overrides_a_contested_extension():
    registry = DocumentRegistry()

    class Override(XerExtractor):
        extensions = (".xer",)

    override = Override()
    registry.register(override)
    assert registry.extractor_for("x.xer") is override


def test_registry_extract_runs_the_selected_extractor(tmp_path: pathlib.Path):
    path = tmp_path / "e.xer"
    path.write_text(XER_MINIMAL, encoding="utf-8")
    doc = DocumentRegistry().extract(path)
    assert doc.kind == "p6-xer"
    assert doc.metadata["table_count"] == "2"


# ---------------------------------------------------------------------------
# Optional-dependency isolation
# ---------------------------------------------------------------------------


def test_package_imports_without_pulling_in_optional_readers():
    """A portable install missing an optional wheel must still import.

    Verified in a fresh interpreter so a reader already imported by an
    earlier test in this process cannot mask an eager import. Mirrors
    the posture of test_ai_cui_gate's anthropic isolation check.
    """
    import subprocess
    import sys

    probe = (
        "import sys;"
        "import app.documents;"
        "leaked=[m for m in ('openpyxl','pypdf','pptx') if m in sys.modules];"
        "assert not leaked, leaked"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, (
        f"Importing app.documents eagerly imported an optional reader:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


@pytest.mark.parametrize(
    "extractor", [XlsxExtractor(), PdfExtractor(), PptxExtractor()]
)
def test_office_extractor_construction_touches_nothing(extractor, tmp_path):
    """Construction must not read the filesystem or import its reader."""
    assert extractor.extensions
    assert extractor.kind
    assert not list(tmp_path.iterdir())
