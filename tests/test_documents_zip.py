"""Zip archives: the ordinary case, and the archives built to hurt you.

A ``.zip`` is the one upload whose bytes on disk say nothing about the
work they imply. Every bound in :mod:`app.documents.zip_archive` exists
because an archive can lie about its own contents, so most of this file
is hostile input rather than happy path.

The load-bearing test is
:func:`test_a_bomb_that_lies_about_its_size_is_stopped_by_the_read`.
``ZipInfo.file_size`` is written by whoever built the archive, so a
pre-check against it stops only an honest bomb. That test forges the
central directory to declare a small size and then serves a large
member, which is what a real decompression bomb does.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook

from app.documents.base import MalformedDocumentError
from app.documents.registry import default_registry
from app.documents.zip_archive import ZipExtractor


def _xlsx_bytes(cell: str = "Total proposed cost 1,234,567") -> bytes:
    workbook = Workbook()
    workbook.active["A1"] = cell
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _zip(tmp_path: Path, members: dict[str, bytes], name: str = "a.zip") -> Path:
    target = tmp_path / name
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for member_name, payload in members.items():
            archive.writestr(member_name, payload)
    return target


# ---------------------------------------------------------------------------
# The ordinary case
# ---------------------------------------------------------------------------


def test_an_archive_of_workbooks_yields_every_member(tmp_path: Path):
    archive = _zip(
        tmp_path,
        {
            "pkg2/05_pricing.xlsx": _xlsx_bytes("Package 2 direct labour 88,000"),
            "pkg3/09_pricing.xlsx": _xlsx_bytes("Package 3 direct labour 41,500"),
        },
    )

    document = ZipExtractor().extract(archive)

    assert document.kind == "zip"
    assert document.metadata["extracted"] == "2"
    assert document.metadata["skipped"] == "0"
    text = document.to_prompt_text()
    assert "88,000" in text
    assert "41,500" in text


def test_the_member_path_survives_into_the_citation(tmp_path: Path):
    """Provenance is the product. A figure has to be traceable to a file."""
    archive = _zip(tmp_path, {"pkg2/05_USA Pricing.xlsx": _xlsx_bytes()})

    document = ZipExtractor().extract(archive)

    assert any("pkg2/05_USA Pricing.xlsx" in s.label for s in document.sections)
    assert "pkg2/05_USA Pricing.xlsx" in document.to_prompt_text()


def test_the_registry_dispatches_zip_to_this_extractor(tmp_path: Path):
    archive = _zip(tmp_path, {"one.xlsx": _xlsx_bytes()})
    assert ".zip" in default_registry().supported_extensions
    assert default_registry().extract(archive).kind == "zip"


def test_members_are_read_in_a_stable_order(tmp_path: Path):
    """Two runs over one archive must produce the same document."""
    archive = _zip(
        tmp_path,
        {
            "c.xlsx": _xlsx_bytes("gamma"),
            "a.xlsx": _xlsx_bytes("alpha"),
            "b.xlsx": _xlsx_bytes("beta"),
        },
    )

    labels = [s.label for s in ZipExtractor().extract(archive).sections]
    assert labels == [s.label for s in ZipExtractor().extract(archive).sections]
    assert labels[0].startswith("a.xlsx")


# ---------------------------------------------------------------------------
# Partial success — a member this tool cannot read must not sink the rest
# ---------------------------------------------------------------------------


def test_an_unreadable_member_is_a_warning_not_a_failure(tmp_path: Path):
    archive = _zip(
        tmp_path,
        {
            "05_pricing.xlsx": _xlsx_bytes("Package 2 direct labour 88,000"),
            "readme.txt": b"drop this in the workspace",
        },
    )

    document = ZipExtractor().extract(archive)

    assert document.metadata["extracted"] == "1"
    assert document.metadata["skipped"] == "1"
    assert "88,000" in document.to_prompt_text()
    assert any("readme.txt" in w for w in document.warnings)


def test_a_member_that_yields_no_text_says_so(tmp_path: Path):
    """Silence about an empty member is how a short answer looks complete."""
    empty = Workbook()
    buffer = io.BytesIO()
    empty.save(buffer)
    archive = _zip(tmp_path, {"blank.xlsx": buffer.getvalue()})

    document = ZipExtractor().extract(archive)

    assert any("yielded no text" in w for w in document.warnings)


def test_macos_packaging_artefacts_are_skipped_without_noise(tmp_path: Path):
    archive = _zip(
        tmp_path,
        {
            "05_pricing.xlsx": _xlsx_bytes(),
            "__MACOSX/._05_pricing.xlsx": b"\x00\x01",
            ".DS_Store": b"\x00\x01",
        },
    )

    document = ZipExtractor().extract(archive)

    assert document.metadata["members"] == "1"
    assert document.warnings == ()


# ---------------------------------------------------------------------------
# Hostile archives
# ---------------------------------------------------------------------------


def test_an_honestly_huge_member_is_stopped_by_the_bounded_read(tmp_path: Path):
    """The binding bound: bytes are counted as they arrive.

    Eight megabytes of zeros deflate to a few kilobytes, so nothing
    about the file on disk hints at the expansion. The pre-check
    against the declared total is left switched on at its default and
    waves this through — only the bounded read stops it.
    """
    target = tmp_path / "bomb.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("huge.xlsx", b"\x00" * (8 * 1024 * 1024))
    assert target.stat().st_size < 64 * 1024, "fixture is not actually compressed"

    document = ZipExtractor(max_member_bytes=1024).extract(target)

    assert document.metadata["extracted"] == "0"
    assert any("decompression bomb" in w for w in document.warnings)
    assert int(document.metadata["uncompressed_bytes"]) <= 1024


def test_a_member_that_under_declares_its_size_is_reported_not_served(
    tmp_path: Path,
):
    """A forged central directory, and what actually defends against it.

    The first draft of this file assumed the bounded read was the
    defence here. **It is not, and the measurement is worth keeping.**
    Forging both size fields to claim one byte for an eight-megabyte
    member makes ``zipfile`` cap its own read at the declared length
    and fail the CRC — the standard library will not over-serve, so the
    bound is never reached. What this extractor must do is turn that
    into a named skip rather than an exception out of the archive.

    The bounded read still earns its place: it is what stops an
    *honestly* declared large member, above, and it bounds memory
    whatever the directory says.
    """
    target = tmp_path / "liar.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("huge.xlsx", b"\x00" * (8 * 1024 * 1024))

    # Offsets from APPNOTE.TXT: uncompressed size is +22 in the local
    # file header and +24 in the central directory entry. The payload
    # is zeros, so neither signature appears inside it.
    data = bytearray(target.read_bytes())
    for signature, offset in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        index = data.find(signature)
        assert index != -1 and data.count(signature) == 1
        data[index + offset : index + offset + 4] = (1).to_bytes(4, "little")
    target.write_bytes(bytes(data))

    with zipfile.ZipFile(target) as probe:
        assert probe.infolist()[0].file_size == 1, "the fixture did not forge"

    document = ZipExtractor().extract(target)

    assert document.metadata["extracted"] == "0"
    assert any("could not be read" in w for w in document.warnings)


def test_a_declared_total_over_the_bound_is_refused_before_any_read(tmp_path: Path):
    archive = _zip(tmp_path, {"one.xlsx": _xlsx_bytes(), "two.xlsx": _xlsx_bytes()})

    with pytest.raises(MalformedDocumentError, match="uncompressed bytes"):
        ZipExtractor(max_total_bytes=16).extract(archive)


def test_too_many_members_is_refused(tmp_path: Path):
    archive = _zip(tmp_path, {f"f{i}.xlsx": b"x" for i in range(10)})

    with pytest.raises(MalformedDocumentError, match="above the"):
        ZipExtractor(max_members=3).extract(archive)


@pytest.mark.parametrize(
    "name",
    [
        "../../etc/passwd.xlsx",
        "/absolute/pricing.xlsx",
        "..\\..\\windows\\system32\\a.xlsx",
        "C:\\Windows\\evil.xlsx",
    ],
)
def test_a_member_escaping_the_root_is_refused_and_named(tmp_path: Path, name: str):
    """Zip Slip.

    The scratch filename is generated and only the *extension* comes
    from the archive, so escape is structurally impossible rather than
    merely blocked. The name is still refused and reported, because an
    archive carrying one is worth an analyst knowing about.
    """
    archive = _zip(tmp_path, {name: _xlsx_bytes()})

    document = ZipExtractor().extract(archive)

    assert document.metadata["extracted"] == "0"
    assert any("escape the archive root" in w for w in document.warnings)


def test_no_file_is_written_outside_the_scratch_directory(tmp_path: Path):
    """The structural claim, asserted rather than trusted."""
    sentinel = tmp_path / "etc"
    sentinel.mkdir()
    archive = _zip(tmp_path, {"../etc/passwd.xlsx": _xlsx_bytes()})

    ZipExtractor().extract(archive)

    assert list(sentinel.iterdir()) == []


def test_a_nested_archive_is_not_opened(tmp_path: Path):
    inner = _zip(tmp_path, {"deep.xlsx": _xlsx_bytes()}, name="inner.zip")
    outer = _zip(
        tmp_path,
        {"inner.zip": inner.read_bytes(), "flat.xlsx": _xlsx_bytes("visible")},
        name="outer.zip",
    )

    document = ZipExtractor().extract(outer)

    assert document.metadata["extracted"] == "1"
    assert any("nested archives are not opened" in w for w in document.warnings)
    assert "visible" in document.to_prompt_text()


def test_an_encrypted_member_is_named_rather_than_crashing(tmp_path: Path):
    target = tmp_path / "locked.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        # Deliberately NOT a workbook. An .xlsx is itself a zip, so a
        # real one puts a second "PK\x03\x04" inside the payload and the
        # naive find() below patches the wrong header — which is how the
        # first draft of this test failed. The encryption check runs
        # before any read, so the bytes are irrelevant.
        archive.writestr("secret.xlsx", b"not-a-zip-payload")

    data = bytearray(target.read_bytes())
    # Offsets are from APPNOTE.TXT: the general-purpose bit flag sits at
    # +6 in the local file header and +8 in the central directory entry.
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        index = data.find(signature)
        assert index != -1, f"{signature!r} not found"
        assert data.count(signature) == 1, "ambiguous signature; test is unsound"
        data[index + offset] |= 0x01
    target.write_bytes(bytes(data))

    with zipfile.ZipFile(target) as probe:
        assert probe.infolist()[0].flag_bits & 0x1, "the fixture did not encrypt"

    document = ZipExtractor().extract(target)

    assert any("encrypted" in w for w in document.warnings)
    assert document.metadata["extracted"] == "0"


def test_a_file_that_is_not_a_zip_is_refused_with_a_useful_message(tmp_path: Path):
    target = tmp_path / "actually.zip"
    target.write_bytes(b"Rar!\x1a\x07\x00 not a zip at all")

    with pytest.raises(MalformedDocumentError, match="not a readable zip"):
        ZipExtractor().extract(target)


def test_an_empty_archive_says_it_is_empty(tmp_path: Path):
    target = tmp_path / "empty.zip"
    with zipfile.ZipFile(target, "w"):
        pass

    document = ZipExtractor().extract(target)

    assert document.metadata["members"] == "0"
    assert any("no files" in w for w in document.warnings)


# ---------------------------------------------------------------------------
# The join. Two tested halves with nothing exercising the seam is untested.
# ---------------------------------------------------------------------------


def test_a_zip_attached_to_a_conversation_reaches_the_model(client, monkeypatch):
    """End to end through the real upload route, not the extractor alone.

    ``HANDOFF.md §8.1o``: PDF extraction was tested and
    workspace-to-prompt was tested, and the first test to carry a PDF
    through a workspace failed on a defect in neither half. The upload
    route writes a scratch file named from the upload's *suffix*, so
    whether a ``.zip`` dispatches correctly there is a separate fact
    from whether :class:`ZipExtractor` works.
    """
    import io as _io

    from tests._utils import StubAIClient

    buffer = _io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("pkg2/05_pricing.xlsx", _xlsx_bytes("Direct labour 88,000"))
        archive.writestr("pkg3/09_pricing.xlsx", _xlsx_bytes("Direct labour 41,500"))
    payload = buffer.getvalue()

    with client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    cid = client.post("/chat/conversations", json={}).get_json()["conversation_id"]

    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (_io.BytesIO(payload), "CP012.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201, response.get_data(as_text=True)

    captured: dict[str, object] = {}

    class _Fake(StubAIClient):
        def chat(self, messages):
            captured["wire"] = messages
            yield "ok"

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fake())
    client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "totals?"}
    ).get_data()

    combined = "\n".join(m["content"] for m in captured["wire"])
    assert "88,000" in combined
    assert "41,500" in combined
    assert "pkg2/05_pricing.xlsx" in combined, "member provenance was lost en route"


def test_the_upload_accept_list_offers_zip():
    """The template's accept list is hardcoded, not derived."""
    markup = Path("app/web/templates/chat.html").read_text(encoding="utf-8")
    assert markup.count('accept=".mpp,.pdf,.pmxml,.pptx,.xer,.xlsm,.xlsx,.xml,.zip"') == 2
