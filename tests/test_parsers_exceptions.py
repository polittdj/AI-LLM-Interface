"""Unit tests for the parser exception hierarchy.

Validates that every concrete parser exception inherits from the
:class:`ParserError` root so callers can catch broadly without
depending on win32com being importable on the test runner's
platform (covers parser gotcha P1's CI-skip strategy).
"""

from __future__ import annotations

import ast
import pathlib

import pytest

import app.parsers
from app.parsers import com_parser
from app.parsers.exceptions import (
    COMUnavailableError,
    CorruptScheduleError,
    MPOpenError,
    ParserError,
    UnsupportedVersionError,
)


class TestParserErrorHierarchy:
    """All four concrete errors descend from ParserError."""

    @pytest.mark.parametrize(
        "exc_cls",
        [
            COMUnavailableError,
            MPOpenError,
            CorruptScheduleError,
            UnsupportedVersionError,
        ],
    )
    def test_subclass_of_parser_error(self, exc_cls: type[Exception]) -> None:
        assert issubclass(exc_cls, ParserError)

    @pytest.mark.parametrize(
        "exc_cls",
        [
            COMUnavailableError,
            MPOpenError,
            CorruptScheduleError,
            UnsupportedVersionError,
        ],
    )
    def test_message_round_trips(self, exc_cls: type[Exception]) -> None:
        msg = "diagnostic detail"
        err = exc_cls(msg)
        assert str(err) == msg

    def test_root_is_exception(self) -> None:
        assert issubclass(ParserError, Exception)

    def test_cause_chain_preserved(self) -> None:
        """CorruptScheduleError must preserve the originating COM error."""
        original = RuntimeError("MS Project COM error 0x80004005")
        try:
            try:
                raise original
            except RuntimeError as e:
                raise CorruptScheduleError("schedule unreadable") from e
        except CorruptScheduleError as e:
            assert e.__cause__ is original

    def test_catch_broad_at_root(self) -> None:
        """Callers can catch on ParserError without importing win32com."""
        with pytest.raises(ParserError):
            raise COMUnavailableError("MS Project not installed")


def test_no_reason_is_built_from_a_path_an_error_or_file_content() -> None:
    """``reason`` goes to the screen and the log, and the promise is general.

    So every ``reason=`` in the package is read, including the ones whose
    failure no test provokes. An exception may enter only through
    ``failure_code``, which keeps its class and its numbers.
    """
    allowed = {"failure_code", "unique_id", "successor_unique_id", "task", "tuid", "kind", "self"}
    seen = 0
    for source in pathlib.Path(app.parsers.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.keyword) or node.arg != "reason":
                continue
            seen += 1
            inside = {
                id(name)
                for call in ast.walk(node.value)
                if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "failure_code"
                for name in ast.walk(call)
            } | {
                id(name)
                for call in ast.walk(node.value)
                if isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "_absent"
                for name in ast.walk(call)
            } | {
                # ``_COUNTED[...]`` is one of the constant phrases in it,
                # whatever picks it.
                id(name)
                for lookup in ast.walk(node.value)
                if isinstance(lookup, ast.Subscript)
                and getattr(lookup.value, "id", "") == "_COUNTED"
                for name in ast.walk(lookup)
            }
            names = {
                name.id
                for name in ast.walk(node.value)
                if isinstance(name, ast.Name) and id(name) not in inside
            }
            assert names <= allowed, f"{source.name}:{node.value.lineno} uses {names - allowed}"
    assert seen > 12
    assert com_parser._COUNTED.keys() == {"Tasks", "Resources", "BaseCalendars", "Assignments"}
