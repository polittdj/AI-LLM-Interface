"""What a workbook's own XML states about a formula's cached result.

``openpyxl`` is asked one question by :mod:`app.documents.xlsx` — *what
value did Excel last store in this formula cell?* — and for one answer
it cannot tell two different files apart. Its cell parser reads the
stored value as ``element.findtext(VALUE_TAG, None) or None``, so an
empty ``<v></v>`` becomes ``None``: exactly what a cell with **no**
stored value becomes. Under ``data_only=True`` the extractor therefore
receives ``None`` both for

* a formula that was never calculated — the value is unknown; and
* a formula that *was* calculated and whose result is the empty
  string, the ordinary ``=IF(H15="","",H15*I15)`` — the value is
  known, and it is blank.

**Reported 2026-09-23 against the operator's cost submission:** one
formula cell per BOE narrative sheet, the same template cell on every
sheet, flagged "no cached result" with the remedy "open the workbook in
Excel and re-save it". If those cells hold a calculated blank, the
remedy cannot work: a re-save stores the same blank, and the analyst
re-uploads into the same warning indefinitely.

The rule, :attr:`StoredResult.is_calculated_blank`
-------------------------------------------------
A cell's ``t`` attribute declares the type of its stored result, and its
``<v>`` element holds it. **A formula cell is read as a calculated blank
only when all four hold:**

1. ``t`` is exactly ``"str"``;
2. a ``<v>`` element is present and its text is empty (``<v/>`` and
   ``<v></v>`` alike; whitespace is not empty);
3. there is no inline ``<is>`` element; and
4. the workbook does not declare its stored results untrustworthy —
   no ``fullCalcOnLoad`` or ``forceFullCalc``, not ``calcMode="manual"``,
   not ``calcCompleted="0"``, and exactly one ``calcPr``
   (:meth:`WorkbookXmlProbe.calculation_distrust`).

Everything else that read empty stays reported as uncached.

**The rule is the third one this module has had, and each of the first
two was broken by evidence, not argument.** The first keyed on a string
type alone; review found Apache POI 3.17/4.0.1 ``XSSFCell.setFormula``
ending ``if(_cell.isSetV()) { _cell.unsetV(); }`` without touching
``t``, leaving a string type over **no** value element on a formula
nobody evaluated. The second required the value element; a six-agent
survey of producers then measured excelize, XlsxWriter's array path,
``rust_xlsxwriter``'s ``set_formula_result_default("")``, POI SXSSF,
NPOI and the Open XML SDK all writing ``t="str"`` on formulas they never
computed — with a present empty ``<v>`` in several. What separates them
from Excel is condition 4: **across about 1.52 million formula cells in
the Apache POI (via NPOI's mirror), ClosedXML, Open XML SDK and EPPlus
test corpora, the 398 cells of shape ``t="str"`` + empty ``<v/>`` sat in
15 files, 14 of whose properties name Excel, none of which declares
``fullCalcOnLoad`` or manual calculation — while openpyxl, XlsxWriter,
rust_xlsxwriter and EPPlus declare ``fullCalcOnLoad`` by default.** Zero
cells in that corpus paired an empty ``<v>`` with no type. The survey
was run by this session's research agents; the 398, the 15, the absent
flags and the zero were then re-counted by an independent script
(1,519,190 formula cells by that count, 1,519,166 by the agents' — they
de-duplicate differently). ``HANDOFF.md §8.1ag``.

**Residual false negatives, stated rather than claimed away.** A caller
that supplies ``""`` as the result of a formula it never evaluated —
POI ``setCellValue("")``, NPOI ``SetCellValue("")``, an Open XML SDK
caller — writes bytes identical to a computed blank, in a workbook that
declares nothing. So does ClosedXML with ``EvaluateFormulasBeforeSaving``
re-saving an NPOI file whose formula cells kept a stale ``t="s"``: it
re-emits them as ``t="str"`` + ``<v></v>`` (the survey's re-verification,
2026-09-23). No rule over the file can separate these. Those cells
render blank; before this module they were marked uncached.

**Two readings must agree before a cell is cleared.** This module reads
the XML itself and ``openpyxl`` reads it independently; if they
disagree about *which* cell they are looking at — an odd row number, a
foreign namespace, a nested element, a duplicated sheet name, all of
which a second review reproduced in crafted files — the probe could
classify one cell and the extractor clear another. So
:class:`StoredResult` carries the formula text it read, and the
extractor clears a cell only when that text equals, exactly, the
formula ``openpyxl`` read at the same coordinate. A shared-formula
child stores no text to compare and is cleared on the rule alone.

Measured 2026-09-23, in this repository's container:

* ``openpyxl`` 3.1.5 writes an uncalculated formula as
  ``<c r="J16"><f>H15*2</f><v></v></c>`` — **no** ``t``, and a value
  element present but empty (spelled ``<v />`` when ``lxml`` is absent);
* ``XlsxWriter`` 3.2.9 writes a formula given the value ``""`` as
  ``<v></v>`` with **no** ``t`` — its source says the blank is there
  "to force recalc in some third party apps" — writes ``<v>0</v>`` with
  no ``t`` for every formula it did not compute, and ``t="str"`` for a
  non-empty text result.

**What is not measured.** Microsoft Excel was not run. Its shape is
inferred from corpus files whose last writer is inferred from metadata
a round-tripper can preserve. **A cell this module cannot classify is
left exactly as before — reported as uncached**, and every probe
failure — unreadable part, refused declaration, parse fault, ambiguous
address — falls back the same way (``HANDOFF.md §8.1aa`` chose that
direction on purpose).

Parsing
-------
Every part is read with ``pyexpat`` handlers and no tree. **A DOCTYPE or
an entity declaration aborts the parse**, in whatever encoding the part
declares: the first draft refused them with a byte search for
``<!DOCTYPE``, which a UTF-16 part walks straight past while expat
decodes it and expands its entities. No legitimate part of a workbook
declares either. Per ``cui-compliance-constraints §2d`` nothing is
logged.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from xml.parsers import expat

from app.reconcile import column_letter

SMALL_PART_LIMIT_BYTES = 16 * 1024 * 1024
"""Largest workbook or relationship part read whole.

