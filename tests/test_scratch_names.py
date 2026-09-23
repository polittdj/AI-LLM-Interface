"""A diagnostic names the file the analyst uploaded, not its scratch copy.

**Reported 2026-09-23.** From the operator's screen, verbatim apart from
the ellipsis:

    CP12 Support for Salary Based Rates.pdf: 6 page(s) of
    8588d2bc2c274094b2ae9db3a1362308.pdf carried no text layer and were
    read by OCR, mean confidence 0.82 …

The prefix is the zip member's name; the body is the name of the
scratch file the member was written to. Every upload path writes one —
a ``uuid4`` hex for chat attachments and zip members, an ``mkstemp``
name for workspace documents — and every extractor names the path it
was handed. In an archive of twenty members, a warning about a file
nobody has cannot even be matched to its document by elimination.

These tests exercise each of the three paths end to end, because the
fix lives in one place (``DocumentRegistry.extract``) and a caller that
forgot to pass the name would be the same defect again with nothing to
catch it.
"""

from __future__ import annotations

import io
import pathlib
import re
import zipfile

import pytest

from app.documents.base import DocumentSection, ExtractedDocument, MalformedDocumentError
from app.documents.registry import DocumentRegistry
from app.documents.zip_archive import ZipExtractor
from app.projects.store import ProjectStore

pypdf = pytest.importorskip("pypdf")

REAL_NAME = "CP12 Support for Salary Based Rates.pdf"
_UUID_NAME = re.compile(r"[0-9a-f]{32}\.(pdf|xlsx)")
_MKSTEMP_NAME = re.compile(r"\btmp[a-z0-9_]{6,}\.(pdf|xlsx)")


def _blank_pdf() -> bytes:
    """One page, no text layer — every PDF extractor path warns about it.

    Whether the OCR engine is installed or not, the warning names the
    file: "has no text layer, and OCR was NOT attempted" or "has no
    extractable text on any of its 1 page(s)". Either way the name is
    what is under test, not which branch wrote it.
    """
    writer = pypdf.PdfWriter()
    writer.add_blank_page(612, 792)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _text_pdf() -> bytes:
    """A PDF with a real text layer, so section text is not empty.

    Review found every scratch-named extraction in the first version of
    this file was a blank PDF with empty section text, which made the
    section-text half of ``_every_name_it_states`` vacuous: an extractor
    writing ``File: <scratch>`` into non-empty text passed every test.
    """
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.drawString(72, 720, "Direct labour 1,200 hours at 185.50")
    page.save()
    return buffer.getvalue()


def _workbook() -> bytes:
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    workbook.active.append(["Category", "Hours"])
    workbook.active.append(["Sr Engineer", 1200])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _assert_text_is_real(doc: ExtractedDocument) -> None:
    """The guard against the vacuous version of this file."""
    assert any(section.text.strip() for section in doc.sections), doc.sections


def _every_name_it_states(doc: ExtractedDocument) -> list[str]:
    """Every string the extraction hands on — section text included.

    ``ExtractedDocument.renamed`` deliberately does not rewrite section
    text, on the ground that no extractor writes its path there. That
    ground is asserted here rather than taken on trust: review found the
    docstring claiming a test that did not exist.
    """
    return [
        doc.source_name,
        *doc.warnings,
        *(s.label for s in doc.sections),
        *(s.text for s in doc.sections),
    ]


def _assert_no_scratch_name(texts: list[str]) -> None:
    for text in texts:
        assert not _UUID_NAME.search(text), text
        assert not _MKSTEMP_NAME.search(text), text


class TestAZipMember:
    def test_the_members_warning_names_the_member(self, tmp_path: pathlib.Path) -> None:
        archive = tmp_path / "Supporting Documents.zip"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr(f"Support/{REAL_NAME}", _blank_pdf())

        doc = ZipExtractor().extract(archive)
        _assert_no_scratch_name(_every_name_it_states(doc))
        inner = [w for w in doc.warnings if "text layer" in w or "extractable" in w]
        assert inner, doc.warnings
        assert all(f": {REAL_NAME} " in w for w in inner), inner

    def test_a_member_that_fails_names_the_member(self, tmp_path: pathlib.Path) -> None:
        archive = tmp_path / "bundle.zip"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("broken.pdf", b"this is not a pdf")

        doc = ZipExtractor().extract(archive)
        _assert_no_scratch_name(list(doc.warnings))
        assert any(w.startswith("broken.pdf: broken.pdf could not") for w in doc.warnings)


class TestSectionTextCarriesNoScratchName:
    """``renamed`` leaves section text alone; this is what makes that safe."""

    def test_zip_members_with_real_text(self, tmp_path: pathlib.Path) -> None:
        archive = tmp_path / "bundle.zip"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("rates.pdf", _text_pdf())
            out.writestr("BOE.xlsx", _workbook())
        doc = ZipExtractor().extract(archive)
        _assert_text_is_real(doc)
        _assert_no_scratch_name(_every_name_it_states(doc))

    def test_a_workspace_document_with_real_text(self, tmp_path: pathlib.Path) -> None:
        store = ProjectStore(root=tmp_path / "projects")
        project = store.create("Proposal")
        for name, payload in (("rates.pdf", _text_pdf()), ("BOE.xlsx", _workbook())):
            document = store.add_document(project.project_id, name, payload)
            assert document.text.strip()
            _assert_no_scratch_name([*document.warnings, document.text])

    def test_the_registry_with_real_text(self, tmp_path: pathlib.Path) -> None:
        for suffix, payload in ((".pdf", _text_pdf()), (".xlsx", _workbook())):
            scratch = tmp_path / f"0123456789abcdef0123456789abcdef{suffix}"
            scratch.write_bytes(payload)
            doc = DocumentRegistry().extract(scratch, display_name=f"real{suffix}")
            _assert_text_is_real(doc)
            _assert_no_scratch_name(_every_name_it_states(doc))


