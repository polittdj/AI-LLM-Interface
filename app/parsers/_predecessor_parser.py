"""Parse MS Project predecessor strings into :class:`Relation` records.

The MS Project ``Predecessors`` column displays predecessors in the
format ``"2FS+3d, 4SS-1d, 7"`` — a comma- or semicolon-separated list
of tokens, each token being:

    <task_id> [ <relation_type> ] [ <sign> <lag_number> [ <unit> ] ]

* ``task_id`` is the **display Task ID**, not the UniqueID. The
  Predecessors column is a Task-ID-keyed string by MS Project's
  design; this parser must translate every referenced Task ID to a
  UniqueID before constructing the :class:`Relation`. The
  ``mpp-parsing-com-automation §5`` "Predecessors-column trap" note
  is the source of this requirement and parser gotcha P6.
* ``relation_type`` is one of ``FS``, ``SS``, ``FF``, ``SF`` (case
  insensitive). Default is ``FS`` (Finish-to-Start) when absent —
  matches MS Project's column display convention.
* ``sign`` is ``+`` or ``-``. ``-`` is a "lead" (Gotcha 5; DCMA
  Metric 2 forensic signal).
* ``lag_number`` is the lag magnitude (integer or decimal).
* ``unit`` (optional, default ``"d"``) names the lag unit. MS Project
  renders it as a terse code *or* as a full / abbreviated English word
  in the live Predecessors column; every spelling below
  (case-insensitive, singular or plural) normalizes to one canonical
  code:

  * ``m`` — minutes (``m``, ``min``, ``mins``, ``minute``, ``minutes``)
  * ``h`` — hours (``h``, ``hr``, ``hrs``, ``hour``, ``hours``)
  * ``d`` — working days (``d``, ``day``, ``days``)
  * ``w`` — working weeks (``w``, ``wk``, ``wks``, ``week``, ``weeks``)
  * ``mo`` — working months, 20 working days (``mo``, ``mon``,
    ``mons``, ``month``, ``months``)
  * ``em``, ``eh``, ``ed``, ``ew``, ``emo`` — *elapsed* units (calendar
    units, 24 h/day, 7 d/week); each accepts the matching word forms
    prefixed with ``e`` (e.g. ``eday`` / ``edays``, ``eweek`` /
    ``eweeks``).

  Working units use the project default calendar's ``hours_per_day``
  and ``working_days_per_week`` because that is what MS Project does
  when it renders the column. An unrecognized unit word raises
  :class:`CorruptScheduleError` (fail-fast, parser gotcha P5).

The parser is pure: no I/O, no COM, no win32com. It is unit-tested
on Linux CI per AC A2.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from app.models.enums import RelationType
from app.models.relation import Relation
from app.parsers.exceptions import CorruptScheduleError

# ---------------------------------------------------------------------------
# Regex anatomy
# ---------------------------------------------------------------------------

# Splits a predecessor string into individual tokens. MS Project
# accepts both comma and semicolon as separators (the latter on
# locales whose decimal separator is the comma).
_TOKEN_SPLIT: Final[re.Pattern[str]] = re.compile(r"[,;]")

# A lag written with a decimal comma: "7FS+1,5 days". Splitting on that
# comma gives a one-day lag and a stray "5 days". Project always writes a
# unit after a lag, so digits, comma, digits and a word that is not a link
# type can only be a decimal; "7FS+1 day,5FS+2 days" does not match.
_DECIMAL_COMMA: Final[re.Pattern[str]] = re.compile(
    r"([+-]\s*\d+),(\d+)(?=\s*(?!(?:FS|SS|FF|SF)\b)[A-Za-z%])", re.IGNORECASE
)

# A link into another file: its path, the row number there, and a type and a
# lag. Taken out whole before the text is cut at its commas, because a folder
# may have commas in its name, and "Blocks 1,2,3" would leave a link to row 2.
_IN_ANOTHER_FILE: Final[re.Pattern[str]] = re.compile(
    r"(?:[A-Za-z]:\\|\\\\).*?\.mpp\\\d+\s*(?:FS|SS|FF|SF)?"
    r"\s*(?:[+-]\s*\d+(?:[.,]\d+)?\s*[A-Za-z%]*)?",
    re.IGNORECASE,
)

# Captures the three logical groups of one token. Whitespace is
# tolerated between every group to absorb the casual hand-typed
# values an analyst may paste back into the predecessors column.
_TOKEN_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"""
    ^\s*
    (?P<task_id>\d+)\s*
    (?P<rel>FS|SS|FF|SF)?\s*
    (?:
        (?P<sign>[+-])\s*
        (?P<num>\d+(?:\.\d+)?)\s*
        # Any alphabetic run. MS Project renders lag units as English
        # words ("1 day", "2 wks") as well as terse codes; the exact
        # spelling is validated and normalized against
        # _UNIT_NORMALIZATION after the match (fail-fast on unknowns).
        (?P<unit>[A-Za-z]+)?
    )?
    \s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)