These parts name sheets; real ones are kilobytes. One past this bound is
not a document this module needs to understand, and declining to read
it only leaves the affected cells reported as uncached.
"""

PROPERTIES_PART_LIMIT_BYTES = 64 * 1024
"""Largest ``docProps/app.xml`` read. Real ones are around a kilobyte."""

PRODUCER_NAME_LIMIT = 80
"""Characters of the claimed application name repeated to the analyst.

The name is text the file's author chose. Unbounded, a crafted workbook
could put megabytes into a warning; review of the first draft measured
it copied into every sheet's warning.
"""

_READ_CHUNK_BYTES = 64 * 1024
_REFERENCE = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d+)$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class _Refused(Exception):
    """The part declared a DOCTYPE or an entity."""


class _Enough(Exception):
    """Every requested cell has been seen; stop reading."""


_MAIN_NAMESPACES = frozenset(
    {
        "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "http://purl.oclc.org/ooxml/spreadsheetml/main",
    }
)
"""Transitional and Strict SpreadsheetML. Elements outside these are not
cells, rows or values, whatever their local name says — openpyxl
matches on the qualified name, and a probe that matched on the local
name alone read a foreign ``<x:v/>`` as the cell's value (review)."""

_RELATIONSHIP_NAMESPACES = frozenset(
    {
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        "http://purl.oclc.org/ooxml/officeDocument/relationships",
    }
)


def _split(name: str) -> tuple[str, str]:
    """``"namespace local"`` -> ``(namespace, local)``; no namespace -> ``("", name)``."""
    namespace, _, local = name.rpartition(" ")
    return namespace, local


def _local(name: str) -> str:
    """An element or attribute name without its namespace."""
    return _split(name)[1]


def _row_number(stated: str) -> int | None:
    """A ``<row r>`` value parsed exactly as openpyxl parses it, or None.

    ``int()`` and then ``float().is_integer()`` — so ``"3.0"``, ``" 3"``
    and ``"+3"`` are row 3 to openpyxl. The first draft accepted only
    ``str.isdigit()`` and counted past anything else, which put the next
    row's cell at this row's coordinate (review, reproduced).
    """
    try:
        return int(stated)
    except ValueError:
        pass
    try:
        value = float(stated)
    except ValueError:
        return None
    return int(value) if value.is_integer() else None


