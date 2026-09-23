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

OCR **is** attempted, as of 2026-09-22. This paragraph used to say it
was deliberately not, because Tesseract needs a system install,
which the target workstation cannot perform without local administrator
rights (``CLAUDE.md §1``), so promising OCR here would produce a feature
that fails only on the machine that matters.

Per ``cui-compliance-constraints §2a`` extracted content inherits the
document's classification; per §2d this module logs nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from app.documents.base import (
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    ExtractorUnavailableError,
    MalformedDocumentError,
)
from app.reconcile import RECONCILIATION_LABEL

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

    def __init__(
        self,
        max_pages: int | None = DEFAULT_MAX_PAGES,
        *,
        ocr: bool = True,
        recover_tables: bool = True,
    ) -> None:
        self._max_pages = max_pages
        self._ocr = ocr
        self._recover_tables = recover_tables

    def _try_ocr(self, path: Path, index: int):  # noqa: ANN202 - OcrResult | None
        """Read one page image, or return None and say nothing.

        Returning None rather than raising is deliberate: OCR is a
        best-effort recovery of a page that was already unreadable, so
        a failure here must leave the caller exactly where it was — with
        an empty page it reports as empty. An exception would turn "one
        page is a photo" into "this PDF could not be opened".
        """
        if not self._ocr:
            return None

        from app.documents.ocr import ocr_available, ocr_pdf_page

        if not ocr_available():
            return None

        try:
            result = ocr_pdf_page(path, index)
        except Exception:  # noqa: BLE001 - recovery must not become a failure
            return None

        return result if result.text.strip() else None

    def _recovered_tables(
        self, path: Path, warnings: list[str]
    ) -> list[DocumentSection]:
        """Table structure, and the arithmetic it makes possible.

        ``pypdf``'s text layer flattens a table into one token stream:
        a four-column cost table's ``TOTAL`` row loses its empty *Rate*
        cell and arrives with three values, so no reader can tell which
        column the grand total sits in. ``app/documents/pdf_tables.py``
        recovers the grid, which is what lets ``app/reconcile`` check a
        PDF's arithmetic at all.

        **Additive, and never fatal.** The page text above is unchanged
        — a table recovered from whitespace is an inference, and
        discarding the literal text in favour of it would trade a
        certainty for a guess. If ``pdfplumber`` is absent or a page
        defeats it, the document still extracts exactly as it did
        before and the analyst is told which capability was lost, not
        handed a failure. ``scripts/Start-AnalystAI.ps1`` exits on a
        failed dependency install, so an optional reader must never be
        able to stop the application working.
        """
        if not self._recover_tables:
            return []

        from app.documents.pdf_tables import recover_tables

        try:
            tables = recover_tables(path)
        except ExtractorUnavailableError as exc:
            warnings.append(
                f"Table structure was not recovered from {path.name}: "
                f"{exc} Figures in its tables are readable as text but "
                f"carry no column, so this tool cannot check their "
                f"arithmetic."
            )
            return []
        except Exception as exc:  # noqa: BLE001 - never lose the document
            warnings.append(
                f"Table recovery failed on {path.name} "
                f"({type(exc).__name__}). The page text above is "
                f"unaffected; only the column structure, and the "
                f"arithmetic checks that depend on it, were lost."
            )
            return []

        built: list[DocumentSection] = []
        for table in tables:
            built.append(
                DocumentSection(
                    label=f"{table.label} (recovered)",
                    text=table.render(),
                    row_count=len(table.rows),
                )
            )
            reconciliation = table.reconciliation()
            if reconciliation:
                built.append(
                    DocumentSection(
                        label=f"{RECONCILIATION_LABEL} {table.label}",
                        text=reconciliation,
                    )
                )
        return built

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

        from app.documents.ocr import engine_version, ocr_available, older_engine_note

        sections: list[DocumentSection] = []
        empty_pages = 0
        ocr_pages: list[int] = []
        ocr_confidences: list[float] = []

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

            if text.strip():
                sections.append(DocumentSection(label=f"Page {number}", text=text))
                continue

            # No text layer. Before this page is written off as an image,
            # try to read it — but never quietly, and never as though the
            # result were the page's own text.
            recovered = self._try_ocr(path, index)
            if recovered is None:
                empty_pages += 1
                sections.append(DocumentSection(label=f"Page {number}", text=text))
                continue

            ocr_pages.append(number)
            if recovered.confidence is not None:
                ocr_confidences.append(recovered.confidence)
            sections.append(
                DocumentSection(
                    label=f"Page {number} (OCR — machine transcription)",
                    text=recovered.text,
                )
            )

        if self._max_pages is not None and total_pages > self._max_pages:
            warnings.append(
                f"Only the first {self._max_pages} of {total_pages} page(s) "
                f"were extracted."
            )

        if ocr_pages:
            # Stated every time, at the top of the warning list, because
            # this is the one diagnostic an analyst must not skim. A
            # figure recovered by OCR is a guess about pixels: measured
            # on this tool's own fixture, "CP012" came back "CPO12".
            # Quoting it as the document's own text is how a citation
            # ends up attached to a number nobody wrote.
            average = (
                f", mean confidence {sum(ocr_confidences) / len(ocr_confidences):.2f}"
                if ocr_confidences
                else ""
            )
            engine_note = older_engine_note(
                engine_version(), sys.version_info[:2]
            )
            warnings.append(
                f"{len(ocr_pages)} page(s) of {path.name} carried no text "
                f"layer and were read by OCR{average}: "
                f"page(s) {', '.join(str(n) for n in ocr_pages)}. "
                f"OCR output is a machine transcription, not the document's "
                f"own text — it misreads digits and punctuation. Verify any "
                f"figure taken from those pages against the original."
                + (f" {engine_note}" if engine_note else "")
            )

        # Three outcomes, and conflating them was a defect of its own.
        # This block used to say "OCR did not recover anything either"
        # whenever every page came back empty — including when the OCR
        # engine was never installed and nothing was ever attempted.
        # That told the analyst a recovery had been tried and failed,
        # which sent them to re-scan a perfectly legible document
        # instead of installing a package. Reported 2026-09-22 against a
        # six-page rate schedule that this tool reads at 0.92 confidence
        # when the engine is present.
        engine_missing = self._ocr and not ocr_available()

        if engine_missing:
            warnings.append(
                f"{path.name} has no text layer, and OCR was NOT attempted: "
                f"the recognition engine is not installed in this runtime. "
                f"Nothing about this document has been judged unreadable. "
                f"Install it with: pip install rapidocr-onnxruntime "
                f"pypdfium2 — note that rapidocr publishes no wheel for "
                f"Python 3.13, so on 3.13 you need 3.11 or 3.12 instead."
            )
        elif not self._ocr and empty_pages:
            warnings.append(
                f"{empty_pages} of {len(sections)} page(s) have no text "
                f"layer. OCR is switched off for this extraction, so none "
                f"was attempted."
            )
        elif sections and empty_pages == len(sections):
            warnings.append(
                f"{path.name} has no extractable text on any of its "
                f"{len(sections)} page(s). This is the signature of a scanned "
                f"or image-only PDF, and OCR ran but recovered nothing "
                f"— check that the scan is legible and the right way up."
            )
        elif empty_pages:
            warnings.append(
                f"{empty_pages} of {len(sections)} page(s) had no extractable "
                f"text, and OCR ran on them without recovering any."
            )

        sections.extend(self._recovered_tables(path, warnings))

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata={
                "page_count": str(total_pages),
                "pages_extracted": str(len(sections)),
                "pages_without_text": str(empty_pages),
                "pages_read_by_ocr": str(len(ocr_pages)),
                "ocr_engine": (
                    "absent"
                    if engine_missing
                    else ("disabled" if not self._ocr else "available")
                ),
                "ocr_engine_version": engine_version() or "absent",
            },
            warnings=tuple(warnings),
        )


__all__ = ["DEFAULT_MAX_PAGES", "PdfExtractor"]
