"""Document extraction for the analyst upload path.

Importing this package is safe on every runtime. Each Office-format
extractor defers its third-party import to extraction time and raises
:class:`ExtractorUnavailableError` if the reader is absent, so a
portable install missing an optional wheel still imports, still tests,
and still reports the gap in an actionable sentence.

This package does not parse schedules into computable structures — that
is :mod:`app.parsers` (Microsoft Project via COM) and :mod:`app.engine`.
For ``.mpp`` it asks that parser and renders what comes back.
It answers the narrower question of what text a file contains, with
enough provenance that a claim can be traced back to a named sheet,
page, slide, or table.

Formats:

===========  ==================================  =========================
Extension    Extractor                           Reader
===========  ==================================  =========================
``.xlsx``    :class:`~app.documents.xlsx.XlsxExtractor`    openpyxl
``.xlsm``    :class:`~app.documents.xlsx.XlsxExtractor`    openpyxl
``.pdf``     :class:`~app.documents.pdf.PdfExtractor`      pypdf
``.pptx``    :class:`~app.documents.pptx.PptxExtractor`    python-pptx
``.xer``     :class:`~app.documents.xer.XerExtractor`      stdlib only
``.xml``     :class:`~app.documents.schedule_xml.ScheduleXmlExtractor`  stdlib only
``.pmxml``   :class:`~app.documents.schedule_xml.ScheduleXmlExtractor`  stdlib only
``.mpp``     :class:`~app.documents.mpp.MppExtractor`      Microsoft Project (COM)
===========  ==================================  =========================

CUI posture: extracted content inherits the classification of its source
file per ``cui-compliance-constraints §2a``. Every extractor is pure
local computation — no sockets, no subprocesses, no temporary files — except
``.mpp``, which only Microsoft Project on this machine can read.
Per §2d nothing here logs; diagnostics travel as
:attr:`ExtractedDocument.warnings` so the caller decides what is safe to
surface.
"""

from __future__ import annotations

from app.documents.base import (
    DocumentError,
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    ExtractorUnavailableError,
    MalformedDocumentError,
    UnsupportedDocumentError,
)
from app.documents.mpp import MppExtractor, ScheduleReader
from app.documents.pdf import PdfExtractor
from app.documents.pptx import PptxExtractor
from app.documents.registry import (
    DocumentRegistry,
    default_extractors,
    default_registry,
    extract_document,
)
from app.documents.schedule_xml import ScheduleXmlExtractor, detect_dialect
from app.documents.xer import XerDocument, XerExtractor, XerTable, parse_xer_text
from app.documents.xlsx import XlsxExtractor

__all__ = [
    "DocumentError",
    "DocumentExtractor",
    "DocumentRegistry",
    "DocumentSection",
    "ExtractedDocument",
    "ExtractorUnavailableError",
    "MalformedDocumentError",
    "MppExtractor",
    "PdfExtractor",
    "PptxExtractor",
    "ScheduleReader",
    "ScheduleXmlExtractor",
    "UnsupportedDocumentError",
    "XerDocument",
    "XerExtractor",
    "XerTable",
    "XlsxExtractor",
    "default_extractors",
    "default_registry",
    "detect_dialect",
    "extract_document",
    "parse_xer_text",
]
