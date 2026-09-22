"""Primavera P6 XML (PMXML) and Microsoft Project XML reader.

A ``.xml`` handed to a scheduling tool is ambiguous: it may be a
Primavera PMXML export (root ``APIBusinessObjects``, Oracle namespace)
or a Microsoft Project XML save (root ``Project``, Microsoft namespace).
Guessing wrong produces an empty extraction that looks like an empty
schedule, so the dialect is detected from the root element and recorded
in metadata rather than assumed.

Security posture. Analyst-supplied XML is untrusted input, and
:mod:`xml.etree.ElementTree` is not hardened against entity-expansion
attacks. Two guards run before any parsing:

* A ``DOCTYPE`` declaration is refused outright. Internal entity
  definitions are the mechanism behind billion-laughs expansion, and a
  legitimate P6 or MSP export never carries one.
* A byte ceiling is enforced, so a pathologically large file fails with
  a clear message instead of exhausting memory.

External entity resolution is already off by default in the standard
library's parser, which closes the XXE path on its own.

No network, no subprocess. Per ``cui-compliance-constraints §2a`` the
extracted content inherits the source file's classification; per §2d
this module logs nothing.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from app.documents.base import (
    DocumentExtractor,
    DocumentSection,
    ExtractedDocument,
    MalformedDocumentError,
)

DEFAULT_MAX_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_ELEMENTS_PER_GROUP: int | None = None
"""Elements per group rendered. ``None`` means every one of them.

