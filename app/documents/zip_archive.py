"""Zip archive reader: opens the container and extracts what is inside.

A ``.zip`` carries no text of its own. This extractor is a *container*
reader — it opens the archive, dispatches each member back through
:class:`~app.documents.registry.DocumentRegistry`, and merges the
results under labels that keep the member's own path, so a citation
still points at a file an analyst can open.

Why the bounds below are not optional
-------------------------------------
An archive is the one upload where the bytes on disk say nothing about
the work they imply. A 1 MB file can declare 100 GB of content, and a
reader that trusts it exhausts the workstation before any model is
reached. Three separate limits apply — total uncompressed size, per
member size, and member count — and each refuses rather than truncates,
because a silently short archive is the failure this codebase has spent
the most time removing.

**The declared sizes are not trusted, and the reason is narrower than
it first appears.** ``ZipInfo.file_size`` comes from the archive's own
central directory, written by whoever built the archive. Measured here:
a directory that *under*-declares is already handled by the standard
library, which caps its own read at the declared length and then fails
the CRC rather than over-serving — so that member arrives as a read
error, and this module's job is only to name it instead of letting the
exception out.

What the bounded read in :func:`_read_member` actually defends against
is the *honest* bomb: eight megabytes of zeros truthfully declared,
deflating to a few kilobytes, where nothing about the file on disk
hints at the expansion. It counts the bytes as they arrive and stops,
which also bounds memory whatever the directory says. Both cases are
tested; the distinction is recorded because the first draft of those
tests assumed the wrong one.

**Member names are never used as paths.** Each member is written to a
generated filename in a scratch directory, and only its *extension* is
taken from the archive. Zip Slip — a member named ``../../etc/passwd``
escaping the extraction root — is therefore structurally impossible
here rather than defended against. Such a name is still reported, as a
warning, because an archive containing one is worth an analyst knowing
about.

Nested archives are **not** recursed into. A zip inside a zip is the
recursion half of the same bomb, and an analyst who wants the inner one
can drop it directly.

Per ``cui-compliance-constraints §2c`` every member written to disk is
deleted in the same call, in a ``finally``, so a failed extraction
cannot leave CUI behind. Per §2d this module logs nothing; member names
appear only in the returned sections and warnings, which inherit the
archive's classification.
"""

from __future__ import annotations

import posixpath
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath

from app.documents.base import (
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    MalformedDocumentError,
)
from app.documents.scratch import delete_scratch

MAX_TOTAL_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024
"""Total uncompressed bytes an archive may yield. Refused beyond this.

One gibibyte is far above any real proposal package — the operator's
twenty-file cost submission is a fraction of it — and far below what a
decompression bomb intends. It bounds local resource use only. It is
*not* a bound on prompt size: that is
``app.routes.chat.REQUEST_SANITY_LIMIT_CHARS``, which measures the
assembled request and is the limit an analyst will actually meet.
"""

MAX_MEMBER_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
"""Uncompressed bytes any single member may yield."""

MAX_MEMBERS = 512
"""Files an archive may contain. Directory entries do not count."""

_READ_CHUNK_BYTES = 1024 * 1024

_ENCRYPTED_FLAG = 0x1

#: Archive-format extensions this extractor will not open recursively.
_NESTED_ARCHIVE_SUFFIXES = frozenset({".zip"})

#: Junk emitted by macOS Archive Utility. Present in most cross-platform
#: archives and never analysable; skipped without a warning apiece.
_JUNK_PREFIXES = ("__MACOSX/",)
_JUNK_NAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})


class _MemberTooLarge(Exception):
    """A member exceeded its bound while being read."""


def _is_traversal(name: str) -> bool:
    """True if the member name tries to escape an extraction root.

    Checked against both path flavours: an archive written on Windows
    can carry ``..\\`` or a drive letter that ``posixpath`` reads as an
    ordinary filename.
    """
    if name.startswith("/") or name.startswith("\\"):
        return True
    if PureWindowsPath(name).is_absolute() or PurePosixPath(name).is_absolute():
        return True
    parts = name.replace("\\", "/").split("/")
    return ".." in parts