def _coordinate(reference: str) -> tuple[int, int] | None:
    """A cell ``r`` as ``(row, 0-based column)``, parsed as openpyxl parses it.

    ``openpyxl.utils.cell.coordinate_to_tuple`` splits at the first
    digit, looks the letters up in a table of upper-case column names,
    and ``int()``s the rest — so ``"C1 "`` is C1 to it while a strict
    pattern rejects it (review). None where openpyxl would fail.
    """
    split = next((i for i, ch in enumerate(reference) if ch.isdigit()), None)
    if not split:
        return None
    letters, digits = reference[:split], reference[split:]
    if not (1 <= len(letters) <= 3 and letters.isascii() and letters.isupper()):
        return None
    try:
        row = int(digits)
    except ValueError:
        return None
    index = 0
    for letter in letters:
        index = index * 26 + (ord(letter) - ord("A") + 1)
    return row, index - 1


def _resolve(source_part: str, target: str) -> str:
    """A relationship target as a zip member name.

    Targets are relative to the part that owns the relationship, unless
    they begin with ``/``, in which case they are package-absolute —
    ``openpyxl`` itself writes ``/xl/worksheets/sheet1.xml``.
    """
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(source_part), target))


def _relationships_part(part: str) -> str:
    return posixpath.join(
        posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels"
    )


def _parser(
    start: Callable[[str, dict[str, str]], None] | None = None,
    end: Callable[[str], None] | None = None,
    text: Callable[[str], None] | None = None,
) -> expat.XMLParserType:
    """An expat parser that refuses any DOCTYPE or entity declaration.

    Handlers receive the qualified name, ``"namespace local"``.
    """

    def refuse(*_args: object) -> None:
        raise _Refused

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.StartDoctypeDeclHandler = refuse
    # Redundant by construction — an entity can only be declared inside
    # a DOCTYPE, which the line above already refuses — and kept as the
    # second of two locks. Mutation-testing it alone is an equivalent
    # mutant, recorded as such in HANDOFF.md §8.1ag.
    parser.EntityDeclHandler = refuse
    if start is not None:
        parser.StartElementHandler = start
    if end is not None:
        parser.EndElementHandler = end
    if text is not None:
        parser.CharacterDataHandler = text
    return parser


@dataclass(frozen=True, slots=True)
class StoredResult:
    """What one formula cell's XML declares about its cached result.

    ``value`` is the text of the ``<v>`` element, ``""`` when the
    element is present and empty, and ``None`` when there is no ``<v>``
    at all — the distinction the first draft of this module ignored.
    ``formula`` is the text of the cell's ``<f>``, for the extractor to
    compare with what ``openpyxl`` read at the same coordinate; it is
    empty for a shared-formula child, which stores none.
    """

    declared_type: str
    value: str | None
    inline: bool = False
    formula: str = ""

    @property
    def is_calculated_blank(self) -> bool:
        """Conditions 1–3 of the module rule; the probe applies condition 4."""
        return self.declared_type == "str" and self.value == "" and not self.inline

    def agrees_with(self, read_by_openpyxl: object) -> bool:
        """Is this the cell ``openpyxl`` read? See the module docstring.

        ``openpyxl`` gives ``"=" + text`` for a plain or shared-master
        formula and an ``ArrayFormula`` whose ``text`` is the same for an
        array one; a shared child is translated from its master, so its
        text cannot be compared and only its being a formula is.
        """
        if not self.formula:
            return True
        text = read_by_openpyxl
        if not isinstance(text, str):
            text = getattr(read_by_openpyxl, "text", None)
        return isinstance(text, str) and text == "=" + self.formula