# COM relation enum cited in ``mpp-parsing-com-automation §5``:
# ``0=FF, 1=FS, 2=SF, 3=SS``. The string mnemonic to enum mapping
# below preserves that contract.
_RELATION_BY_MNEMONIC: Final[dict[str, RelationType]] = {
    "FF": RelationType.FF,
    "FS": RelationType.FS,
    "SF": RelationType.SF,
    "SS": RelationType.SS,
}


@dataclass(frozen=True, slots=True)
class CalendarUnits:
    """Calendar conversion factors used to translate lag units → minutes.

    Sourced from the project default calendar (M2 ``Calendar``
    model). The defaults match MS Project's "Standard" calendar
    (8h day, 5d week) so a parser caller that has no calendar yet
    still produces correct lags for the common case.
    """

    hours_per_day: float = 8.0
    working_days_per_week: int = 5

    @property
    def minutes_per_working_day(self) -> float:
        return self.hours_per_day * 60.0

    @property
    def minutes_per_working_week(self) -> float:
        return self.minutes_per_working_day * self.working_days_per_week


# ---------------------------------------------------------------------------
# Unit conversion
# ---------------------------------------------------------------------------

# MS Project renders lag units as full or abbreviated English words in
# the live Predecessors column ("1 day", "5 days", "2 wks", "3 mons"),
# not only the terse codes the column also accepts. Every recognized
# spelling (lowercased) maps to one of the canonical codes that
# :func:`_lag_to_minutes` already understands. Unknown spellings fall
# through to the fail-fast path in :func:`parse_predecessor_string`.
_UNIT_NORMALIZATION: Final[dict[str, str]] = {
    # working units
    "m": "m", "min": "m", "mins": "m", "minute": "m", "minutes": "m",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "d": "d", "day": "d", "days": "d",
    "w": "w", "wk": "w", "wks": "w", "week": "w", "weeks": "w",
    "mo": "mo", "mon": "mo", "mons": "mo", "month": "mo", "months": "mo",
    # elapsed units (24 h/day, 7 d/week)
    "em": "em", "emin": "em", "emins": "em", "eminute": "em", "eminutes": "em",
    "eh": "eh", "ehr": "eh", "ehrs": "eh", "ehour": "eh", "ehours": "eh",
    "ed": "ed", "eday": "ed", "edays": "ed",
    "ew": "ew", "ewk": "ew", "ewks": "ew", "eweek": "ew", "eweeks": "ew",
    "emo": "emo", "emon": "emo", "emons": "emo", "emonth": "emo", "emonths": "emo",
}