**Operator ruling 2026-09-22: uncapped.** Was 200. The analyst met the
spreadsheet equivalent of this bound on a real working file and lost
data to it, so every extraction cap in this package was removed at the
same time rather than one at a time. It stays a parameter: a caller
that wants a bound can set one, and a bound that is set still announces
itself.
"""

_DOCTYPE_RE = re.compile(rb"<!DOCTYPE", re.IGNORECASE)
_NAMESPACE_RE = re.compile(r"^\{[^}]*\}")

P6_NAMESPACE_HINT = "primavera"
MSP_NAMESPACE_HINT = "schemas.microsoft.com/project"

DIALECT_P6 = "p6-pmxml"
DIALECT_MSP = "msproject-xml"
DIALECT_UNKNOWN = "unknown-xml"

#: Elements worth rendering as their own labelled group, per dialect.
_GROUPS: dict[str, tuple[str, ...]] = {
    DIALECT_P6: ("Project", "WBS", "Activity", "Relationship", "Resource", "Calendar"),
    DIALECT_MSP: ("Task", "Resource", "Assignment", "Calendar"),
}


@dataclass(frozen=True, slots=True)
class XmlDialect:
    """Which schedule XML dialect a document is, and how that was decided."""

    dialect: str
    root_tag: str
    namespace: str

    @property
    def is_recognized(self) -> bool:
        return self.dialect != DIALECT_UNKNOWN


def _strip_namespace(tag: str) -> str:
    """Return a tag without its ``{namespace}`` prefix."""
    return _NAMESPACE_RE.sub("", tag)


def _namespace_of(tag: str) -> str:
    match = _NAMESPACE_RE.match(tag)
    return match.group(0)[1:-1] if match else ""


def detect_dialect(root: ET.Element) -> XmlDialect:
    """Identify the dialect from the root element and its namespace."""
    root_tag = _strip_namespace(root.tag)
    namespace = _namespace_of(root.tag)
    lowered = namespace.lower()

    if root_tag == "APIBusinessObjects" or P6_NAMESPACE_HINT in lowered:
        dialect = DIALECT_P6
    elif MSP_NAMESPACE_HINT in lowered:
        dialect = DIALECT_MSP
    elif root_tag == "Project":
        # An MSP save with the namespace stripped is still recognizable
        # by its root, and is far more common than any other bare
        # <Project> document reaching a scheduling tool.
        dialect = DIALECT_MSP
    else:
        dialect = DIALECT_UNKNOWN

    return XmlDialect(dialect=dialect, root_tag=root_tag, namespace=namespace)


def _guard_bytes(raw: bytes, name: str, max_bytes: int) -> None:
    """Refuse oversized documents and any DOCTYPE declaration."""
    if len(raw) > max_bytes:
        raise MalformedDocumentError(
            f"{name} is {len(raw)} bytes, above the {max_bytes}-byte ceiling "
            f"for XML parsing. The file was not parsed."
        )
    if _DOCTYPE_RE.search(raw):
        raise MalformedDocumentError(
            f"{name} contains a DOCTYPE declaration and was refused. "
            f"Internal entity definitions enable expansion attacks, and a "
            f"Primavera or Microsoft Project export never carries one."
        )


def _element_to_fields(element: ET.Element) -> OrderedDict[str, str]:
    """Flatten an element's attributes and simple children into fields.

    Only leaf children with text are taken. Nested containers are left to
    their own group, so an Activity does not drag its entire subtree into
    one unreadable cell.
    """
    fields: OrderedDict[str, str] = OrderedDict()

    for key, value in element.attrib.items():
        fields[_strip_namespace(key)] = value

    for child in element:
        if len(child):
            continue
        text = (child.text or "").strip()
        if text:
            fields[_strip_namespace(child.tag)] = text

    return fields


def _render_group(
    name: str, elements: list[ET.Element], max_rows: int | None
) -> str:
    """Render repeated elements as a column-aligned delimited block."""
    rows = [_element_to_fields(element) for element in elements[:max_rows]]
    rows = [row for row in rows if row]
    if not rows:
        return f"({len(elements)} {name} element(s), no simple fields)"

    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)

    lines = [" | ".join(columns)]
    for row in rows:
        lines.append(" | ".join(row.get(column, "") for column in columns))

    if len(elements) > len(rows):
        lines.append(
            f"[{len(elements) - len(rows)} further {name} element(s) of "
            f"{len(elements)} not rendered]"
        )
    return "\n".join(lines)


class ScheduleXmlExtractor(DocumentExtractor):
    """Reads P6 PMXML and Microsoft Project XML into labelled text."""

    extensions = (".xml", ".pmxml")
    kind = "schedule-xml"

    def __init__(
        self,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_elements_per_group: int | None = DEFAULT_MAX_ELEMENTS_PER_GROUP,
    ) -> None:
        self._max_bytes = max_bytes
        self._max_rows = max_elements_per_group

    def extract(self, path: Path) -> ExtractedDocument:
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise MalformedDocumentError(
                f"Could not read {path.name}: {type(exc).__name__}."
            ) from exc

        _guard_bytes(raw, path.name, self._max_bytes)

        try:
            root = ET.fromstring(raw)
        except ET.ParseError as exc:
            raise MalformedDocumentError(
                f"{path.name} is not well-formed XML: {exc}."
            ) from exc

        dialect = detect_dialect(root)
        warnings: list[str] = []
        if not dialect.is_recognized:
            warnings.append(
                f"Root element <{dialect.root_tag}> matches neither the "
                f"Primavera PMXML nor the Microsoft Project XML schema. "
                f"Content was extracted generically and element grouping "
                f"may not reflect schedule structure."
            )

        groups = _collect_groups(root, dialect)
        sections: list[DocumentSection] = []

        for name, elements in groups.items():
            rendered = _render_group(name, elements, self._max_rows)
            if self._max_rows is not None and len(elements) > self._max_rows:
                warnings.append(
                    f"{name}: only the first {self._max_rows} of "
                    f"{len(elements)} element(s) were rendered into text."
                )
            sections.append(
                DocumentSection(
                    label=f"{dialect.dialect} {name}",
                    text=rendered,
                    row_count=len(elements),
                )
            )

        if not sections:
            warnings.append(
                f"{path.name} parsed as well-formed XML but yielded no "
                f"repeated elements to extract."
            )

        metadata = {
            "dialect": dialect.dialect,
            "root_element": dialect.root_tag,
            "namespace": dialect.namespace,
            "group_count": str(len(groups)),
            "total_elements": str(sum(len(v) for v in groups.values())),
        }

        return ExtractedDocument(
            source_name=path.name,
            kind=self.kind,
            sections=tuple(sections),
            metadata=metadata,
            warnings=tuple(warnings),
        )


def _collect_groups(
    root: ET.Element, dialect: XmlDialect
) -> OrderedDict[str, list[ET.Element]]:
    """Group descendant elements by tag, in document order.

    For a recognized dialect only the schedule-bearing tags are grouped.
    For an unrecognized one, every repeated container tag is grouped, so
    an unexpected schema still yields something inspectable rather than
    nothing.
    """
    wanted = _GROUPS.get(dialect.dialect)
    groups: OrderedDict[str, list[ET.Element]] = OrderedDict()

    for element in root.iter():
        tag = _strip_namespace(element.tag)
        if wanted is not None:
            if tag not in wanted:
                continue
        elif not len(element):
            continue
        groups.setdefault(tag, []).append(element)

    if wanted is None:
        # Generic mode: a tag appearing once is structure, not data.
        return OrderedDict(
            (tag, elements) for tag, elements in groups.items() if len(elements) > 1
        )
    return groups


__all__ = [
    "DIALECT_MSP",
    "DIALECT_P6",
    "DIALECT_UNKNOWN",
    "ScheduleXmlExtractor",
    "XmlDialect",
    "detect_dialect",
]
