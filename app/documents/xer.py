"""Primavera P6 XER reader.

XER is Primavera's tab-delimited text export. The grammar is small:

* ``ERMHDR`` — one header record: export version, date, project, user,
  database, module, currency.
* ``%T<TAB>TABLE_NAME`` — begins a table.
* ``%F<TAB>col<TAB>col…`` — that table's column names.
* ``%R<TAB>val<TAB>val…`` — one row.
* ``%E`` — end of export.

Three things routinely break naive readers, and each is handled here:

1. **Embedded newlines.** Free-text columns (``TASKMEMO.memo_text``,
   activity notebook entries) contain literal line breaks. A continuation
   line does not begin with a ``%`` token, so it is appended to the
   previous row's final field rather than dropped or mistaken for a new
   record. Dropping them silently truncates exactly the narrative fields
   a forensic reader cares about.
2. **Encoding.** P6 writes Windows-1252 far more often than UTF-8.
   Decoding is attempted UTF-8 first, then Windows-1252, then UTF-8 with
   replacement so a single bad byte cannot fail an otherwise good export.
3. **Ragged rows.** A row may carry fewer or more values than its ``%F``
   header declares. Short rows are padded, long rows keep their overflow
   under a synthetic column name, and either case raises a warning rather
   than an exception.

No network, no subprocess, no temporary files. Per
``cui-compliance-constraints §2a`` the parsed content inherits the
source file's classification; per §2d this module logs nothing.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from app.documents.base import (
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    MalformedDocumentError,
)

DEFAULT_MAX_ROWS_PER_TABLE: int | None = None
"""Rows per table rendered. ``None`` means every one of them.

**Operator ruling 2026-09-22: uncapped.** Was 200. The analyst met the
spreadsheet equivalent of this bound on a real working file and lost
data to it, so every extraction cap in this package was removed at the
same time rather than one at a time. It stays a parameter: a caller
that wants a bound can set one, and a bound that is set still announces
itself.
"""
"""Rows rendered per table in the text projection.

