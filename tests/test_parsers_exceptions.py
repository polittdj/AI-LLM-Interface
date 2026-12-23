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
from app.models import ReadCheck
from app.parsers import com_parser
from app.parsers.exceptions import (
    COMUnavailableError,
    CorruptScheduleError,
    IncompleteReadError,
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
    allowed = {"failure_code", "unique_id", "successor_unique_id", "kind", "self", "prop"}
    # Counts and row numbers.
    allowed |= {"row", "listed", "now", "len"}
    # Built from the figures of a read alone, or passed on word for word from
    # a ``reason=`` keyword this test has read.
    allowed |= {"difference", "reason", "refused", "part", "code"}
    # Said in ``_item``'s two callers, and the kinds and property names in
    # ``_refused_values``: held by the test after this one.
    allowed |= {"said"}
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
                # ``_COUNTED[...]`` is one of the constant phrases in it, and
                # ``_TABLES[...]`` too,
                # whatever picks it.
                id(name)
                for lookup in ast.walk(node.value)
                if isinstance(lookup, ast.Subscript)
                and getattr(lookup.value, "id", "") in ("_COUNTED", "_TABLES")
                for name in ast.walk(lookup)
            }
            names = {
                name.id
                for name in ast.walk(node.value)
                if isinstance(name, ast.Name) and id(name) not in inside
            }
            assert names <= allowed, f"{source.name}:{node.value.lineno} uses {names - allowed}"
    assert seen > 12
    assert com_parser._COUNTED.keys() == {
        "Tasks", "Resources", "BaseCalendars", "Assignments", "Exceptions", "WorkWeeks",
        "NumberOfTasks", "NumberOfResources",
    }


def test_what_a_refused_value_is_called_never_comes_from_the_file() -> None:
    """``_refused_values`` puts the kind and the property name in a reason.

    So wherever a value is asked for, both must be written in the code: a
    string, or a parameter that every caller writes as one.
    """
    source = pathlib.Path(com_parser.__file__).read_text(encoding="utf-8")
    written = 0
    askers = {
        "_value", "_not_given", "_number", "_minutes", "_required", "_date", "_project_date",
        "_flag", "_hours", "_assignments_of", "_item",
    }
    for call in ast.walk(ast.parse(source)):
        if not isinstance(call, ast.Call) or getattr(call.func, "attr", "") not in askers:
            continue
        written += 1
        for given in [*call.args, *(keyword.value for keyword in call.keywords)]:
            for part in ast.walk(given):
                if isinstance(part, ast.Attribute):
                    assert getattr(part.value, "id", "") == "ResourceType", ast.unparse(call)
                if isinstance(part, ast.Name):
                    assert part.id in {
                        # the object asked, and what is called by number
                        "raw", "raw_task", "project", "calendar", "held", "table",
                        "day", "shift", "each",
                        "unique_id", "which", "number", "listed", "count",
                        # passed on from a caller, which is itself looked at here
                        "kind", "prop", "instead", "code", "_REFUSED",
                        "exc", "failure_code",
                    }, ast.unparse(call)
    assert written > 50


def test_an_incomplete_read_keeps_its_figures_and_is_a_corrupt_one_to_a_caller() -> None:
    figures = ReadCheck(tasks=3, tasks_counted=4)
    error = IncompleteReadError("detail", reason="why", read_check=figures)
    assert isinstance(error, CorruptScheduleError)
    assert (str(error), error.reason, error.read_check) == ("detail", "why", figures)
