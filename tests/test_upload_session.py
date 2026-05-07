"""Tests for :mod:`app.sessions.upload_session`.

Uses ``app.test_request_context`` to manipulate the Flask session in
isolation. The classification key (set by M12 routes) is verified to
remain untouched by clear_session.
"""

from __future__ import annotations

import pytest
from flask import Flask, session

from app.sessions.upload_session import (
    add_uploaded_file_id,
    clear_session,
    get_session_id,
    get_uploaded_file_ids,
    remove_uploaded_file_id,
)

_FILE_ID_A = "0123456789abcdef0123456789abcdef"
_FILE_ID_B = "fedcba9876543210fedcba9876543210"


def test_get_session_id_creates_when_absent(app: Flask) -> None:
    with app.test_request_context():
        sid = get_session_id()
        assert isinstance(sid, str)
        assert len(sid) == 32
        assert all(c in "0123456789abcdef" for c in sid)


def test_get_session_id_persists_across_calls(app: Flask) -> None:
    with app.test_request_context():
        first = get_session_id()
        second = get_session_id()
        assert first == second
        assert session["session_id"] == first


def test_uploaded_file_ids_starts_empty(app: Flask) -> None:
    with app.test_request_context():
        assert get_uploaded_file_ids() == []


def test_add_dedupes_in_insertion_order(app: Flask) -> None:
    with app.test_request_context():
        add_uploaded_file_id(_FILE_ID_A)
        add_uploaded_file_id(_FILE_ID_B)
        add_uploaded_file_id(_FILE_ID_A)
        assert get_uploaded_file_ids() == [_FILE_ID_A, _FILE_ID_B]


def test_remove_returns_true_when_present_false_when_absent(app: Flask) -> None:
    with app.test_request_context():
        add_uploaded_file_id(_FILE_ID_A)
        assert remove_uploaded_file_id(_FILE_ID_A) is True
        assert remove_uploaded_file_id(_FILE_ID_A) is False


def test_clear_session_pops_both_keys(app: Flask) -> None:
    with app.test_request_context():
        get_session_id()
        add_uploaded_file_id(_FILE_ID_A)
        assert "session_id" in session
        assert "uploaded_file_ids" in session
        clear_session()
        assert "session_id" not in session
        assert "uploaded_file_ids" not in session


def test_clear_session_does_not_touch_classification_key(app: Flask) -> None:
    with app.test_request_context():
        session["classification"] = "unclassified"
        get_session_id()
        add_uploaded_file_id(_FILE_ID_A)
        clear_session()
        assert session.get("classification") == "unclassified"


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "not-hex",
        "ABC0123456789ABCDEF0123456789ABCD",
        "0123456789abcdef0123456789abcde",
        "0123456789abcdef0123456789abcdef0",
    ],
)
def test_add_rejects_bad_file_id_format(app: Flask, bad_id: str) -> None:
    with app.test_request_context():
        with pytest.raises(ValueError):
            add_uploaded_file_id(bad_id)


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "not-hex",
        "ABC0123456789ABCDEF0123456789ABCD",
        "0123456789abcdef0123456789abcde",
        "0123456789abcdef0123456789abcdef0",
    ],
)
def test_remove_rejects_bad_file_id_format(app: Flask, bad_id: str) -> None:
    with app.test_request_context():
        with pytest.raises(ValueError):
            remove_uploaded_file_id(bad_id)