A real IMS carries tens of thousands of TASK rows. Rendering them all
into a prompt is both useless and actively harmful: it displaces the
computed metrics that a model should be reasoning over. The structured
:attr:`XerDocument.tables` is not truncated — only the text projection
is — so deterministic code still sees every row.
"""

HEADER_TOKEN = "ERMHDR"
TABLE_TOKEN = "%T"
FIELDS_TOKEN = "%F"
ROW_TOKEN = "%R"
END_TOKEN = "%E"

_RECORD_TOKENS = frozenset({TABLE_TOKEN, FIELDS_TOKEN, ROW_TOKEN, END_TOKEN})

_HEADER_FIELDS = (
    "export_version",
    "export_date",
    "project_name",
    "user_login",
    "user_name",
    "database",
    "module",
    "currency",
)


@dataclass(slots=True)
class XerTable:
    """One ``%T`` table: its declared columns and its rows."""

    name: str
    columns: tuple[str, ...] = ()
    rows: list[tuple[str, ...]] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    def as_dicts(self) -> Iterator[dict[str, str]]:
        """Yield each row keyed by column name.

        Columns absent from a short row are omitted rather than filled
        with a sentinel, so a caller can tell "not present in the export"
        apart from "present and empty".
        """
        for row in self.rows:
            yield {col: val for col, val in zip(self.columns, row, strict=False)}


@dataclass(slots=True)
class XerDocument:
    """Structured result of reading one XER file.

    This is the surface deterministic code should consume. The text
    projection built by :class:`XerExtractor` is for model prompts only.
    """

    header: dict[str, str] = field(default_factory=dict)
    tables: dict[str, XerTable] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def table_names(self) -> tuple[str, ...]:
        return tuple(self.tables)

    def table(self, name: str) -> XerTable | None:
        return self.tables.get(name.upper())


def _decode(raw: bytes) -> tuple[str, str]:
    """Decode XER bytes, returning (text, encoding_used).

    P6 exports are usually Windows-1252. UTF-8 is tried first because a
    valid UTF-8 decode is unambiguous; Windows-1252 will "succeed" on
    almost any byte sequence and would mangle genuine UTF-8 content.
    """
    for encoding in ("utf-8", "cp1252"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8/replace"


def parse_xer_text(text: str) -> XerDocument:
    """Parse XER source text into an :class:`XerDocument`."""
    document = XerDocument()
    current: XerTable | None = None
    saw_any_record = False

    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r")
        if not line:
            continue

        parts = line.split("\t")
        token = parts[0]

        if token == HEADER_TOKEN:
            saw_any_record = True
            values = parts[1:]
            document.header = {
                name: values[index] if index < len(values) else ""
                for index, name in enumerate(_HEADER_FIELDS)
            }
            continue

        if token == TABLE_TOKEN:
            saw_any_record = True
            name = parts[1].strip().upper() if len(parts) > 1 else ""
            if not name:
                document.warnings.append("A %T record declared no table name.")
                current = None
                continue
            current = XerTable(name=name)
            document.tables[name] = current
            continue

        if token == FIELDS_TOKEN:
            saw_any_record = True
            if current is None:
                document.warnings.append("A %F record appeared before any %T record.")
                continue
            current.columns = tuple(part.strip() for part in parts[1:])
            continue

        if token == ROW_TOKEN:
            saw_any_record = True
            if current is None:
                document.warnings.append("A %R record appeared before any %T record.")
                continue
            current.rows.append(tuple(parts[1:]))
            continue

        if token == END_TOKEN:
            saw_any_record = True
            continue

        # Not a record token: a continuation of the previous row's final
        # field, which held an embedded newline.
        if token not in _RECORD_TOKENS:
            if current is not None and current.rows:
                previous = current.rows[-1]
                if previous:
                    merged = (*previous[:-1], f"{previous[-1]}\n{line}")
                else:
                    merged = (line,)
                current.rows[-1] = merged
            continue

    if not saw_any_record:
        raise MalformedDocumentError(
            "No XER records found. The file contains no ERMHDR, %T, %F, "
            "%R, or %E record, so it is not a Primavera XER export."
        )

    _record_ragged_rows(document)
    return document


def _record_ragged_rows(document: XerDocument) -> None:
    """Pad short rows, name overflow columns, and warn about both."""
    for table in document.tables.values():
        if not table.columns:
            if table.rows:
                document.warnings.append(
                    f"Table {table.name} carries {table.row_count} rows but "
                    f"declared no %F column header; values are positional only."
                )
            continue

        width = len(table.columns)
        short = 0
        longest = width

        for index, row in enumerate(table.rows):
            if len(row) < width:
                short += 1
                table.rows[index] = (*row, *("",) * (width - len(row)))
            elif len(row) > width:
                longest = max(longest, len(row))

        if short:
            document.warnings.append(
                f"Table {table.name}: {short} row(s) had fewer values than "
                f"its {width} declared columns and were padded."
            )
        if longest > width:
            extra = tuple(f"_overflow_{n}" for n in range(1, longest - width + 1))
            table.columns = (*table.columns, *extra)
            document.warnings.append(
                f"Table {table.name}: at least one row carried more values "
                f"than its {width} declared columns; {len(extra)} overflow "
                f"column(s) were synthesized."
            )


def _render_table(table: XerTable, max_rows: int | None) -> tuple[str, bool]:
    """Render a table as delimited text. Returns (text, was_truncated)."""
    lines: list[str] = []
    if table.columns:
        lines.append(" | ".join(table.columns))
    shown = table.rows[:max_rows]
    for row in shown:
        lines.append(" | ".join(row))
    truncated = table.row_count > len(shown)
    if truncated:
        lines.append(
            f"[{table.row_count - len(shown)} further row(s) of "
            f"{table.row_count} not rendered]"
        )
    return "\n".join(lines), truncated


class XerExtractor(DocumentExtractor):
    """Reads a Primavera P6 ``.xer`` export into labelled text."""

    extensions = (".xer",)
    kind = "p6-xer"

    def __init__(
        self, max_rows_per_table: int | None = DEFAULT_MAX_ROWS_PER_TABLE
    ) -> None:
        self._max_rows = max_rows_per_table

    def extract(self, path: Path) -> ExtractedDocument:
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise MalformedDocumentError(
                f"Could not read {path.name}: {type(exc).__name__}."
            ) from exc

        text, encoding = _decode(raw)
        document = parse_xer_text(text)

        sections: list[DocumentSection] = []
        warnings = list(document.warnings)

        if document.header:
            header_text = "\n".join(
                f"{key}: {value}" for key, value in document.header.items() if value
            )
            sections.append(
                DocumentSection(label="XER export header", text=header_text)
            )

        for name, table in document.tables.items():
            rendered, truncated = _render_table(table, self._max_rows)
            if truncated:
                warnings.append(
                    f"Table {name}: only the first {self._max_rows} of "
                    f"{table.row_count} rows were rendered into text."
                )
            sections.append(
                DocumentSection(
                    label=f"XER table {name}",
                    text=rendered,
                    row_count=table.row_count,
                )
            )

        metadata: dict[str, str] = {
            "encoding": encoding,
            "table_count": str(len(document.tables)),
            "total_rows": str(sum(t.row_count for t in document.tables.values())),
        }
        metadata.update(
            {f"header_{k}": v for k, v in document.header.items() if v}
        )

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata=metadata,
            warnings=tuple(warnings),
        )

    def read_structured(self, path: Path) -> XerDocument:
        """Parse to the structured form, bypassing the text projection.

        Deterministic consumers use this. It applies no row limit —
        truncation exists to protect a model's context window, not to
        withhold data from code.
        """
        text, _ = _decode(path.read_bytes())
        return parse_xer_text(text)


def iter_activity_rows(document: XerDocument) -> Iterator[dict[str, str]]:
    """Yield TASK rows as dicts, or nothing when the export has no TASK table.

    Convenience for the common case. Returning an empty iterator for a
    missing table rather than raising keeps a caller from having to
    distinguish "no activities" from "no TASK table" before it has a
    reason to care.
    """
    table = document.table("TASK")
    if table is None:
        return
    yield from table.as_dicts()


def summarize(document: XerDocument) -> Sequence[str]:
    """One human-readable line per table, largest first."""
    ordered = sorted(
        document.tables.values(), key=lambda t: t.row_count, reverse=True
    )
    return [f"{table.name}: {table.row_count} row(s)" for table in ordered]


__all__ = [
    "DEFAULT_MAX_ROWS_PER_TABLE",
    "XerDocument",
    "XerExtractor",
    "XerTable",
    "iter_activity_rows",
    "parse_xer_text",
    "summarize",
]