class WorkbookXmlProbe:
    """Reads a workbook's parts directly, beneath ``openpyxl``.

    Opened lazily by the extractor, and only when a sheet has a formula
    cell that read as empty — a workbook with no such cell never pays
    for a third look at its bytes. Every method degrades to "nothing
    known" rather than raising: a failed diagnosis must not cost the
    analyst the document, the rule ``_open_formula_pass`` set first.
    """

    def __init__(self, path: Path | str) -> None:
        self._archive = zipfile.ZipFile(path)
        self._sheet_parts: dict[str, str] | None = None
        self._calculation: list[dict[str, str]] = []
        self._producer: str | None = None
        self._producer_read = False

    def close(self) -> None:
        self._archive.close()

    def __enter__(self) -> WorkbookXmlProbe:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- small parts ------------------------------------------------------

    def _scan_small(
        self,
        name: str,
        limit: int,
        start: Callable[[str, dict[str, str]], None] | None = None,
        end: Callable[[str], None] | None = None,
        text: Callable[[str], None] | None = None,
    ) -> bool:
        """Parse one small part whole. False if it is absent, oversized or refused."""
        try:
            info = self._archive.getinfo(name)
            if info.file_size > limit:
                return False
            with self._archive.open(info) as handle:
                data = handle.read(limit + 1)
            if len(data) > limit:
                return False
            _parser(start, end, text).Parse(data, True)
        except Exception:  # noqa: BLE001 - never raises, by contract
            # Absent (KeyError), refused (_Refused), malformed
            # (ExpatError), or a damaged member — zlib.error and
            # EOFError included, which the first draft let escape.
            return False
        return True

    def _relationships(self, part: str) -> dict[str, tuple[str, str]]:
        """``Id`` -> (``Type``, resolved target) for one part's internal links."""
        found: dict[str, tuple[str, str]] = {}

        def start(name: str, attrs: dict[str, str]) -> None:
            if _local(name) != "Relationship" or attrs.get("TargetMode") == "External":
                return
            identity, target = attrs.get("Id"), attrs.get("Target")
            if identity and target:
                found[identity] = (attrs.get("Type", ""), _resolve(part, target))

        if not self._scan_small(_relationships_part(part), SMALL_PART_LIMIT_BYTES, start):
            return {}
        return found

    def _workbook_part(self) -> str | None:
        """The workbook part — only when the package agrees with itself.

        ``openpyxl`` finds the workbook through ``[Content_Types].xml``;
        the root relationship names it too. A package where the two
        disagree would send this probe to a different workbook than the
        one ``openpyxl`` read (review), so it gets no answer at all.
        """
        from_relationship = next(
            (
                target
                for kind, target in self._relationships("").values()
                if kind.endswith("/officeDocument")
            ),
            None,
        )
        declared: list[str] = []

        def start(name: str, attrs: dict[str, str]) -> None:
            kind = attrs.get("ContentType", "")
            if (
                _local(name) == "Override"
                and "spreadsheetml" in kind
                and kind.endswith(".main+xml")
            ):
                declared.append(attrs.get("PartName", "").lstrip("/"))

        self._scan_small("[Content_Types].xml", SMALL_PART_LIMIT_BYTES, start)
        if from_relationship and declared and from_relationship not in declared:
            return None
        return from_relationship or (declared[0] if len(declared) == 1 else "xl/workbook.xml")

    def sheet_parts(self) -> dict[str, str]:
        """Sheet name -> worksheet part, as the workbook itself links them.

        Resolved through the workbook's relationships rather than
        guessed from ``sheetN.xml``: nothing requires the Nth sheet to
        live in the Nth file. Only ``workbook/sheets/sheet`` elements in
        the SpreadsheetML namespace count, only their relationship-
        namespace ``id``, and a name that appears twice maps to nothing
        — ``openpyxl`` would read the first, a dictionary keeps the
        last, and a probe that guesses between them may read the wrong
        sheet's cells (review, reproduced for each).
        """
        if self._sheet_parts is not None:
            return self._sheet_parts
        self._sheet_parts = {}

        workbook = self._workbook_part()
        if workbook is None:
            return self._sheet_parts
        links = self._relationships(workbook)
        path: list[str] = []
        named: list[tuple[str, str]] = []
        calculation: list[dict[str, str]] = []

        def start(name: str, attrs: dict[str, str]) -> None:
            namespace, local = _split(name)
            path.append(local if namespace in _MAIN_NAMESPACES else "")
            if path == ["workbook", "calcPr"]:
                calculation.append(dict(attrs))
            elif path == ["workbook", "sheets", "sheet"]:
                identity = next(
                    (
                        value
                        for key, value in attrs.items()
                        if _split(key)[0] in _RELATIONSHIP_NAMESPACES
                        and _local(key) == "id"
                    ),
                    None,
                )
                if attrs.get("name") and identity:
                    named.append((attrs["name"], identity))

        def end(name: str) -> None:
            path.pop()

        if self._scan_small(workbook, SMALL_PART_LIMIT_BYTES, start, end):
            # A flag read before the scan failed is a flag from a part
            # this probe otherwise calls unreadable; believed only when
            # the whole part parsed (review, 2026-09-24).
            self._calculation = calculation
            counts: dict[str, int] = {}
            for sheet_name, _identity in named:
                counts[sheet_name] = counts.get(sheet_name, 0) + 1
            for sheet_name, identity in named:
                if counts[sheet_name] == 1 and identity in links:
                    self._sheet_parts[sheet_name] = links[identity][1]
        return self._sheet_parts

    def calculation_distrust(self) -> str | None:
        """Why the workbook says its own stored results are not to be trusted.

        ``fullCalcOnLoad`` and ``forceFullCalc`` ask the consumer to
        recalculate everything — the producer's own statement that its
        caches are not results. ``openpyxl``, ``XlsxWriter`` (automatic
        mode), ``rust_xlsxwriter`` and EPPlus write ``fullCalcOnLoad``
        by default, measured by this session's survey. Manual
        calculation means any stored result may be stale, and
        ``calcCompleted="0"`` says the last calculation did not finish.
        Only ``workbook/calcPr`` counts, and more than one is itself a
        reason — a second ``calcPr`` in an extension could otherwise
        erase the first's flag (review). None when the workbook declares
        none of these.
        """
        count, flags = self._calculation_flags()
        if count > 1:
            return "more than one calcPr"
        for flag in ("fullCalcOnLoad", "forceFullCalc"):
            if flags.get(flag) in ("1", "true"):
                return flag
        if flags.get("calcMode") == "manual":
            return "calcMode=manual"
        if flags.get("calcCompleted") in ("0", "false"):
            return "calcCompleted=0"
        return None

    def never_calculated(self) -> str | None:
        """Why the workbook says the application that wrote it never calculated it.

        A narrower question than :meth:`calculation_distrust`, asked
        about a **stored number** rather than an empty result. A
        formula cell that reads empty costs nothing to doubt, so every
        flag above withholds the calculated-blank reading. A formula
        cell that stores ``0`` is a figure the analyst will use, and
        doubting it withdraws that figure from the text and from the
        arithmetic — so only a declaration that the results were never
        produced at all justifies it:

        * ``fullCalcOnLoad``: the producer asks the consumer to
          calculate everything on opening. ``XlsxWriter`` 3.2.9 writes
          it by default and stores ``<v>0</v>`` for every formula it was
          given no result for — measured in this repository's container
          — and ``openpyxl`` writes it by default too. **It is the
          producer's own statement that its stored results are not
          results.**
        * more than one direct ``calcPr``: which flags apply is
          undecidable, and a second element could otherwise hide the
          first's (the reasoning :meth:`calculation_distrust` records).

        **Deliberately not here:** ``forceFullCalc`` — taken, from its
        name and the Open XML SDK's ``CalculationProperties
        .ForceFullCalculation``, to be what Excel's
        ``Workbook.ForceFullCalculation`` persists (an inference,
        ``HANDOFF.md §9``), which Microsoft documents as forced
        calculation mode — dependencies ignored and every sheet
        recalculated in full on each calculation — a setting on a
        workbook Excel *did* calculate; ``calcMode="manual"`` and
        ``calcCompleted="0"``,
        under which Excel stores the results it last computed, which may
        be stale but were produced. **Measured 2026-09-24, and left out
        knowingly:** ``XlsxWriter`` after ``set_calc_mode('manual')``
        still stores placeholder zeros and declares only
        ``calcMode="manual" calcOnSave="0"`` — a flag Excel also writes
        for a calculated workbook, so reading every zero under it as a
        placeholder would withdraw real figures from the large cost
        models most likely to be set to manual. LibreOffice 24.2.7.2
        keeps a XlsxWriter placeholder (the file claims to be Excel, so
        it is not recalculated on load) and exports it under a
        ``calcPr`` carrying no calculation flag at all; Apache POI 5.3.0
        SXSSF stores ``t="n"`` ``<v>0.0</v>`` and writes no ``calcPr``
        unless ``setForceFormulaRecalculation(true)`` adds
        ``fullCalcOnLoad="true"``, which this method then reads. A
        workbook that declares nothing leaves nothing to read.
        ``HANDOFF.md §8.1ah``.
        """
        count, flags = self._calculation_flags()
        if count > 1:
            return "more than one calcPr"
        if flags.get("fullCalcOnLoad") in ("1", "true"):
            return "fullCalcOnLoad"
        return None

    def _calculation_flags(self) -> tuple[int, dict[str, str]]:
        """How many direct ``workbook/calcPr`` elements there are, and the first's attributes.

        Values are stripped and lower-cased; attribute names are left
        as written, because SpreadsheetML attribute names are
        case-sensitive.
        """
        self.sheet_parts()
        flags = {
            key: value.strip().lower()
            for key, value in (self._calculation[0] if self._calculation else {}).items()
        }
        return len(self._calculation), flags

    def producer(self) -> str | None:
        """The application ``docProps/app.xml`` names, if it names one.

        A claim by the file, not a fact about it: ``XlsxWriter`` writes
        ``Microsoft Excel`` here, measured. Reported as what the file
        *says*, never as what produced it — read once, stripped of
        control characters, and cut to :data:`PRODUCER_NAME_LIMIT`.
        """
        if self._producer_read:
            return self._producer
        self._producer_read = True

        depth: list[str] = []
        collected: list[str] = []

        def start(name: str, attrs: dict[str, str]) -> None:
            depth.append(_local(name))

        def end(name: str) -> None:
            depth.pop()

        def text(data: str) -> None:
            # Only the top-level <Application>, directly under the root.
            if len(depth) == 2 and depth[-1] == "Application":
                collected.append(data)

        if not self._scan_small(
            "docProps/app.xml", PROPERTIES_PART_LIMIT_BYTES, start, end, text
        ):
            return None
        cleaned = " ".join(_CONTROL.sub(" ", "".join(collected)).split())
        if len(cleaned) > PRODUCER_NAME_LIMIT:
            cleaned = cleaned[: PRODUCER_NAME_LIMIT - 1] + "…"
        self._producer = cleaned or None
        return self._producer

    # -- the one question ------------------------------------------------

    def result_types(
        self, sheet_name: str, coordinates: Iterable[str]
    ) -> dict[str, StoredResult]:
        """What the worksheet XML declares for each named formula cell.

        Returns ``coordinate -> StoredResult`` for every requested
        coordinate the XML shows, unambiguously, to be a formula cell.
        A coordinate absent from the result could not be classified and
        must be treated as before. Returns nothing at all when the
        workbook declares its stored results untrustworthy.

        **Addressed as openpyxl addresses it**, because the answer has
        to be about the cell openpyxl read: only ``sheetData/row/c`` in
        the SpreadsheetML namespace; the row from ``<row r>`` parsed as
        openpyxl parses it (or counted); the column from the cell's own
        ``r``, or counted over *every* child of the row, as openpyxl
        counts; and ``f``, ``v`` and ``is`` only as direct children of
        the cell. A cell whose ``r`` names another row, a coordinate
        seen twice, and a value-like element in a foreign namespace are
        contradictions, and are left unclassified. A row number openpyxl
        itself would reject ends classification of the sheet.

        Streams the part and stops at the end of the last row holding a
        requested cell, so a flagged cell near the top of a large sheet
        costs a few kilobytes of reading rather than the whole sheet.
        """
        wanted = {coordinate.upper() for coordinate in coordinates}
        part = self.sheet_parts().get(sheet_name)
        if not wanted or part is None or self.calculation_distrust() is not None:
            return {}
        last_row = max(
            (int(match.group(2)) for match in map(_REFERENCE.match, wanted) if match),
            default=0,
        )

        found: dict[str, StoredResult] = {}
        ambiguous: set[str] = set()
        path: list[str] = []
        state: dict[str, object] = {"row": 0, "column": -1, "cell": None}
        cell: dict[str, object] = {}
        text_of: dict[str, list[str]] = {"f": [], "v": []}
        capturing: list[str] = []

        def start(name: str, attrs: dict[str, str]) -> None:
            namespace, local = _split(name)
            main = namespace in _MAIN_NAMESPACES
            parent = path[-1] if path else ""
            depth = len(path)
            path.append(local if main else "")

            if main and local == "row" and parent == "sheetData":
                stated = attrs.get("r")
                if stated is None:
                    state["row"] = int(state["row"]) + 1
                else:
                    number = _row_number(stated)
                    if number is None:
                        raise _Enough
                    state["row"] = number
                state["column"] = -1
                return

            if parent == "row" and depth >= 2 and path[-3] == "sheetData":
                # openpyxl parses *every* child of <row> as a cell: any
                # child's ``r`` sets its column counter, and any child
                # without one advances it (review, reproduced).
                stated = attrs.get("r")
                parsed = _coordinate(stated) if stated is not None else None
                if parsed is not None:
                    state["column"] = parsed[1]
                    conflict = parsed[0] != state["row"]
                else:
                    state["column"] = int(state["column"]) + 1
                    conflict = stated is not None
                if main and local == "c":
                    state["cell"] = f"{column_letter(int(state['column']))}{state['row']}"
                    cell.clear()
                    cell.update(
                        type=attrs.get("t", "n"),
                        formula=False,
                        formula_text=None,
                        value=None,
                        inline=False,
                        conflict=conflict,
                        foreign=False,
                    )
                return

            if parent == "c" and state["cell"] is not None and path[-3] == "row":
                if not main:
                    if local in ("f", "v", "is"):
                        cell["foreign"] = True
                    return
                if local == "f":
                    if not cell["formula"]:
                        cell["formula"] = True
                        text_of["f"].clear()
                        capturing.append("f")
                elif local == "v":
                    if cell["value"] is None:
                        text_of["v"].clear()
                        capturing.append("v")
                elif local == "is":
                    cell["inline"] = True
                return

            if capturing:
                # An element nested inside <f> or <v> splits openpyxl's
                # ``.text`` from its tail. Rather than model that, the
                # cell is left unclassified. A redundant lock: the formula
                # cross-check already rejects every mismatch this could
                # cause, so deleting it alone is an equivalent mutant.
                capturing.append("")
                cell["foreign"] = True

        def end(name: str) -> None:
            local = path.pop()
            if capturing:
                kind = capturing.pop()
                if kind == "f" and cell.get("formula_text") is None:
                    cell["formula_text"] = "".join(text_of["f"])
                elif kind == "v" and cell.get("value") is None:
                    cell["value"] = "".join(text_of["v"])
                if kind:
                    return
            if local == "c" and path and path[-1] == "row" and state["cell"] is not None:
                coordinate = str(state["cell"])
                state["cell"] = None
                if coordinate not in wanted or not cell.get("formula"):
                    return
                if (
                    cell["conflict"]
                    or cell["foreign"]
                    or coordinate in found
                    or coordinate in ambiguous
                ):
                    ambiguous.add(coordinate)
                    found.pop(coordinate, None)
                    return
                found[coordinate] = StoredResult(
                    str(cell["type"]),
                    cell["value"],  # type: ignore[arg-type]
                    bool(cell["inline"]),
                    str(cell["formula_text"] or ""),
                )
            elif local == "row" and path and path[-1] == "sheetData":
                if int(state["row"]) >= last_row:
                    raise _Enough

        def text(data: str) -> None:
            if capturing and capturing[-1] in text_of:
                text_of[capturing[-1]].append(data)

        parser = _parser(start, end, text)
        try:
            with self._archive.open(part) as handle:
                while True:
                    chunk = handle.read(_READ_CHUNK_BYTES)
                    parser.Parse(chunk, not chunk)
                    if not chunk:
                        break
        except _Enough:
            pass
        except _Refused:
            # A part that declares a DOCTYPE is not trusted for anything,
            # including what was classified before the declaration.
            return {}
        except Exception:  # noqa: BLE001 - never raises, by contract
            # What was classified before the fault is still true; the
            # rest stays reported as uncached. zlib.error and EOFError
            # from a damaged member land here too (review).
            pass

        return {cell: result for cell, result in found.items() if cell not in ambiguous}


__all__ = [
    "PRODUCER_NAME_LIMIT",
    "PROPERTIES_PART_LIMIT_BYTES",
    "SMALL_PART_LIMIT_BYTES",
    "StoredResult",
    "WorkbookXmlProbe",
]
