"""Exporting a conversation, and what the document is allowed to claim.

An export leaves this tool. It goes to a government customer, a claim
file, or a colleague who was not in the room, and it is read by someone
who cannot ask the model a follow-up question. So it is held to a
stricter standard than the screen it came from, and the standard is one
sentence: **the document must not imply the model saw more than it
saw.**

The load-bearing tests are the ones asserting an *empty* attachment is
named in all three formats. A scanned PDF that OCR could not read
parses perfectly and yields nothing — an export that listed it beside a
conclusion, with no indication it was empty, would be a false
provenance claim in a tool sold on auditability. That is the same
defect `HANDOFF.md §6.5` records for the "figures are computed by the
engine" copy, in a new place.

The PDF assertions read the rendered file back through this tool's own
:class:`~app.documents.pdf.PdfExtractor` rather than searching the
bytes: PDF compresses its content streams, so a substring search over
the raw file passes and fails for reasons unrelated to what the
document says. The first draft of this file did exactly that and its
PDF assertion was meaningless.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from flask.testing import FlaskClient
from openpyxl import Workbook, load_workbook

from app.documents.pdf import PdfExtractor
from app.export import SUPPORTED_FORMATS, render_export
from app.export.base import (
    ConversationExport,
    ExportAttachment,
    ExportError,
    ExporterUnavailableError,
    ExportTurn,
)
from app.export.registry import exporter_for

_EMPTY = ExportAttachment(
    filename="scan.pdf",
    kind="pdf",
    byte_size=999,
    sha256="b" * 64,
    section_count=0,
    is_empty=True,
    warnings=("no text layer on 6 page(s); OCR is not installed",),
)
_FULL = ExportAttachment(
    filename="05_pricing.xlsx",
    kind="xlsx",
    byte_size=12345,
    sha256="a" * 64,
    section_count=3,
    is_empty=False,
)


def _export() -> ConversationExport:
    return ConversationExport(
        title="CP012 descope review",
        conversation_id="abc123",
        exported_at="2026-09-22T11:45:00+00:00",
        classification="cui",
        backend="nasa-fast-luna / claude-opus-5-thinking-itar",
        turns=(
            ExportTurn("user", "What is the total proposed cost?", "t1"),
            ExportTurn(
                "assistant",
                "Package 2 direct labour is 88,000.\n\nPackage 3 is 41,500.",
                "t2",
            ),
        ),
        attachments=(_FULL, _EMPTY),
        project="CP012 (CUI)",
        notes=("scan.pdf: no text layer on 6 page(s)",),
    )


def _readable_text(fmt: str, payload: bytes, tmp_path: Path) -> str:
    """Whatever a reader would actually see, per format."""
    if fmt == "pdf":
        target = tmp_path / "out.pdf"
        target.write_bytes(payload)
        return PdfExtractor().extract(target).to_prompt_text()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return "".join(
            archive.read(name).decode("utf-8", errors="replace")
            for name in archive.namelist()
            if name.endswith(".xml")
        )


# ---------------------------------------------------------------------------
# The contract, asserted identically across all three formats
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_every_format_renders_an_openable_file(fmt: str):
    payload, media_type = render_export(fmt, _export())
    assert len(payload) > 500
    assert media_type
    if fmt == "pdf":
        assert payload.startswith(b"%PDF")
    else:
        assert zipfile.is_zipfile(io.BytesIO(payload))


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_an_attachment_that_yielded_nothing_is_named_as_such(
    fmt: str, tmp_path: Path
):
    """**The one that matters.**

    Listing an empty document beside a conclusion, with no indication
    it was empty, tells the reader it informed the answer. It did not.
    """
    text = _readable_text(fmt, render_export(fmt, _export())[0], tmp_path)

    assert "scan.pdf" in text, "an in-scope document was omitted entirely"
    assert "NO" in text and "EXTRACTED" in text or "nothing extracted" in text, (
        "the empty extraction was listed without saying it was empty"
    )


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_every_format_names_the_backend_that_answered(fmt: str, tmp_path: Path):
    """A remote gateway, a local model and a refusal read identically
    in a bare transcript. Which one produced the text is provenance."""
    text = _readable_text(fmt, render_export(fmt, _export())[0], tmp_path)
    assert "nasa-fast-luna" in text
    assert "claude-opus-5-thinking-itar" in text


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_every_format_carries_the_classification_and_disclaims_it(
    fmt: str, tmp_path: Path
):
    """The tool records its own marking and says that is what it is.

    No primary source for CUI banner-marking format is cited in
    `cui-compliance-constraints`, so the export must not present itself
    as an authoritative designation. Claiming one would be inventing a
    standard.
    """
    text = _readable_text(fmt, render_export(fmt, _export())[0], tmp_path)
    assert "CUI" in text
    assert "own" in text and "marking" in text


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_the_answer_survives_into_the_document(fmt: str, tmp_path: Path):
    text = _readable_text(fmt, render_export(fmt, _export())[0], tmp_path)
    assert "88,000" in text
    assert "41,500" in text


def test_the_three_formats_agree_about_the_same_conversation(tmp_path: Path):
    """§8.1o: assert the agreement between surfaces, not each in isolation.

    Three renderers reading one payload will drift the moment one of
    them starts deriving a value instead of reading it.
    """
    texts = {
        fmt: _readable_text(fmt, render_export(fmt, _export())[0], tmp_path)
        for fmt in SUPPORTED_FORMATS
    }
    for needle in ("abc123", "nasa-fast-luna", "scan.pdf", "CP012"):
        present = {fmt: needle in text for fmt, text in texts.items()}
        assert all(present.values()), f"{needle!r} disagrees across formats: {present}"


# ---------------------------------------------------------------------------
# Format selection fails closed
# ---------------------------------------------------------------------------


def test_an_unknown_format_is_refused_rather_than_guessed():
    """An analyst who typed 'doc' and silently received a PDF has the
    wrong artifact for their claim file."""
    with pytest.raises(ExportError, match="No exporter"):
        exporter_for("doc")


def test_a_missing_renderer_dependency_names_the_package(monkeypatch):
    """A portable runtime may not carry python-docx. The failure has to
    say which package and how to install it, not raise ImportError from
    inside a third-party call stack."""
    import builtins

    real_import = builtins.__import__

    def _no_docx(name, *args, **kwargs):
        if name == "docx" or name.startswith("docx."):
            raise ImportError("No module named 'docx'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_docx)

    with pytest.raises(ExporterUnavailableError, match="python-docx"):
        exporter_for("docx").render(_export())


# ---------------------------------------------------------------------------
# Through the route — the join, not the renderer alone
# ---------------------------------------------------------------------------


def _conversation_with_a_turn(client: FlaskClient, monkeypatch) -> str:
    from tests._utils import StubAIClient

    with client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]

    class _Fake(StubAIClient):
        def chat(self, messages):
            yield "Package 2 direct labour is 88,000."

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fake())
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "totals?"})
    return cid


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_the_route_streams_a_download(client, monkeypatch, fmt: str):
    cid = _conversation_with_a_turn(client, monkeypatch)

    response = client.get(f"/chat/conversations/{cid}/export/{fmt}")

    assert response.status_code == 200
    assert "attachment;" in response.headers["Content-Disposition"]
    assert f".{fmt}" in response.headers["Content-Disposition"]
    assert response.headers["Cache-Control"] == "no-store"
    assert len(response.get_data()) > 500


def test_an_exported_workbook_lists_the_attached_documents(
    client, monkeypatch, tmp_path: Path
):
    """End to end: a real upload, exported, read back with openpyxl."""
    workbook = Workbook()
    workbook.active["A1"] = "Direct labour 88,000"
    buffer = io.BytesIO()
    workbook.save(buffer)

    with client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]
    assert (
        client.post(
            f"/chat/conversations/{cid}/attachments",
            data={"file": (io.BytesIO(buffer.getvalue()), "05_pricing.xlsx")},
            content_type="multipart/form-data",
        ).status_code
        == 201
    )

    from tests._utils import StubAIClient

    class _Fake(StubAIClient):
        def chat(self, messages):
            yield "Package 2 direct labour is 88,000."

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fake())
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "totals?"})

    response = client.get(f"/chat/conversations/{cid}/export/xlsx")
    sheets = load_workbook(io.BytesIO(response.get_data()))

    assert {"Provenance", "Documents", "Conversation"} <= set(sheets.sheetnames)
    listed = [row[0] for row in sheets["Documents"].iter_rows(min_row=2, values_only=True)]
    assert "05_pricing.xlsx" in listed


def test_exporting_an_empty_conversation_is_refused_with_a_reason(client):
    with client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]

    response = client.get(f"/chat/conversations/{cid}/export/docx")

    assert response.status_code == 409
    assert "nothing to export" in response.get_json()["message"]


def test_an_unknown_format_on_the_route_is_a_400(client, monkeypatch):
    cid = _conversation_with_a_turn(client, monkeypatch)
    response = client.get(f"/chat/conversations/{cid}/export/rtf")
    assert response.status_code == 400
    assert "Supported" in response.get_json()["message"]


def test_another_sessions_conversation_cannot_be_exported(client, monkeypatch):
    """The export route must not become the one place a guessed id works."""
    cid = _conversation_with_a_turn(client, monkeypatch)
    with client.session_transaction() as flask_session:
        flask_session.clear()
        flask_session["classification"] = "unclassified"

    response = client.get(f"/chat/conversations/{cid}/export/docx")

    assert response.status_code == 404
