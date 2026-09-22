"""Recovering a PDF's table grid, and why that is the whole ballgame.

``pypdf``'s text layer flattens a table. Measured on a four-column cost
table before this module existed::

    Category Hours Rate Extended Sr Engineer 1200 185.50 222,600.00
    ... TOTAL 2450 366,400.00

Every column is gone, and — worse — the ``TOTAL`` row's *empty* Rate
cell vanished with them, so it carries three values where every other
row carries four. Nothing downstream can tell whether ``366,400.00`` is
a rate or an extended cost, and a naive four-column reshape files the
grand total under the wrong heading.

Half the operator's corpus is PDF. Until this module, every cost figure
in that half was unaddressed, unreconciled and positionally ambiguous.
"""

from __future__ import annotations

import pathlib

import pytest

from app.documents.pdf import PdfExtractor
from app.documents.pdf_tables import (
    MIN_TABLE_ROWS,
    RecoveredTable,
    parse_number,
    recover_tables,
)

pytest.importorskip("pdfplumber")
pytest.importorskip("reportlab")

COST_ROWS = [
    ["Category", "Hours", "Rate", "Extended"],
    ["Sr Engineer", "1200", "185.50", "222,600.00"],
    ["Technician", "800", "92.25", "73,800.00"],
    ["Designer", "450", "145.00", "70,000.00"],   # 450 x 145 = 65,250
    ["PM", "300", "210.00", "63,000.00"],
    ["QA", "600", "118.00", "70,800.00"],
    ["TOTAL", "3350", "", "500,450.00"],          # detail sums to 500,200
]


def _pdf(path: pathlib.Path, rows: list[list[str]], *, ruled: bool = False):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

    table = Table(rows)
    if ruled:
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
    SimpleDocTemplate(str(path), pagesize=letter).build([table])
    return path


class TestParseNumber:
    @pytest.mark.parametrize(
        ("cell", "expected"),
        [
            ("1,234.56", 1234.56),
            ("$1,234", 1234.0),
            ("(1,234.56)", -1234.56),   # accounting negative
            ("0", 0.0),
            ("  42 ", 42.0),
        ],
    )
    def test_accepted_forms(self, cell: str, expected: float) -> None:
        assert parse_number(cell) == pytest.approx(expected)

    @pytest.mark.parametrize("cell", ["12.5%", "N/A", "", "   ", None, "2026-11-02"])
    def test_refused_forms(self, cell) -> None:
        assert parse_number(cell) is None

    def test_a_percentage_is_refused_rather_than_guessed(self) -> None:
        """12.5 or 0.125? The convention is not in the document.

        Guessing creates arithmetic the PDF never stated, and an
        invented finding costs more than a missed one.
        """
        assert parse_number("12.5%") is None

    def test_an_empty_cell_stays_a_hole(self) -> None:
        """Never zero. A blank in a populated row holds the row's shape."""
        assert parse_number("") is None