class TestAChatAttachment:
    def test_the_attachments_warnings_name_the_upload(self, client) -> None:
        cid = client.post("/chat/conversations").get_json()["conversation_id"]
        response = client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(_blank_pdf()), REAL_NAME)},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201
        warnings = response.get_json()["warnings"]
        assert warnings
        _assert_no_scratch_name(warnings)
        assert any(REAL_NAME in w for w in warnings)

    @pytest.mark.parametrize("name", [".", "/"])
    def test_a_name_with_no_basename_still_hides_the_scratch_file(
        self, client, name: str
    ) -> None:
        """Found by review: "." and "/" are truthy but have no basename."""
        cid = client.post("/chat/conversations").get_json()["conversation_id"]
        response = client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(b"payload"), name)},
            content_type="multipart/form-data",
        )
        assert response.status_code == 415
        message = response.get_json()["message"]
        assert not re.search(r"[0-9a-f]{32}", message), message
        assert "'upload'" in message

    def test_a_failed_upload_names_the_upload(self, client) -> None:
        cid = client.post("/chat/conversations").get_json()["conversation_id"]
        response = client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(b"this is not a pdf"), REAL_NAME)},
            content_type="multipart/form-data",
        )
        assert response.status_code == 422
        message = response.get_json()["message"]
        _assert_no_scratch_name([message])
        assert message.startswith(REAL_NAME)


class TestAWorkspaceDocument:
    def test_the_stored_warnings_name_the_document(self, tmp_path: pathlib.Path) -> None:
        store = ProjectStore(root=tmp_path / "projects")
        project = store.create("Proposal")
        document = store.add_document(project.project_id, REAL_NAME, _blank_pdf())
        assert document.warnings
        _assert_no_scratch_name([*document.warnings, document.text])
        assert any(REAL_NAME in w for w in document.warnings)

    def test_a_failed_upload_is_a_422_naming_the_document(
        self, client, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Found by review: a corrupt workspace upload was a bare 500.

        The route caught ``UnsupportedDocumentError`` and ``ValueError``;
        ``MalformedDocumentError`` is neither, so the renamed message —
        the whole point of the fix above — never reached the analyst.
        """
        monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "projects"))
        created = client.post("/projects", json={"name": "Proposal"})
        project_id = created.get_json()["project_id"]
        response = client.post(
            f"/projects/{project_id}/documents",
            data={"file": (io.BytesIO(b"this is not a pdf"), REAL_NAME)},
            content_type="multipart/form-data",
        )
        assert response.status_code == 422
        body = response.get_json()
        assert body["error"] == "extraction_failed"
        assert body["message"].startswith(REAL_NAME)
        _assert_no_scratch_name([body["message"]])


class TestTheRegistryContract:
    def test_the_source_name_is_the_display_name(self, tmp_path: pathlib.Path) -> None:
        scratch = tmp_path / "0123456789abcdef0123456789abcdef.pdf"
        scratch.write_bytes(_blank_pdf())
        doc = DocumentRegistry().extract(scratch, display_name=REAL_NAME)
        assert doc.source_name == REAL_NAME
        _assert_no_scratch_name(_every_name_it_states(doc))

    @pytest.mark.parametrize("path", ["/", "", "."])
    def test_an_empty_scratch_name_does_not_garble_the_message(self, path: str) -> None:
        """Found by review: ``"x".replace("", name)`` threads name between every character."""
        from app.documents.base import UnsupportedDocumentError

        with pytest.raises(UnsupportedDocumentError) as caught:
            DocumentRegistry().extract(path, display_name=REAL_NAME)
        assert REAL_NAME not in str(caught.value)

    def test_without_a_display_name_nothing_changes(self, tmp_path: pathlib.Path) -> None:
        """A caller extracting a real file by its real path is not a scratch copy."""
        path = tmp_path / REAL_NAME
        path.write_bytes(_blank_pdf())
        assert DocumentRegistry().extract(path).source_name == REAL_NAME

    def test_a_renamed_failure_keeps_its_type_and_its_originating_cause(
        self, tmp_path: pathlib.Path
    ) -> None:
        """``MalformedDocumentError`` promises the parser's error as ``__cause__``."""
        scratch = tmp_path / "0123456789abcdef0123456789abcdef.pdf"
        scratch.write_bytes(b"this is not a pdf")
        with pytest.raises(MalformedDocumentError) as caught:
            DocumentRegistry().extract(scratch, display_name=REAL_NAME)
        assert str(caught.value).startswith(REAL_NAME)
        assert caught.value.__cause__ is not None
        assert not isinstance(caught.value.__cause__, MalformedDocumentError)

    def test_section_text_is_the_documents_own_and_is_not_rewritten(self) -> None:
        scratch = "0123456789abcdef0123456789abcdef.pdf"
        doc = ExtractedDocument(
            source_name=scratch,
            kind="pdf",
            sections=(DocumentSection(label=f"{scratch} p1", text=f"quoted {scratch}"),),
            warnings=(f"{scratch} is odd",),
        )
        renamed = doc.renamed(scratch, REAL_NAME)
        assert renamed.sections[0].text == f"quoted {scratch}"
        assert renamed.sections[0].label == f"{REAL_NAME} p1"
        assert renamed.warnings == (f"{REAL_NAME} is odd",)
        assert renamed.source_name == REAL_NAME
