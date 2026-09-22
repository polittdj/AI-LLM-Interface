"""PDF reader.

Backed by ``pypdf``, which is pure Python and installs from a wheel with
no compiler. The import is deferred to extraction time so this package
stays importable where the optional reader is absent.

Two behaviours matter more than the extraction itself:

* **A scanned PDF is not a broken PDF.** A page image with no text layer
  parses perfectly and yields nothing. Silently returning empty text
  invites a model to conclude the document is blank. Pages with no
  extractable text are counted and reported, and a document where every
  page is empty is called out explicitly as needing OCR.
* **Encryption.** Many PDFs are "encrypted" with an empty owner password
  purely to set permissions, and open fine. That case is handled
  transparently. A PDF that genuinely needs a password fails with a
  message saying so rather than an opaque parse error.

OCR is deliberately not attempted. Tesseract needs a system install,
which the target workstation cannot perform without local administrator
rights (``CLAUDE.md §1``), so promising OCR here would produce a feature
that fails only on the machine that matters.

Per ``cui-compliance-constraints §2a`` extracted content inherits the
document's classification; per §2d this module logs nothing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.documents.base import (
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    ExtractorUnavailableError,
    MalformedDocumentError,
)

DEFAULT_MAX_PAGES: int | None = None
"""Pages rendered. ``None`` means every one of them.

**Operator ruling 2026-09-22: uncapped.** Was 500. The analyst met the
spreadsheet equivalent of this bound on a real working file and lost
data to it, so every extraction cap in this package was removed at the
same time rather than one at a time. It stays a parameter: a caller
that wants a bound can set one, and a bound that is set still announces
itself.
"""


def _require_pypdf() -> Any:
    try:
        import pypdf
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ExtractorUnavailableError(
            "Reading .pdf requires the 'pypdf' package, which is not "
            "installed in this runtime. Install it with: pip install pypdf"
        ) from exc
    return pypdf


class PdfExtractor(DocumentExtractor):
    """Reads a ``.pdf`` into one section per page."""

    extensions = (".pdf",)
    kind = "pdf"

    def __init__(self, max_pages: int | None = DEFAULT_MAX_PAGES) -> None:
        self._max_pages = max_pages

    def extract(self, path: Path) -> ExtractedDocument:
        pypdf = _require_pypdf()

        try:
            reader = pypdf.PdfReader(str(path))
        except Exception as exc:
            raise MalformedDocumentError(
                f"{path.name} could not be opened as a PDF: "
                f"{type(exc).__name__}."
            ) from exc

        warnings: list[str] = []

        if getattr(reader, "is_encrypted", False):
            try:
                opened = reader.decrypt("")
            except Exception as exc:
                raise MalformedDocumentError(
                    f"{path.name} is encrypted and could not be opened: "
                    f"{type(exc).__name__}."
                ) from exc
            if not opened:
                raise MalformedDocumentError(
                    f"{path.name} is password-protected. Supply an "
                    f"unprotected copy; this tool does not prompt for or "
                    f"store document passwords."
                )
            warnings.append(
                f"{path.name} carried encryption with an empty password "
                f"(permissions-only protection) and was opened."
            )

        try:
            total_pages = len(reader.pages)
        except Exception as exc:
            raise MalformedDocumentError(
                f"{path.name} opened but its page tree is unreadable: "
                f"{type(exc).__name__}."
            ) from exc

        sections: list[DocumentSection] = []
        empty_pages = 0

        page_limit = (
            total_pages
            if self._max_pages is None
            else min(total_pages, self._max_pages)
        )

        for index in range(page_limit):
            number = index + 1
            try:
                text = reader.pages[index].extract_text() or ""
            except Exception as exc:
                warnings.append(
                    f"Page {number} could not be extracted "
                    f"({type(exc).__name__}) and was skipped."
                )
                continue

            if not text.strip():
                empty_pages += 1

            sections.append(DocumentSection(label=f"Page {number}", text=text))

        if self._max_pages is not None and total_pages > self._max_pages:
            warnings.append(
                f"Only the first {self._max_pages} of {total_pages} page(s) "
                f"were extracted."
            )

        if sections and empty_pages == len(sections):
            warnings.append(
                f"{path.name} has no extractable text on any of its "
                f"{len(sections)} page(s). This is the signature of a scanned "
                f"or image-only PDF. OCR is not performed; supply a "
                f"text-bearing copy."
            )
        elif empty_pages:
            warnings.append(
                f"{empty_pages} of {len(sections)} page(s) had no extractable "
                f"text and may be images."
            )

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata={
                "page_count": str(total_pages),
                "pages_extracted": str(len(sections)),
                "pages_without_text": str(empty_pages),
            },
            warnings=tuple(warnings),
        )


__all__ = ["DEFAULT_MAX_PAGES", "PdfExtractor"]