def _read_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Read one member, stopping if it exceeds ``limit`` bytes.

    The binding check. ``info.file_size`` is the archive's own claim and
    a bomb is a file whose claim is false, so the bytes are counted as
    they arrive rather than trusted in advance.
    """
    chunks: list[bytes] = []
    total = 0
    with archive.open(info) as handle:
        while True:
            chunk = handle.read(_READ_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise _MemberTooLarge(total)
            chunks.append(chunk)
    return b"".join(chunks)


class ZipExtractor(DocumentExtractor):
    """Opens a ``.zip`` and extracts every member the registry claims.

    A member whose format nothing claims is a warning, not a failure:
    an archive of ten cost files and one ``readme.txt`` should yield the
    ten, and say so about the one.
    """

    extensions = (".zip",)
    kind = "zip"

    def __init__(
        self,
        *,
        max_total_bytes: int = MAX_TOTAL_UNCOMPRESSED_BYTES,
        max_member_bytes: int = MAX_MEMBER_UNCOMPRESSED_BYTES,
        max_members: int = MAX_MEMBERS,
    ) -> None:
        self._max_total = max_total_bytes
        self._max_member = max_member_bytes
        self._max_members = max_members

    def extract(self, path: Path) -> ExtractedDocument:
        # Imported here, not at module scope: the registry constructs
        # this extractor, so a top-level import would be circular.
        from app.documents.base import DocumentError
        from app.documents.registry import default_registry

        try:
            archive = zipfile.ZipFile(path)
        except zipfile.BadZipFile as exc:
            raise MalformedDocumentError(
                f"{path.name!r} is not a readable zip archive "
                f"({type(exc).__name__}). If it is a .7z, .rar or .tar.gz, "
                f"re-save it as a zip; those formats are not supported."
            ) from exc

        sections: list[DocumentSection] = []
        warnings: list[str] = []
        registry = default_registry()
        extracted = 0
        skipped = 0
        total_bytes = 0

        with archive:
            # Sorted for reproducibility: a forensic tool run twice on
            # one archive must produce the same document in the same
            # order.
            members = sorted(
                (i for i in archive.infolist() if not i.is_dir()),
                key=lambda i: i.filename,
            )
            members = [m for m in members if not self._is_junk(m.filename)]

            if not members:
                warnings.append(
                    "The archive contains no files — only directories, or "
                    "only packaging artefacts."
                )

            if len(members) > self._max_members:
                raise MalformedDocumentError(
                    f"{path.name!r} contains {len(members):,} files, above "
                    f"the {self._max_members:,} this tool will open. Split "
                    f"the archive, or drop the files you need directly."
                )

            declared = sum(m.file_size for m in members)
            if declared > self._max_total:
                raise MalformedDocumentError(
                    f"{path.name!r} declares {declared:,} uncompressed bytes, "
                    f"above the {self._max_total:,} this tool will open. "
                    f"Nothing was extracted."
                )

            for info in members:
                name = info.filename
                suffix = Path(posixpath.basename(name.replace("\\", "/"))).suffix.lower()

                if info.flag_bits & _ENCRYPTED_FLAG:
                    skipped += 1
                    warnings.append(f"{name}: encrypted, and was not opened.")
                    continue

                if _is_traversal(name):
                    skipped += 1
                    warnings.append(
                        f"{name}: the member name tries to escape the archive "
                        f"root. It was not opened. An archive containing such "
                        f"a name is worth examining before you trust it."
                    )
                    continue

                if suffix in _NESTED_ARCHIVE_SUFFIXES:
                    skipped += 1
                    warnings.append(
                        f"{name}: nested archives are not opened. Extract it "
                        f"and drop its contents directly."
                    )
                    continue

                try:
                    registry.extractor_for(name)
                except DocumentError as exc:
                    skipped += 1
                    warnings.append(f"{name}: {exc}")
                    continue

                remaining = min(self._max_member, self._max_total - total_bytes)
                if remaining <= 0:
                    skipped += 1
                    warnings.append(
                        f"{name}: not read — the archive's total size bound "
                        f"of {self._max_total:,} bytes was already reached. "
                        f"Earlier members were extracted; this one and any "
                        f"after it were not."
                    )
                    continue

                try:
                    payload = _read_member(archive, info, remaining)
                except _MemberTooLarge:
                    skipped += 1
                    warnings.append(
                        f"{name}: stopped after {remaining:,} bytes, above "
                        f"the size bound for one member. It was not "
                        f"extracted. A file far larger than it declares is "
                        f"the signature of a decompression bomb."
                    )
                    continue
                except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
                    skipped += 1
                    warnings.append(
                        f"{name}: could not be read from the archive "
                        f"({type(exc).__name__})."
                    )
                    continue

                total_bytes += len(payload)

                try:
                    member = self._extract_payload(
                        registry,
                        payload,
                        suffix,
                        posixpath.basename(name.replace("\\", "/")),
                    )
                except DocumentError as exc:
                    skipped += 1
                    warnings.append(f"{name}: {exc}")
                    continue

                extracted += 1
                if member.is_empty:
                    warnings.append(f"{name}: read, but yielded no text.")
                for warning in member.warnings:
                    warnings.append(f"{name}: {warning}")
                for section in member.sections:
                    sections.append(
                        DocumentSection(
                            label=f"{name} › {section.label}",
                            text=section.text,
                            row_count=section.row_count,
                        )
                    )

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata={
                "members": str(len(members)),
                "extracted": str(extracted),
                "skipped": str(skipped),
                "uncompressed_bytes": str(total_bytes),
            },
            warnings=tuple(warnings),
        )

    @staticmethod
    def _extract_payload(
        registry, payload: bytes, suffix: str, display_name: str
    ) -> ExtractedDocument:
        """Materialise one member and extract it, then delete it.

        The scratch name is generated; only the *extension* comes from
        the archive. That is what makes Zip Slip structurally impossible
        rather than merely checked for.

        ``display_name`` — the member's own file name — never touches
        the filesystem. It is handed to the registry as text, to replace
        the generated name in the member's diagnostics, and that is the
        only use it has: the archive still chooses nothing but the
        extension.
        """
        # The member is what matters, and delete_scratch answers for it. An
        # empty folder that will not go must not fail the archive.
        with tempfile.TemporaryDirectory(
            prefix="asas_zip_", ignore_cleanup_errors=True
        ) as scratch:
            target = Path(scratch) / f"{uuid.uuid4().hex}{suffix}"
            target.write_bytes(payload)
            try:
                return registry.extract(target, display_name=display_name)
            finally:
                delete_scratch(target, display_name)

    @staticmethod
    def _is_junk(name: str) -> bool:
        if any(name.startswith(prefix) for prefix in _JUNK_PREFIXES):
            return True
        return posixpath.basename(name.replace("\\", "/")) in _JUNK_NAMES


__all__ = [
    "MAX_MEMBERS",
    "MAX_MEMBER_UNCOMPRESSED_BYTES",
    "MAX_TOTAL_UNCOMPRESSED_BYTES",
    "ZipExtractor",
]