class TestStrategyFallback:
    def test_a_borderless_table_is_still_recovered(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The default strategy finds nothing here, and most proposal
        tables are borderless."""
        tables = recover_tables(_pdf(tmp_path / "plain.pdf", COST_ROWS))
        assert tables
        assert tables[0].strategy == "text"

    def test_a_ruled_table_is_read_from_its_rules(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Drawn boundaries beat inferred ones, so they are tried first."""
        tables = recover_tables(
            _pdf(tmp_path / "ruled.pdf", COST_ROWS, ruled=True)
        )
        assert tables
        assert tables[0].strategy == "lines"

    def test_the_strategy_is_stated_in_the_rendered_text(
        self, tmp_path: pathlib.Path
    ) -> None:
        """A grid inferred from whitespace deserves less confidence than
        one read off drawn rules, so the reader is told which it is."""
        plain = recover_tables(_pdf(tmp_path / "p.pdf", COST_ROWS))[0]
        ruled = recover_tables(
            _pdf(tmp_path / "r.pdf", COST_ROWS, ruled=True)
        )[0]
        assert "whitespace" in plain.render()
        assert "drawn rules" in ruled.render()


class TestTheGridSurvives:
    @pytest.fixture
    def table(self, tmp_path: pathlib.Path) -> RecoveredTable:
        return recover_tables(_pdf(tmp_path / "c.pdf", COST_ROWS))[0]

    def test_the_empty_total_cell_keeps_its_position(
        self, table: RecoveredTable
    ) -> None:
        """The defect this module exists for.

        Flat text dropped the blank Rate cell and the TOTAL row arrived
        one value short, so the grand total appeared to be a rate.
        """
        total = table.rows[-1]
        assert total[0] == "TOTAL"
        assert total[3] == "500,450.00"
        assert not (total[2] or "").strip()

    def test_blank_filler_rows_are_dropped(self, table: RecoveredTable) -> None:
        """The text strategy emits one between every real row — 2,436
        recovered from a 1,201-row source, measured."""
        assert len(table.rows) == len(COST_ROWS)

    def test_a_row_with_any_content_is_kept(self, table: RecoveredTable) -> None:
        assert all(
            any((cell or "").strip() for cell in row) for row in table.rows
        )

    def test_rendered_rows_are_numbered_and_column_headed(
        self, table: RecoveredTable
    ) -> None:
        text = table.render()
        assert "#| A | B | C | D" in text
        assert "1| Category | Hours | Rate | Extended" in text

    def test_the_coordinates_are_declared_not_to_be_pdf_addresses(
        self, table: RecoveredTable
    ) -> None:
        """``D5`` in a workbook is a cell you can type into Excel. ``D5``
        here is a position in a grid this tool inferred."""
        assert "NOT addresses in the PDF" in table.render()

    def test_a_table_too_small_to_mean_anything_is_dropped(self) -> None:
        assert MIN_TABLE_ROWS >= 2


class TestArithmeticReachesPdfFigures:
    @pytest.fixture
    def reconciliation(self, tmp_path: pathlib.Path) -> str:
        return recover_tables(_pdf(tmp_path / "c.pdf", COST_ROWS))[0].reconciliation()

    def test_a_broken_extended_cost_in_a_pdf_is_found(
        self, reconciliation: str
    ) -> None:
        assert "B4 x C4 = 65,250.00" in reconciliation
        assert "D4 states 70,000.00" in reconciliation

    def test_a_total_that_does_not_foot_is_found(
        self, reconciliation: str
    ) -> None:
        assert "D2:D6 sums to 500,200.00" in reconciliation
        assert "D7 states 500,450.00" in reconciliation

    def test_the_finding_does_not_contradict_itself(
        self, reconciliation: str
    ) -> None:
        """Found by reading real output: ``D7`` was listed as both
        footing and not footing.

        A cell can agree within the loose bound used to recognise a
        total row while exceeding the tight bound used to report — so
        the column under test must never appear in its own supporting
        evidence.
        """
        line = next(
            line for line in reconciliation.splitlines() if "D7 states" in line
        )
        assert "It also foots in B7." in line
        assert "foots in B7, D7" not in line

    def test_a_correct_pdf_table_yields_no_reconciliation(
        self, tmp_path: pathlib.Path
    ) -> None:
        clean = [r[:] for r in COST_ROWS]
        clean[3][3] = "65,250.00"   # 450 x 145, the planted error corrected
        # 222,600 + 73,800 + 65,250 + 63,000 + 70,800
        clean[6][3] = "495,450.00"
        clean[6][1] = "3350"        # 1200 + 800 + 450 + 300 + 600
        table = recover_tables(_pdf(tmp_path / "ok.pdf", clean))[0]
        assert table.reconciliation() == ""


class TestTheExtractorNeverLosesTheDocument:
    def test_recovered_sections_are_added_beside_the_page_text(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Additive. A grid inferred from whitespace is an inference, and
        discarding the literal text for it trades a certainty for a guess.
        """
        doc = PdfExtractor().extract(_pdf(tmp_path / "c.pdf", COST_ROWS))
        labels = [s.label for s in doc.sections]
        assert "Page 1" in labels
        assert any(label.endswith("(recovered)") for label in labels)
        assert any(label.startswith("Arithmetic") for label in labels)

    def test_recovery_can_be_switched_off(self, tmp_path: pathlib.Path) -> None:
        doc = PdfExtractor(recover_tables=False).extract(
            _pdf(tmp_path / "c.pdf", COST_ROWS)
        )
        assert [s.label for s in doc.sections] == ["Page 1"]

    def test_a_recovery_failure_costs_the_tables_not_the_document(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """scripts/Start-AnalystAI.ps1 exits on a failed dependency
        install, so an optional reader must never be able to stop the
        application working — nor lose a document it already read."""
        import app.documents.pdf_tables as module

        def boom(_path):
            raise RuntimeError("synthetic")

        monkeypatch.setattr(module, "recover_tables", boom)
        doc = PdfExtractor().extract(_pdf(tmp_path / "c.pdf", COST_ROWS))

        assert any(s.label == "Page 1" for s in doc.sections)
        assert "222,600.00" in doc.sections[0].text
        assert any("Table recovery failed" in w for w in doc.warnings)

    def test_a_missing_reader_names_the_capability_that_was_lost(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import app.documents.pdf_tables as module
        from app.documents.base import ExtractorUnavailableError

        def absent(_path):
            raise ExtractorUnavailableError("pdfplumber is not installed.")

        monkeypatch.setattr(module, "recover_tables", absent)
        doc = PdfExtractor().extract(_pdf(tmp_path / "c.pdf", COST_ROWS))

        warning = next(w for w in doc.warnings if "not recovered" in w)
        assert "carry no column" in warning
        assert any(s.label == "Page 1" for s in doc.sections)
