"""Optical character recognition for pages that carry no text layer.

**Why this exists at all, when the PDF reader said it would not.**
``app/documents/pdf.py`` used to state that OCR was deliberately not
attempted, because Tesseract needs a system install and this
workstation has no local administrator rights (``CLAUDE.md §1``). The
reasoning was sound and the conclusion was wrong: it assumed OCR means
Tesseract. It does not. ``pypdfium2`` rasterises a page and
``rapidocr-onnxruntime`` reads it, both as ordinary pip wheels with no
system binary, no installer and no elevation. Measured on a scanned
PDF, 2026-09-22: ``pypdf`` returned ``''`` and this path returned the
line correctly.

**Everything here is CUI-local.** ONNX models ship inside the wheel and
run on the CPU in this process. Nothing opens a socket. A hosted OCR
service — Azure Computer Vision, Textract, Cloud Vision — would be the
export ``cui-compliance-constraints §2a`` forbids, and is the reason
this is not one line of client code against an API.

**OCR output is a machine transcription, not the document's text, and
this module never lets the two be confused.** That distinction is the
whole point in a tool sold on auditability. A native text layer is what
the author wrote; an OCR result is a statistical guess about pixels,
and it misreads 8 as 3, 1 as 7, and rules as minus signs. A model shown
"$1,258,000" that was really "$1,253,000" will cite it as fact and be
wrong with a citation attached — which is worse than not reading the
page at all. Callers get the text **and** the flag, and every surface
that renders it is expected to say so.

The dependencies are optional. Absent, :func:`ocr_available` returns
False and the caller reports that the page needs OCR rather than
crashing — the same posture ``pptx.py`` takes toward ``python-pptx``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_RENDER_SCALE = 2.0
"""Rasterisation scale passed to pypdfium2.

A PDF point is 1/72 inch, so scale 2.0 is ~144 DPI. Below ~120 DPI
recognition of small tabular figures degrades sharply, and cost rises
with the square of this number — 3.0 is over twice the pixels of 2.0
for a marginal gain on ordinary business documents. Raise it for a
poor fax, not by default.
"""


@dataclass(frozen=True, slots=True)
class OcrResult:
    """Text recovered from one page image, and how much to trust it.

    ``confidence`` is the mean of the engine's per-line scores, or None
    when the engine returned none. It is reported rather than acted on:
    a threshold here would silently drop the page, and a silently
    dropped page is the failure mode this whole package is written
    against.
    """

    text: str
    line_count: int
    confidence: float | None


class OcrUnavailableError(RuntimeError):
    """OCR was asked for and its dependencies are not installed."""


def ocr_available() -> bool:
    """True when both halves of the OCR path can be imported.

    Both are required and they fail independently — a tree with
    ``rapidocr`` but no ``pypdfium2`` can recognise an image it has no
    way to produce. Checking them together stops that reading as
    "OCR works" right up until a scanned page arrives.
    """
    try:
        import pypdfium2  # noqa: F401
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


_ENGINE = None


def _engine():  # noqa: ANN202 - third-party type, lazily imported
    """The recognition engine, built once per process.

    Construction loads the ONNX models and costs roughly a second.
    Doing it per page would dominate the run on a long scan.
    """
    global _ENGINE
    if _ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise OcrUnavailableError(
                "OCR requires the 'rapidocr-onnxruntime' package, which is "
                "not installed in this runtime. Install it with: "
                "pip install rapidocr-onnxruntime pypdfium2"
            ) from exc
        _ENGINE = RapidOCR()
    return _ENGINE


def ocr_pdf_page(
    path: Path | str, page_index: int, *, scale: float = DEFAULT_RENDER_SCALE
) -> OcrResult:
    """Rasterise one PDF page and read it.

    ``page_index`` is zero-based, matching ``pypdf``'s own indexing, so
    a caller looping pages does not have to translate between two
    conventions and get it wrong once.
    """
    try:
        import numpy as np
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise OcrUnavailableError(
            "OCR requires the 'pypdfium2' package, which is not installed "
            "in this runtime. Install it with: "
            "pip install rapidocr-onnxruntime pypdfium2"
        ) from exc

    document = pdfium.PdfDocument(str(path))
    try:
        image = document[page_index].render(scale=scale).to_pil()
    finally:
        # pypdfium2 holds a native handle. Leaking it on a long scan
        # exhausts file descriptors well before it exhausts memory, and
        # the error when it does names neither this module nor the PDF.
        document.close()

    raw, _ = _engine()(np.array(image))
    lines = list(raw or ())

    text = "\n".join(str(line[1]) for line in lines)
    scores = [float(line[2]) for line in lines if len(line) > 2]
    confidence = sum(scores) / len(scores) if scores else None

    return OcrResult(text=text, line_count=len(lines), confidence=confidence)


__all__ = [
    "DEFAULT_RENDER_SCALE",
    "OcrResult",
    "OcrUnavailableError",
    "ocr_available",
    "ocr_pdf_page",
]