def _lag_to_minutes(value: float, unit: str | None, units: CalendarUnits) -> int:
    """Convert a (number, unit) lag into integer minutes.

    Working units use the project default calendar. Elapsed units
    use 24 h/day and 7 d/week per the MS Project convention. The
    result is rounded to the nearest minute, matching
    :func:`app.parsers._com_helpers.cast_minutes`.
    """
    u = (unit or "d").lower()
    if u == "m":
        minutes = value
    elif u == "h":
        minutes = value * 60.0
    elif u == "d":
        minutes = value * units.minutes_per_working_day
    elif u == "w":
        minutes = value * units.minutes_per_working_week
    elif u == "mo":
        minutes = value * units.minutes_per_working_day * 20.0
    elif u == "em":
        minutes = value
    elif u == "eh":
        minutes = value * 60.0
    elif u == "ed":
        minutes = value * 24.0 * 60.0
    elif u == "ew":
        minutes = value * 7.0 * 24.0 * 60.0
    elif u == "emo":
        minutes = value * 30.0 * 24.0 * 60.0
    else:
        # Defensive — the regex restricts the alternation, but a
        # future edit could widen it; default to working days.
        minutes = value * units.minutes_per_working_day
    return int(round(minutes))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def parse_predecessor_string(
    raw: str | None,
    *,
    successor_unique_id: int,
    id_map: dict[int, int],
    units: CalendarUnits | None = None,
    on_unreadable: Callable[[str], None] | None = None,
) -> list[Relation]:
    """Parse a predecessor string into :class:`Relation` records.

    Parameters
    ----------
    raw
        The raw column value. May be ``None``, empty, or whitespace
        — all return an empty list (parser gotcha P4).
    successor_unique_id
        The UniqueID of the task that owns the predecessor string.
        Becomes ``Relation.successor_unique_id`` on every returned
        record.
    id_map
        A first-pass-built mapping of ``Task.ID`` → ``Task.UniqueID``.
        Each token's parsed Task ID is translated through this map
        to satisfy the BUILD-PLAN §2.7 "UniqueID only" rule. Missing
        entries raise :class:`CorruptScheduleError` (parser gotcha
        P7 chosen behavior — strict / fail-fast; documented in
        :mod:`app.parsers.com_parser`).
    units
        Calendar conversion factors. Defaults to MS Project's
        Standard calendar (8 h day, 5 d week).
    on_unreadable
        Called with the text of each link this parser cannot turn into a
        :class:`Relation`, which is then left out. ``None``, the default,
        keeps the fail-fast behaviour the CPM engine depends on: a
        silently missing link gives a wrong critical path. A reader that
        only *shows* the schedule can pass a callable, and must then say
        which links are missing.

    Returns
    -------
    list[Relation]
        One :class:`Relation` per token, in source order.

    Raises
    ------
    CorruptScheduleError
        If a token cannot be parsed (gotcha P5 hand-off) or if a
        token references a Task ID not present in ``id_map`` (gotcha
        P7).
    """
    if raw is None:
        return []
    if isinstance(raw, str) and raw.strip() == "":
        return []

    units = units or CalendarUnits()
    relations: list[Relation] = []

    whole: list[str] = []

    def kept(link: re.Match[str]) -> str:
        whole.append(link.group())
        return f"\0{len(whole) - 1}\0"

    text = _DECIMAL_COMMA.sub(r"\1.\2", _IN_ANOTHER_FILE.sub(kept, raw))
    for token in _TOKEN_SPLIT.split(text):
        cleaned = re.sub(r"\0(\d+)\0", lambda at: whole[int(at[1])], token).strip()
        if not cleaned:
            continue

        try:
            relation = _parse_token(cleaned, successor_unique_id, id_map, units)
        except (CorruptScheduleError, ValueError):
            # ValueError is the model refusing the link, a task that
            # precedes itself being the case G4 names.
            if on_unreadable is None:
                raise
            on_unreadable(cleaned)
            continue
        relations.append(relation)

    return relations


def _unread_link(cleaned: str, successor_unique_id: int) -> CorruptScheduleError:
    """The refusal of one token, saying which of the two kinds it is.

    Project writes a link to another file as that file's path and a row
    number (``C:\\plans\\master.mpp\\12``), so a backslash settles it. The
    token itself is file content and stays in the message only.
    """
    kind = (
        "a task in another project's file, which this tool does not follow"
        if "\\" in cleaned
        else "something this tool could not make out"
    )
    return CorruptScheduleError(
        f"unparseable predecessor token: {cleaned!r}",
        reason=f"UID {successor_unique_id} has a predecessor link to {kind}",
    )


def _parse_token(
    cleaned: str,
    successor_unique_id: int,
    id_map: dict[int, int],
    units: CalendarUnits,
) -> Relation:
    """One predecessor token as a :class:`Relation`, or raise."""
    match = _TOKEN_PATTERN.match(cleaned)
    if match is None:
        raise _unread_link(cleaned, successor_unique_id)

    task_id = int(match.group("task_id"))
    if task_id not in id_map:
        raise CorruptScheduleError(
            "predecessor references Task ID "
            f"{task_id} with no matching task in this schedule",
            reason=f"UID {successor_unique_id} has a predecessor that is not "
            f"in the task list",
        )

    rel_mnemonic = (match.group("rel") or "FS").upper()
    relation_type = _RELATION_BY_MNEMONIC[rel_mnemonic]

    sign = match.group("sign")
    num = match.group("num")
    unit = match.group("unit")
    if unit is not None:
        canonical = _UNIT_NORMALIZATION.get(unit.lower())
        if canonical is None:
            raise _unread_link(cleaned, successor_unique_id)
        unit = canonical
    if num is None:
        lag_minutes = 0
    else:
        magnitude = _lag_to_minutes(float(num), unit, units)
        lag_minutes = -magnitude if sign == "-" else magnitude

    return Relation(
        predecessor_unique_id=id_map[task_id],
        successor_unique_id=successor_unique_id,
        relation_type=relation_type,
        lag_minutes=lag_minutes,
        lag_is_elapsed=bool(lag_minutes) and unit is not None and unit.startswith("e"),
    )
