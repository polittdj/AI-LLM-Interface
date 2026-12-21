"""Tests for the persistent project workspace.

Ordinary CRUD is covered, but the assertions that matter are the ones
about what reaches the disk. This is the only surface in the tool that
persists across sessions, so the invariants keeping it compliant are not
incidental behaviour — they are the reason it is allowed to exist.
"""

from __future__ import annotations

import io
import pathlib
import zipfile

import pytest
from openpyxl import Workbook

from app.documents.base import DocumentSection
from app.knowledge.corpus import chunk_plain_text
from app.projects.store import ProjectStore, _name_the_member, project_root


def _xlsx_bytes(cell_text: str = "float consumed on task 1200") -> bytes:
    """A real workbook, so extraction is exercised rather than mocked."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Schedule"
    sheet["A1"] = cell_text
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture()
def store(tmp_path: pathlib.Path) -> ProjectStore:
    return ProjectStore(root=tmp_path / "projects")


# ---------------------------------------------------------------------------
# The invariants that make persistence permissible
# ---------------------------------------------------------------------------


def test_original_bytes_are_never_written_to_the_workspace(
    store: ProjectStore,
) -> None:
    """The store keeps extracted text, never the source file.

    Retaining the original buys nothing — the model consumes text — and
    creates a CUI file that outlives the operation. ``app/chat`` holds
    the same invariant; this asserts it for the surface that persists.
    """
    payload = _xlsx_bytes("UNIQUE-CANARY-STRING-9f3a")
    project = store.create("Claim 14 supporting material")
    store.add_document(project.project_id, "evidence.xlsx", payload)

    for path in store.root.rglob("*"):
        if path.is_file():
            assert payload not in path.read_bytes(), (
                f"the original upload survived at {path}"
            )


def test_a_failed_extraction_leaves_no_temporary_file(
    store: ProjectStore, tmp_path: pathlib.Path
) -> None:
    """The bytes hit a temp file only so an extractor can read a path.

    If extraction raises, that file must still go — otherwise a failure
    is what strands a CUI document on disk.
    """
    import tempfile

    project = store.create("Failure path")
    before = set(pathlib.Path(tempfile.gettempdir()).glob("*"))

    with pytest.raises(Exception):  # noqa: B017 - registry's own refusal type
        store.add_document(project.project_id, "nonsense.wat", b"not a document")

    after = set(pathlib.Path(tempfile.gettempdir()).glob("*"))
    assert after <= before, f"temporary files left behind: {after - before}"


def test_persistence_is_opt_in_and_never_defaults_to_a_synced_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unset ``PROJECT_ROOT`` must not resolve somewhere durable.

    On the target workstation the home directory is commonly redirected
    into OneDrive, so a home-directory default would silently sync CUI —
    the exact failure ``cui-compliance-constraints §2c`` names. The
    default is the system temporary directory; real persistence requires
    the operator to choose a location they have cleared.
    """
    import tempfile

    monkeypatch.delenv("PROJECT_ROOT", raising=False)
    resolved = project_root()
    assert resolved.is_relative_to(pathlib.Path(tempfile.gettempdir()))
    assert resolved != pathlib.Path.home()
    assert not str(resolved).lower().count("onedrive")


