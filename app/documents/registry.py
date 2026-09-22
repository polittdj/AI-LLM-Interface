"""Extension-to-extractor dispatch.

The registry fails closed. An unrecognized extension is refused rather
than guessed at by sniffing content: treating an unknown file as text
and handing the result to a model is how binary noise becomes a
confident answer.

``.mpp`` is deliberately absent. Microsoft Project files go through
:mod:`app.parsers`, which reads them via COM into a computable
:class:`app.models.Schedule` for the CPM and manipulation engines.
Routing a ``.mpp`` through a text extractor would produce a strictly
worse result than the forensic pipeline already gives, so the registry
refuses it with a message naming the right path instead of silently
offering the inferior one.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from app.documents.base import (
    DocumentExtractor,
    ExtractedDocument,
    UnsupportedDocumentError,
)
from app.documents.pdf import PdfExtractor
from app.documents.pptx import PptxExtractor
from app.documents.schedule_xml import ScheduleXmlExtractor
from app.documents.xer import XerExtractor
from app.documents.xlsx import XlsxExtractor
from app.documents.zip_archive import ZipExtractor

#: Extensions handled by a different subsystem, with where to go instead.
HANDLED_ELSEWHERE: dict[str, str] = {
    ".mpp": (
        "Microsoft Project files are read by app.parsers.parse_mpp, which "
        "extracts a computable schedule via COM rather than plain text. "
        "Route .mpp through the forensic parser, not the document extractor."
    ),
    ".mpx": (
        "MPX is a legacy Microsoft Project interchange format. It is not "
        "supported; export the schedule as .xml or .xer instead."
    ),
}


def default_extractors() -> tuple[DocumentExtractor, ...]:
    """The extractors registered by default, in registration order."""
    return (
        XlsxExtractor(),
        PdfExtractor(),
        PptxExtractor(),
        XerExtractor(),
        ScheduleXmlExtractor(),
        # Last, and a container rather than a format: it dispatches its
        # members back through this same registry. Registration order
        # does not matter for dispatch (one extension, one extractor)
        # but it reads correctly here — everything above reads bytes,
        # this one reads an envelope.
        ZipExtractor(),
    )


class DocumentRegistry:
    """Maps a file extension to the extractor that claims it.

    Later registrations win for a contested extension, so a caller can
    override a default extractor without rebuilding the registry.
    """

    def __init__(self, extractors: Iterable[DocumentExtractor] | None = None) -> None:
        self._by_extension: dict[str, DocumentExtractor] = {}
        for extractor in extractors if extractors is not None else default_extractors():
            self.register(extractor)

    def register(self, extractor: DocumentExtractor) -> None:
        for extension in extractor.extensions:
            self._by_extension[extension.lower()] = extractor

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        """Every claimed extension, sorted, for display in the upload UI."""
        return tuple(sorted(self._by_extension))

    def extractor_for(self, path: Path | str) -> DocumentExtractor:
        """Return the extractor for this path, or raise.

        Raises :class:`UnsupportedDocumentError` when nothing claims the
        extension, with a message naming the correct subsystem where one
        exists.
        """
        suffix = Path(path).suffix.lower()

        if not suffix:
            raise UnsupportedDocumentError(
                f"{Path(path).name!r} has no file extension, so no extractor "
                f"can be selected. Supported: "
                f"{', '.join(self.supported_extensions)}."
            )

        extractor = self._by_extension.get(suffix)
        if extractor is not None:
            return extractor

        redirect = HANDLED_ELSEWHERE.get(suffix)
        if redirect:
            raise UnsupportedDocumentError(redirect)

        raise UnsupportedDocumentError(
            f"No extractor is registered for {suffix!r}. Supported: "
            f"{', '.join(self.supported_extensions)}."
        )

    def extract(self, path: Path | str) -> ExtractedDocument:
        """Select an extractor for ``path`` and run it."""
        target = Path(path)
        return self.extractor_for(target).extract(target)


_DEFAULT_REGISTRY: DocumentRegistry | None = None


def default_registry() -> DocumentRegistry:
    """Process-wide registry built from :func:`default_extractors`."""
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = DocumentRegistry()
    return _DEFAULT_REGISTRY


def extract_document(path: Path | str) -> ExtractedDocument:
    """Extract ``path`` using the default registry."""
    return default_registry().extract(path)


__all__ = [
    "HANDLED_ELSEWHERE",
    "DocumentRegistry",
    "default_extractors",
    "default_registry",
    "extract_document",
]
