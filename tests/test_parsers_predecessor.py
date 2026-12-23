"""Unit tests for the MS Project predecessor-string parser.

Covers parser gotchas:

* P4 — empty / None predecessor → empty list (no crash, no None)
* P5 — whitespace and case normalization
* P6 — Task ID → UniqueID translation via id_map
* P7 — predecessor referencing a non-existent Task ID raises
  CorruptScheduleError (chosen behavior — strict)
"""

from __future__ import annotations

import pytest

from app.models.enums import RelationType
from app.parsers._predecessor_parser import (
    CalendarUnits,
    parse_predecessor_string,
)
from app.parsers.exceptions import CorruptScheduleError

# A baseline id_map matching the most common test scenarios. The
# audit Minor #6 hand-trace example uses Task ID 5 → UniqueID 4217 to
# exercise P6 (renumbered tasks across versions).
ID_MAP = {1: 100, 2: 200, 3: 300, 4: 400, 5: 4217, 7: 700}


class TestEmptyAndNone:
    """Parser gotcha P4 — empty input yields an empty list."""

    @pytest.mark.parametrize("raw", [None, "", "   ", "\t\n"])
    def test_empty_inputs_return_empty_list(self, raw: str | None) -> None:
        result = parse_predecessor_string(
            raw, successor_unique_id=999, id_map=ID_MAP
        )
        assert result == []


class TestSimpleTokens:
    """Single-token parses — happy path for FS, SS, FF, SF."""

    def test_bare_id_defaults_to_fs_zero_lag(self) -> None:
        rels = parse_predecessor_string(
            "1", successor_unique_id=999, id_map=ID_MAP
        )
        assert len(rels) == 1
        r = rels[0]
        assert r.predecessor_unique_id == 100
        assert r.successor_unique_id == 999
        assert r.relation_type is RelationType.FS
        assert r.lag_minutes == 0

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("1FS", RelationType.FS),
            ("1SS", RelationType.SS),
            ("1FF", RelationType.FF),
            ("1SF", RelationType.SF),
        ],
    )
    def test_explicit_relation_types(self, raw: str, expected: RelationType) -> None:
        rels = parse_predecessor_string(
            raw, successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].relation_type is expected

    def test_uses_successor_unique_id(self) -> None:
        rels = parse_predecessor_string(
            "1", successor_unique_id=12345, id_map=ID_MAP
        )
        assert rels[0].successor_unique_id == 12345


class TestWhitespaceAndCase:
    """Parser gotcha P5 — whitespace and mixed case normalize."""

    @pytest.mark.parametrize(
        "raw",
        [
            "2fs+3d",
            "2 FS + 3 d",
            "  2  fs  + 3  d  ",
            "2Fs+3D",
            "2fS+3d",
        ],
    )
    def test_whitespace_and_case_normalize(self, raw: str) -> None:
        rels = parse_predecessor_string(
            raw, successor_unique_id=999, id_map=ID_MAP
        )
        assert len(rels) == 1
        r = rels[0]
        assert r.predecessor_unique_id == 200
        assert r.relation_type is RelationType.FS
        # 3 working days * 8h * 60min/h = 1440 minutes
        assert r.lag_minutes == 1440


