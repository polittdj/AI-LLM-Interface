"""The OCR warning says which engine read the page, when it matters.

**Reported 2026-09-23:** *"6 page(s) of … carried no text layer and
were read by OCR, mean confidence 0.82"*. ``HANDOFF.md §8.1u`` measured
the operator's six-page rate schedule at 0.82 under
``rapidocr-onnxruntime`` 1.2.3 and 0.92 under 1.4.4, with 87 lines read
against 100. 1.2.3 is what ``requirements.txt`` resolves to on Python
3.13, because every later release caps ``Requires-Python`` below it.

So the figure on the analyst's screen was the fingerprint of the older
engine, and nothing on the screen said so, or that a different Python
would read thirteen more lines. The note is stated only when it is true:
an unknown, unparseable or current release says nothing, because a
guessed diagnosis is the defect ``§8.1u`` removed from the
missing-engine path.
"""

from __future__ import annotations

import io
import pathlib
import types

import pytest

from app.documents.ocr import CURRENT_ENGINE_LINE, OcrResult, older_engine_note
from app.documents.pdf import PdfExtractor

pypdf = pytest.importorskip("pypdf")


class TestTheNote:
    def test_on_python_3_13_it_states_the_python_constraint(self) -> None:
        note = older_engine_note("1.2.3", (3, 13))
        assert note is not None
        assert "rapidocr-onnxruntime 1.2.3" in note
        assert "Python 3.13" in note
        assert "Python 3.12" in note

    def test_on_an_older_python_it_names_the_upgrade_instead(self) -> None:
        """Python 3.12 can install the current line, so the Python is not the cause."""
        note = older_engine_note("1.2.3", (3, 12))
        assert note is not None
        assert "pip install --upgrade rapidocr-onnxruntime" in note
        assert "requires Python" not in note

    def test_it_prescribes_no_change_of_python(self) -> None:
        """Found by review: a relaunch reuses the environment, and pyproject says >=3.13."""
        note = older_engine_note("1.2.3", (3, 13)) or ""
        assert "would" not in note and "Running this tool" not in note

    @pytest.mark.parametrize("version", ["1.3.0", "1.3.24", "1.4.4", "2.0.0"])
    def test_a_current_release_says_nothing(self, version: str) -> None:
        assert older_engine_note(version, (3, 12)) is None
        assert older_engine_note(version, (3, 13)) is None

    @pytest.mark.parametrize("version", [None, "", "1", "one.two", "1.x"])
    def test_an_unknown_release_is_not_guessed_at(self, version: str | None) -> None:
        assert older_engine_note(version, (3, 13)) is None

    def test_the_boundary_is_the_first_release_with_ppocrv4_models(self) -> None:
        """1.2.13 ships PP-OCRv3, 1.3.0 PP-OCRv4 — read from the wheels.

        Not the first Python-capped release, which is 1.2.4; review
        caught this test's first name saying otherwise.
        """
        assert CURRENT_ENGINE_LINE == (1, 3)
        assert older_engine_note("1.2.13", (3, 13)) is not None
        assert older_engine_note("1.3.0", (3, 13)) is None

    def test_it_never_quotes_a_confidence_figure(self) -> None:
        """0.82 and 0.92 were measured on one document, not promised for all."""
        note = older_engine_note("1.2.3", (3, 13)) or ""
        assert "0.8" not in note and "0.9" not in note


def _blank_pdf(path: pathlib.Path) -> pathlib.Path:
    writer = pypdf.PdfWriter()
    writer.add_blank_page(612, 792)
    buffer = io.BytesIO()
    writer.write(buffer)
    path.write_bytes(buffer.getvalue())
    return path


@pytest.fixture
def read_by_older_engine(monkeypatch: pytest.MonkeyPatch):
    """A page OCR reads, by release 1.2.3, on Python 3.13.

    The recogniser is replaced, not exercised: what is under test is the
    warning's account of the engine, and CI's own Python decides which
    real release is installed.
    """
    import app.documents.ocr as ocr_module
    import app.documents.pdf as pdf_module

    monkeypatch.setattr(ocr_module, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr_module, "engine_version", lambda: "1.2.3")
    monkeypatch.setattr(
        PdfExtractor,
        "_try_ocr",
        lambda self, path, index: OcrResult(text="RATE 73.90", line_count=1, confidence=0.82),
    )
    monkeypatch.setattr(
        pdf_module, "sys", types.SimpleNamespace(version_info=(3, 13, 0, "final", 0))
    )


class TestThePdfWarning:
    def test_the_ocr_warning_carries_the_note(
        self, tmp_path: pathlib.Path, read_by_older_engine
    ) -> None:
        doc = PdfExtractor(recover_tables=False).extract(_blank_pdf(tmp_path / "s.pdf"))
        warning = next(w for w in doc.warnings if "read by OCR" in w)
        assert "mean confidence 0.82" in warning
        assert "rapidocr-onnxruntime 1.2.3" in warning
        assert "Python 3.12" in warning

    def test_the_release_is_recorded_in_metadata(
        self, tmp_path: pathlib.Path, read_by_older_engine
    ) -> None:
        doc = PdfExtractor(recover_tables=False).extract(_blank_pdf(tmp_path / "s.pdf"))
        assert doc.metadata["ocr_engine_version"] == "1.2.3"

    def test_a_current_release_leaves_the_warning_as_it_was(
        self,
        tmp_path: pathlib.Path,
        read_by_older_engine,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import app.documents.ocr as ocr_module

        monkeypatch.setattr(ocr_module, "engine_version", lambda: "1.4.4")
        doc = PdfExtractor(recover_tables=False).extract(_blank_pdf(tmp_path / "s.pdf"))
        warning = next(w for w in doc.warnings if "read by OCR" in w)
        assert "rapidocr-onnxruntime" not in warning
        assert warning.endswith("against the original.")

    def test_a_pdf_with_a_text_layer_mentions_no_engine(
        self, tmp_path: pathlib.Path, read_by_older_engine
    ) -> None:
        """No page was OCR'd, so which engine is installed is not the analyst's concern."""
        from reportlab.pdfgen import canvas

        path = tmp_path / "text.pdf"
        page = canvas.Canvas(str(path))
        page.drawString(72, 720, "Direct labour 1,200 hours")
        page.save()
        doc = PdfExtractor(recover_tables=False).extract(path)
        assert not any("rapidocr" in w for w in doc.warnings)