def test_project_root_is_read_at_call_time(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A value frozen at import defeats an operator who sets it later."""
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "chosen"))
    assert project_root() == tmp_path / "chosen"
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "moved"))
    assert project_root() == tmp_path / "moved"


@pytest.mark.parametrize(
    "bad_id",
    ["../escape", "..", "a/b", "short", "", "G" * 32, "0" * 31],
)
def test_identifiers_cannot_traverse_the_workspace(
    store: ProjectStore, bad_id: str
) -> None:
    with pytest.raises(ValueError):
        store.get_document(bad_id, "0" * 32)


def test_classification_defaults_to_the_restrictive_value(
    store: ProjectStore,
) -> None:
    """A mis-click must not route controlled material to a gateway."""
    assert store.create("Unspecified").classification == "cui"


@pytest.mark.parametrize("value", ["secret", "", "CUI ", "top-secret"])
def test_classification_is_validated(store: ProjectStore, value: str) -> None:
    if value.strip().lower() in ("cui",):
        assert store.create("ok", value).classification == "cui"
        return
    with pytest.raises(ValueError):
        store.create("Rejected", value)


# ---------------------------------------------------------------------------
# Ordinary behaviour
# ---------------------------------------------------------------------------


def test_create_list_get_and_delete(store: ProjectStore) -> None:
    first = store.create("Claim 14", "cui")
    second = store.create("Baseline review", "unclassified")

    assert {p.project_id for p in store.list()} == {
        first.project_id,
        second.project_id,
    }
    assert store.get(first.project_id).name == "Claim 14"
    assert store.get("0" * 32) is None

    assert store.delete(second.project_id) is True
    assert store.delete(second.project_id) is False
    assert {p.project_id for p in store.list()} == {first.project_id}


def test_documents_round_trip_with_their_text(store: ProjectStore) -> None:
    project = store.create("Evidence")
    stored = store.add_document(
        project.project_id, "sheet.xlsx", _xlsx_bytes("slippage of 14 days")
    )

    assert "slippage of 14 days" in stored.text
    assert stored.is_empty is False
    read_back = store.get_document(project.project_id, stored.document_id)
    assert read_back is not None
    assert read_back.text == stored.text
    assert len(store.list_documents(project.project_id)) == 1


def test_document_count_reflects_what_is_stored(store: ProjectStore) -> None:
    project = store.create("Counting")
    assert store.get(project.project_id).document_count == 0
    store.add_document(project.project_id, "a.xlsx", _xlsx_bytes())
    store.add_document(project.project_id, "b.xlsx", _xlsx_bytes("second"))
    assert store.get(project.project_id).document_count == 2


def test_digest_recognises_a_repeat_upload(store: ProjectStore) -> None:
    """The bytes are gone; the digest is what makes a duplicate visible."""
    project = store.create("Duplicates")
    payload = _xlsx_bytes("identical")
    first = store.add_document(project.project_id, "x.xlsx", payload)
    second = store.add_document(project.project_id, "x-again.xlsx", payload)
    assert first.digest == second.digest
    assert first.document_id != second.document_id


def test_summaries_carry_no_extracted_content(store: ProjectStore) -> None:
    """A rail or list view must not leak the document it names."""
    project = store.create("Summaries")
    stored = store.add_document(
        project.project_id, "s.xlsx", _xlsx_bytes("LEAK-CANARY-4b2e")
    )
    assert "LEAK-CANARY-4b2e" not in str(stored.summary())
    assert "text" not in stored.summary()


def test_adding_to_an_unknown_project_is_refused(store: ProjectStore) -> None:
    with pytest.raises(KeyError):
        store.add_document("0" * 32, "x.xlsx", _xlsx_bytes())


def test_delete_removes_documents_with_the_project(store: ProjectStore) -> None:
    project = store.create("Removable")
    store.add_document(project.project_id, "x.xlsx", _xlsx_bytes())
    assert store.delete(project.project_id) is True
    assert not (store.root / project.project_id).exists()


def test_rename_updates_the_record(store: ProjectStore) -> None:
    project = store.create("Old name")
    renamed = store.rename(project.project_id, "New name")
    assert renamed is not None
    assert store.get(project.project_id).name == "New name"
    assert store.rename("0" * 32, "x") is None


@pytest.mark.parametrize("bad_name", ["", "   ", "x" * 201])
def test_names_are_validated(store: ProjectStore, bad_name: str) -> None:
    with pytest.raises(ValueError):
        store.create(bad_name)


# ---------------------------------------------------------------------------
# Archives: every retrieved passage says which member it came from
# ---------------------------------------------------------------------------


def _zip_of(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


def test_every_passage_of_a_long_sheet_in_an_archive_names_its_file(
    store: ProjectStore,
) -> None:
    """A sheet is one block, and the index cuts a long block by length."""
    workbook = Workbook()
    for row in range(1, 601):
        workbook.active.append([f"Labour category {row}", row, 185.5 + row])
    buffer = io.BytesIO()
    workbook.save(buffer)
    project = store.create("Claim")
    document = store.add_document(
        project.project_id, "two.zip", _zip_of({"rev2/cost.xlsx": buffer.getvalue()})
    )
    chunks = chunk_plain_text(document.text, source_id="two.zip")
    assert len(chunks) > 2
    for chunk in chunks:
        assert "[rev2/cost.xlsx › " in chunk.text, chunk.text[:120]
    for row in (1, 300, 600):
        assert document.text.count(f"Labour category {row} ") <= 1
        assert any(f"Labour category {row}" in chunk.text for chunk in chunks)


@pytest.mark.parametrize(
    "text",
    [
        # Short paragraphs that spill a few into a last passage of their own.
        # Naming one paragraph in ten left that passage unnamed.
        "\n\n".join(["x" * 100] * 60),
        # One line longer than a passage: no line to cut at.
        "y" * 15_000,
        "\n".join(f"row {n} of the table" for n in range(2_000)),
        "short",
    ],
)
def test_no_shape_of_text_yields_an_unnamed_passage(text: str) -> None:
    named = _name_the_member(DocumentSection(label="a.txt › Page 1", text=text))
    chunks = chunk_plain_text(named, source_id="s.zip")
    assert all("[a.txt › Page 1]" in chunk.text for chunk in chunks)
    kept = "".join(named.replace("[a.txt › Page 1]\n", "").split())
    assert kept == "".join(text.split()), "naming the member changed the text"