class TestLagUnits:
    """Lag unit conversion uses the project default calendar."""

    def test_minutes(self) -> None:
        rels = parse_predecessor_string(
            "1FS+30m", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 30

    def test_hours(self) -> None:
        rels = parse_predecessor_string(
            "1FS+2h", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 120

    def test_days_default(self) -> None:
        """Default unit is working days when no unit suffix."""
        rels = parse_predecessor_string(
            "1FS+2", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 960  # 2 * 8 * 60

    def test_weeks(self) -> None:
        rels = parse_predecessor_string(
            "1FS+1w", successor_unique_id=999, id_map=ID_MAP
        )
        # 1 week = 5 working days * 8h * 60min = 2400
        assert rels[0].lag_minutes == 2400

    def test_elapsed_days(self) -> None:
        """Elapsed units use 24h/day, not the working calendar."""
        rels = parse_predecessor_string(
            "1FS+1ed", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 24 * 60

    def test_elapsed_weeks(self) -> None:
        rels = parse_predecessor_string(
            "1FS+1ew", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 7 * 24 * 60

    def test_decimal_lag(self) -> None:
        rels = parse_predecessor_string(
            "1FS+0.5d", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 240

    def test_custom_calendar_units(self) -> None:
        """A 10h-day calendar shifts the working-day conversion."""
        rels = parse_predecessor_string(
            "1FS+1d",
            successor_unique_id=999,
            id_map=ID_MAP,
            units=CalendarUnits(hours_per_day=10.0, working_days_per_week=4),
        )
        assert rels[0].lag_minutes == 600


class TestLeads:
    """Negative lag = lead (DCMA Metric 2 forensic signal)."""

    def test_negative_lag_preserved(self) -> None:
        rels = parse_predecessor_string(
            "1FS-1d", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == -480

    def test_negative_with_whitespace(self) -> None:
        rels = parse_predecessor_string(
            "1 FS - 2 d", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == -960


class TestMultipleTokens:
    """Comma- and semicolon-separated lists."""

    def test_comma_separated(self) -> None:
        rels = parse_predecessor_string(
            "1FS,2SS+1d,3FF-2h",
            successor_unique_id=999,
            id_map=ID_MAP,
        )
        assert len(rels) == 3
        assert [r.predecessor_unique_id for r in rels] == [100, 200, 300]
        assert [r.relation_type for r in rels] == [
            RelationType.FS,
            RelationType.SS,
            RelationType.FF,
        ]
        assert [r.lag_minutes for r in rels] == [0, 480, -120]

    def test_semicolon_separated(self) -> None:
        """European locales use ``;`` as the list separator."""
        rels = parse_predecessor_string(
            "1FS;2SS",
            successor_unique_id=999,
            id_map=ID_MAP,
        )
        assert len(rels) == 2

    def test_trailing_comma_is_tolerated(self) -> None:
        rels = parse_predecessor_string(
            "1FS,2SS,",
            successor_unique_id=999,
            id_map=ID_MAP,
        )
        assert len(rels) == 2

    def test_preserves_source_order(self) -> None:
        rels = parse_predecessor_string(
            "3FS,1FS,2FS",
            successor_unique_id=999,
            id_map=ID_MAP,
        )
        assert [r.predecessor_unique_id for r in rels] == [300, 100, 200]


class TestTaskIdToUniqueIdTranslation:
    """Parser gotcha P6 — Task ID → UniqueID via id_map.

    The Predecessors column references display Task IDs, which can
    be renumbered between schedule versions. UniqueID is the only
    safe cross-version key (BUILD-PLAN §2.7 + skill §5).
    """

    def test_renumbered_task_translates_correctly(self) -> None:
        """Task ID 5 maps to UniqueID 4217 in this fixture id_map."""
        rels = parse_predecessor_string(
            "5FS+1d", successor_unique_id=999, id_map=ID_MAP
        )
        assert len(rels) == 1
        assert rels[0].predecessor_unique_id == 4217

    def test_relation_carries_unique_id_not_task_id(self) -> None:
        rels = parse_predecessor_string(
            "5FS", successor_unique_id=999, id_map=ID_MAP
        )
        # The Relation must NOT store Task ID 5 by accident.
        assert rels[0].predecessor_unique_id != 5
        assert rels[0].predecessor_unique_id == 4217


class TestUnknownTaskId:
    """Parser gotcha P7 — chosen behavior is to raise.

    Documented in :class:`app.parsers.com_parser.MPProjectParser`.
    Rationale: silently dropping a malformed predecessor would
    corrupt the CPM result and hide a manipulation signal. The
    fail-fast posture matches "no analysis before parser
    validated" from skill §4.
    """

    def test_unknown_task_id_raises(self) -> None:
        with pytest.raises(CorruptScheduleError) as exc_info:
            parse_predecessor_string(
                "999FS",
                successor_unique_id=12,
                id_map=ID_MAP,
            )
        # Error message must mention the offending Task ID so the
        # analyst can locate the bad reference in MS Project's UI.
        assert "999" in str(exc_info.value)

    def test_partial_failure_still_raises(self) -> None:
        """One bad token aborts the whole token list."""
        with pytest.raises(CorruptScheduleError):
            parse_predecessor_string(
                "1FS,999FS,2FS",
                successor_unique_id=12,
                id_map=ID_MAP,
            )


class TestUnparseableToken:
    """Tokens that do not match the grammar raise."""

    @pytest.mark.parametrize(
        "raw",
        [
            "abc",
            "1XX",  # XX is not a valid relation type
            "1FS+",  # sign without number
            "1FS+abc",  # unit without number
        ],
    )
    def test_unparseable_token_raises(self, raw: str) -> None:
        with pytest.raises(CorruptScheduleError):
            parse_predecessor_string(
                raw, successor_unique_id=999, id_map=ID_MAP
            )


class TestMoreLagUnits:
    """Coverage for the less-common lag-unit branches."""

    def test_months(self) -> None:
        """Working months = 20 working days."""
        rels = parse_predecessor_string(
            "1FS+1mo", successor_unique_id=999, id_map=ID_MAP
        )
        # 20 * 8 * 60 = 9600
        assert rels[0].lag_minutes == 9600

    def test_elapsed_minutes(self) -> None:
        rels = parse_predecessor_string(
            "1FS+15em", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 15

    def test_elapsed_hours(self) -> None:
        rels = parse_predecessor_string(
            "1FS+2eh", successor_unique_id=999, id_map=ID_MAP
        )
        assert rels[0].lag_minutes == 120

    def test_elapsed_months(self) -> None:
        rels = parse_predecessor_string(
            "1FS+1emo", successor_unique_id=999, id_map=ID_MAP
        )
        # 30 * 24 * 60 = 43200
        assert rels[0].lag_minutes == 43200


# An id_map covering the Task IDs referenced by the full-word lag
# tokens below. These tokens are taken from live MS Project
# Predecessors columns, where lag units render as English words
# ("+1 day", "+5 days", "2 wks", "3 mons") rather than the terse
# codes every earlier test fed in.
WORD_FORM_ID_MAP = {
    2: 200,
    4: 400,
    5: 4217,
    7: 700,
    8: 800,
    9: 900,
    11: 1100,
    27: 2700,
    30: 3000,
}


class TestFullWordLagUnits:
    """MS Project renders lag units as full/abbreviated English words
    in the real Predecessors column. With the default Standard
    calendar (8h day, 5d week) one working day is 480 minutes.
    """

    def test_full_word_day_singular_ff(self) -> None:
        rels = parse_predecessor_string(
            "27FF+1 day", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert len(rels) == 1
        r = rels[0]
        assert r.predecessor_unique_id == 2700
        assert r.relation_type is RelationType.FF
        assert r.lag_minutes == 480

    def test_full_word_days_plural_fs(self) -> None:
        rels = parse_predecessor_string(
            "30FS+5 days", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert len(rels) == 1
        assert rels[0].relation_type is RelationType.FS
        assert rels[0].lag_minutes == 2400  # 5 * 480

    def test_abbrev_weeks_ss(self) -> None:
        rels = parse_predecessor_string(
            "5SS+2 wks", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].relation_type is RelationType.SS
        assert rels[0].lag_minutes == 4800  # 2 weeks * 5 * 480

    def test_full_word_day_lead(self) -> None:
        rels = parse_predecessor_string(
            "9FS-1 day", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].lag_minutes == -480

    def test_abbrev_months_fs_default(self) -> None:
        rels = parse_predecessor_string(
            "11+3 mons", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].relation_type is RelationType.FS
        assert rels[0].lag_minutes == 28800  # 3 * 20 * 480

    def test_full_word_elapsed_days(self) -> None:
        rels = parse_predecessor_string(
            "4FS+2 edays", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].lag_minutes == 2880  # 2 * 24 * 60


class TestTerseUnitsNoRegression:
    """The terse/elapsed grammar, FS default, and lead sign must be
    unchanged by the full-word widening.
    """

    def test_terse_days(self) -> None:
        rels = parse_predecessor_string(
            "2FS+3d", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].relation_type is RelationType.FS
        assert rels[0].lag_minutes == 1440

    def test_terse_week_lead(self) -> None:
        rels = parse_predecessor_string(
            "4SS-1w", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].relation_type is RelationType.SS
        assert rels[0].lag_minutes == -2400

    def test_terse_month(self) -> None:
        rels = parse_predecessor_string(
            "5FF+1mo", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].relation_type is RelationType.FF
        assert rels[0].lag_minutes == 9600

    def test_bare_id_fs_zero_lag(self) -> None:
        rels = parse_predecessor_string(
            "7", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels[0].relation_type is RelationType.FS
        assert rels[0].lag_minutes == 0

    def test_empty_string_returns_empty(self) -> None:
        rels = parse_predecessor_string(
            "", successor_unique_id=999, id_map=WORD_FORM_ID_MAP
        )
        assert rels == []


class TestUnknownWordUnitFailsFast:
    """Widening the grammar must not turn it into a catch-all — a
    genuinely unknown unit word still fails fast.
    """

    def test_unknown_word_unit_raises(self) -> None:
        with pytest.raises(CorruptScheduleError):
            parse_predecessor_string(
                "8FS+1 fortnight",
                successor_unique_id=999,
                id_map=WORD_FORM_ID_MAP,
            )


class TestDecimalComma:
    """A decimal comma split as a separator gave a one-day lag from 1.5."""

    @pytest.mark.parametrize(
        ("raw", "lags"),
        [
            ("7FS+1,5 days", [720]),
            ("7FS+0,5 days", [240]),
            ("7FS-1,25 days;8FS+2,5 days", [-600, 1200]),
            ("7FS+1 day,8FS+2 days", [480, 960]),
            ("7,8", [0, 0]),
            ("7FS+1.5 days,8", [720, 0]),
        ],
    )
    def test_lags(self, raw: str, lags: list[int]) -> None:
        found = parse_predecessor_string(raw, successor_unique_id=1, id_map={7: 70, 8: 80})
        assert [r.lag_minutes for r in found] == lags

    def test_a_percent_lag_is_left_out_whole(self) -> None:
        unread: list[str] = []
        found = parse_predecessor_string(
            "7FS+12,5%", successor_unique_id=1, id_map={7: 70}, on_unreadable=unread.append
        )
        assert found == []
        assert unread == ["7FS+12.5%"]


@pytest.mark.parametrize(
    ("token", "kind"),
    [
        (r"C:\plans\Secret master.mpp\12", "a task in another project's file"),
        (r"<>\Secret master\12FS+1 day", "a task in another project's file"),
        ("7XX", "something this tool could not make out"),
        ("1FS+2 fortnights", "something this tool could not make out"),
        ("99", "a predecessor that is not in the task list"),
    ],
)
def test_the_reason_says_which_link_and_never_quotes_it(token: str, kind: str) -> None:
    with pytest.raises(CorruptScheduleError) as exc:
        parse_predecessor_string(
            token, successor_unique_id=205, id_map={1: 101, 7: 107}, units=CalendarUnits()
        )
    assert exc.value.reason.startswith("UID 205 has a predecessor")
    assert kind in exc.value.reason
    assert "Secret" not in exc.value.reason


@pytest.mark.parametrize(
    "link",
    [
        r"C:\Blocks 1,2,3\IMS.mpp\14",
        r"C:\Blocks 1;2\IMS.mpp\14SS",
        r"\\server\plans, final\IMS.MPP\14FS+1,5 days",
        r"D:\2024\IMS.mpp\14FS-2 days",
    ],
)
def test_a_path_with_commas_is_one_link_and_quoted_whole(link: str) -> None:
    """It was cut at its commas, and a piece of digits became a link to that row."""
    unread: list[str] = []
    relations = parse_predecessor_string(
        f"3,{link},2SS+1 day",
        successor_unique_id=30,
        id_map={1: 10, 2: 20, 3: 40},
        on_unreadable=unread.append,
    )
    assert [r.predecessor_unique_id for r in relations] == [40, 20]
    assert unread == [link]
