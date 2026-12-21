"""Project workspaces: named, persistent collections of reference documents.

A project is what an analyst loads a claim's supporting material into
once, so every later conversation can draw on it without re-uploading.

**What is stored, and what deliberately is not.**

This store keeps **extracted text**. It never writes the original file.
That is the same invariant ``app/chat`` already holds — an upload is
extracted and its bytes deleted in the same request — and it is kept
here for the same reason: the model consumes extracted text, so
retaining the source buys nothing and creates a CUI file that outlives
the operation. ``add_document`` accepts bytes, writes them to a private
temporary file only long enough for an extractor to read them, and
deletes that file even when extraction fails, so a failure cannot leave
a CUI document on disk.

**Persistence is opt-in, and that is the point.**

``cui-compliance-constraints §2c`` is why nothing else in this tool
persists across sessions. A project workspace exists precisely to
persist, so it cannot inherit that default silently — the resolution is
to make the operator choose the location deliberately:

* ``PROJECT_ROOT`` unset (the default) resolves under the system
  temporary directory. Projects then behave like every other surface
  here: they do not survive a reboot, and nothing lands anywhere
  durable by accident.
* ``PROJECT_ROOT`` set to a path the operator has cleared — per
  ``CLAUDE.md §1`` the CUI working directory is held **outside
  OneDrive** — gives real persistence at a location they chose.

Shipping a default that quietly wrote CUI into a synced folder would be
the violation this module exists to avoid. A future session must not
"improve" the default to a home directory: on the target workstation
the home directory is commonly OneDrive-redirected, which is the exact
failure ``§2c`` names.

**Classification travels with the project.** Every document inherits
the project's classification, so the existing gate in ``app/ai/router``
sees one answer for the whole workspace rather than a per-file guess.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import hashlib
import json
import os
import pathlib
import re
import tempfile
import uuid
from collections.abc import Iterator
from typing import Any

from app.documents.base import DocumentSection, ExtractedDocument
from app.documents.registry import extract_document
from app.documents.scratch import read_and_discard
from app.documents.zip_archive import ZipExtractor
from app.knowledge.corpus import DEFAULT_MAX_CHUNK_CHARS

_HEX_32_RE = re.compile(r"^[0-9a-f]{32}$")
_FORBIDDEN_PATH_TOKENS = ("/", "\\", "..", "\x00")

MAX_NAME_LENGTH = 200

#: Classifications a project may carry. Mirrors the strings the gateway
#: registry authorizes against, so the two cannot drift apart silently.
VALID_CLASSIFICATIONS = ("unclassified", "cui", "itar")


def project_root() -> pathlib.Path:
    """Resolve the workspace root.

    Read at call time rather than import time so a test — or an operator
    who sets the variable after launch — is not defeated by a value
    frozen during import.
    """
    configured = os.environ.get("PROJECT_ROOT")
    if configured:
        return pathlib.Path(configured)
    return pathlib.Path(tempfile.gettempdir()) / "asas_projects"


def _validate_id(value: str, *, label: str) -> None:
    """Refuse anything that is not a 32-character lowercase hex string.

    Callers generate UUID4 hex, but an identifier that reaches the disk
    hierarchy is re-validated so a crafted value can never traverse out
    of the workspace root.
    """
    if not isinstance(value, str) or not _HEX_32_RE.match(value):
        raise ValueError(
            f"{label} must be a 32-character lowercase hex string; got {value!r}."
        )
    for token in _FORBIDDEN_PATH_TOKENS:
        if token in value:
            raise ValueError(f"{label} must not contain path separators or '..'.")


def _validate_name(value: str) -> str:
    stripped = (value or "").strip()
    if not stripped:
        raise ValueError("A project name must not be empty.")
    if len(stripped) > MAX_NAME_LENGTH:
        raise ValueError(
            f"A project name must be at most {MAX_NAME_LENGTH} characters; "
            f"got {len(stripped)}."
        )
    if "\x00" in stripped:
        raise ValueError("A project name must not contain a null byte.")
    return stripped


def _validate_classification(value: str) -> str:
    lowered = (value or "").strip().lower()
    if lowered not in VALID_CLASSIFICATIONS:
        raise ValueError(
            f"Classification must be one of {', '.join(VALID_CLASSIFICATIONS)}; "
            f"got {value!r}."
        )
    return lowered


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")


@dataclasses.dataclass(frozen=True)
class ProjectRecord:
    """One workspace. Carries no document content."""

    project_id: str
    name: str
    classification: str
    created_at: str
    updated_at: str
    document_count: int = 0

    def summary(self) -> dict[str, Any]:
        """Metadata for the UI.

        The **name is analyst-authored and may quote the material**, so a
        surface rendering it inherits the project's classification. It is
        not CUI-free merely because it is short.
        """
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class StoredDocument:
    """Extracted text from one file, plus provenance.

    ``digest`` is of the *original* bytes, so re-adding the same file is
    recognisable even though those bytes were never kept.
    """

    document_id: str
    source_name: str
    kind: str
    text: str
    digest: str
    added_at: str
    metadata: dict[str, str] = dataclasses.field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        """An extraction that yielded nothing.

        Declared rather than hidden: a model handed silence answers as
        though the document were blank, when in fact it was unreadable.
        """
        return not self.text.strip()

    def summary(self) -> dict[str, Any]:
        """Metadata for the UI. Carries no extracted content."""
        return {
            "document_id": self.document_id,
            "source_name": self.source_name,
            "kind": self.kind,
            "added_at": self.added_at,
            "is_empty": self.is_empty,
            "warnings": list(self.warnings),
            "characters": len(self.text),
        }


def _name_the_member(section: DocumentSection) -> str:
    """A zip member's text, with the member named in every passage of it.

    Labels are not stored, and an archive's label is the only thing that
    says which member a passage came from: two revisions of one schedule
    in one archive would otherwise answer the same question with two
    dates and no way to tell which was which.

    Retrieval cuts text at blank lines, and cuts a block longer than a
    passage by length. So every block is named, and one that would be cut
    is divided here first, between lines where it has them. Naming only
    some blocks was tried twice and left a passage unnamed both times.
    """
    prefix = f"[{section.label}]\n"
    # Two for the blank line the index adds when it measures a block.
    room = max(DEFAULT_MAX_CHUNK_CHARS - len(prefix) - 2, 1)
    return "\n\n".join(
        prefix + piece
        for block in section.text.split("\n\n")
        if block.strip()
        for piece in _pieces(block, room)
    )


def _pieces(block: str, room: int) -> Iterator[str]:
    """``block`` in parts of at most ``room``, cut between lines if possible."""
    part = ""
    for line in block.split("\n"):
        if part and len(part) + 1 + len(line) > room:
            yield part
            part = ""
        part = f"{part}\n{line}" if part else line
        while len(part) > room:
            yield part[:room]
            part = part[room:]
    if part.strip():
        yield part


class ProjectStore:
    """Filesystem-backed project workspaces.

    One directory per project, holding ``project.json`` and a
    ``documents/`` folder of one JSON file per extracted document. Plain
    files rather than a database: the workspace must be inspectable and
    deletable by the analyst without this tool running, which matters for
    material somebody may have to account for.
    """

    def __init__(self, root: pathlib.Path | str | None = None) -> None:
        self._root = pathlib.Path(root) if root is not None else project_root()

    @property
    def root(self) -> pathlib.Path:
        return self._root

    # -- paths ---------------------------------------------------------

    def _project_dir(self, project_id: str) -> pathlib.Path:
        _validate_id(project_id, label="project_id")
        return self._root / project_id

    def _documents_dir(self, project_id: str) -> pathlib.Path:
        return self._project_dir(project_id) / "documents"

    # -- projects ------------------------------------------------------

    def create(self, name: str, classification: str = "cui") -> ProjectRecord:
        """Create a workspace.

        The classification defaults to ``cui`` rather than
        ``unclassified``. Defaulting to the permissive value would mean a
        mis-click routes controlled material to a remote gateway; the
        safe direction to be wrong is the restrictive one.
        """
        record = ProjectRecord(
            project_id=uuid.uuid4().hex,
            name=_validate_name(name),
            classification=_validate_classification(classification),
            created_at=_now(),
            updated_at=_now(),
        )
        self._documents_dir(record.project_id).mkdir(parents=True, exist_ok=True)
        self._write_record(record)
        return record

    def _record_path(self, project_id: str) -> pathlib.Path:
        return self._project_dir(project_id) / "project.json"

    def _write_record(self, record: ProjectRecord) -> None:
        path = self._record_path(record.project_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(dataclasses.asdict(record), indent=2), encoding="utf-8"
        )

    def get(self, project_id: str) -> ProjectRecord | None:
        path = self._record_path(project_id)
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["document_count"] = sum(1 for _ in self._document_paths(project_id))
        return ProjectRecord(**payload)

    def list(self) -> tuple[ProjectRecord, ...]:
        """Newest first, so the workspace in hand is the one on top."""
        if not self._root.is_dir():
            return ()
        found: list[ProjectRecord] = []
        for child in self._root.iterdir():
            if not child.is_dir() or not _HEX_32_RE.match(child.name):
                continue
            record = self.get(child.name)
            if record is not None:
                found.append(record)
        return tuple(sorted(found, key=lambda r: r.updated_at, reverse=True))

    def delete(self, project_id: str) -> bool:
        """Remove a workspace and everything in it.

        An analyst who cannot delete controlled material on demand does
        not really control it.
        """
        directory = self._project_dir(project_id)
        if not directory.is_dir():
            return False
        for path in sorted(directory.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        directory.rmdir()
        return True

    def rename(self, project_id: str, name: str) -> ProjectRecord | None:
        record = self.get(project_id)
        if record is None:
            return None
        updated = dataclasses.replace(
            record, name=_validate_name(name), updated_at=_now()
        )
        self._write_record(updated)
        return updated

    # -- documents -----------------------------------------------------

    def _document_paths(self, project_id: str) -> Iterator[pathlib.Path]:
        directory = self._documents_dir(project_id)
        if not directory.is_dir():
            return
        yield from sorted(directory.glob("*.json"))

    def add_document(
        self, project_id: str, filename: str, payload: bytes
    ) -> StoredDocument:
        """Extract ``payload`` and store the text. The bytes are not kept.

        They are written to a private temporary file only because the
        extractors read from a path, and that file is removed even
        when extraction fails, so a failure cannot strand a CUI document
        on disk.
        """
        if self.get(project_id) is None:
            raise KeyError(f"No project {project_id!r}.")
        safe_name = _validate_name(filename)
        suffix = pathlib.Path(safe_name).suffix

        handle, temp_path = tempfile.mkstemp(suffix=suffix)

        def read() -> ExtractedDocument:
            with os.fdopen(handle, "wb") as raw:
                raw.write(payload)
            return extract_document(temp_path, display_name=safe_name)

        extracted = read_and_discard(temp_path, safe_name, read)

        archived = extracted.kind == ZipExtractor.kind
        text = "\n\n".join(
            _name_the_member(section) if archived else section.text
            for section in extracted.sections
            if section.text
        )
        document = StoredDocument(
            document_id=uuid.uuid4().hex,
            source_name=safe_name,
            kind=extracted.kind,
            text=text,
            digest=hashlib.sha256(payload).hexdigest(),
            added_at=_now(),
            metadata=dict(extracted.metadata),
            warnings=tuple(extracted.warnings),
        )
        self._write_document(project_id, document)
        record = self.get(project_id)
        if record is not None:
            self._write_record(dataclasses.replace(record, updated_at=_now()))
        return document

    def _write_document(self, project_id: str, document: StoredDocument) -> None:
        directory = self._documents_dir(project_id)
        directory.mkdir(parents=True, exist_ok=True)
        payload = dataclasses.asdict(document)
        payload["warnings"] = list(document.warnings)
        (directory / f"{document.document_id}.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )

    def get_document(self, project_id: str, document_id: str) -> StoredDocument | None:
        _validate_id(document_id, label="document_id")
        path = self._documents_dir(project_id) / f"{document_id}.json"
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["warnings"] = tuple(payload.get("warnings", ()))
        return StoredDocument(**payload)

    def list_documents(self, project_id: str) -> tuple[StoredDocument, ...]:
        documents = []
        for path in self._document_paths(project_id):
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["warnings"] = tuple(payload.get("warnings", ()))
            documents.append(StoredDocument(**payload))
        return tuple(sorted(documents, key=lambda d: d.added_at))

    def delete_document(self, project_id: str, document_id: str) -> bool:
        _validate_id(document_id, label="document_id")
        path = self._documents_dir(project_id) / f"{document_id}.json"
        if not path.is_file():
            return False
        path.unlink()
        return True
