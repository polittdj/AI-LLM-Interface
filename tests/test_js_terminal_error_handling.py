"""Contract tests for terminal error handling in the live JavaScript tree.

Why these exist as *source* assertions rather than behavioural ones:
the only JavaScript this repository executes for real is in the
Playwright suite, which skips in the development container because the
pre-installed Chromium does not match the pinned build. Before this
module, the entire terminal-error-handling surface could be rewritten
end to end without a single test changing colour — which is exactly
what happened when these handlers were first measured.

Three failure classes are distinguished throughout, and the vocabulary
matters more than the mechanism:

* **transport** — the request never reached the server. Nothing happened.
* **non-2xx**   — the server answered and refused. Handled inside each
  ``.then``; correctly scoped already, and deliberately not touched.
* **post-success render** — the server did the work and the page failed
  to redraw. Reporting this as a failure tells the analyst the opposite
  of the truth, which for a classification change is the dangerous
  direction to be wrong in.
"""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess

import pytest

JS_DIR = pathlib.Path(__file__).resolve().parent.parent / "app" / "web" / "static" / "js"

LIVE_SCRIPTS = (
    "ai_narrative.js",
    "chat.js",
    "classification_toggle.js",
    "reply.js",
    "upload.js",
)

REPORTING_SCRIPTS = tuple(name for name in LIVE_SCRIPTS if name != "reply.js")
"""Those with something to report. ``reply.js`` asks the server for nothing and
throws to its caller."""

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _code_only(source: str) -> str:
    """Strip comments so a check tests the implementation, not the prose.

    These files document *why* they avoid logging an Error object, so a
    naive substring scan matches the explanation and reports a violation
    that does not exist.
    """
    without_blocks = _BLOCK_COMMENT.sub(" ", source)
    kept = [
        line
        for line in without_blocks.splitlines()
        if not line.strip().startswith(("//", "*"))
    ]
    return "\n".join(kept)


def _code(name: str) -> str:
    return _code_only((JS_DIR / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 1. Syntax gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", LIVE_SCRIPTS + ("dashboard.js",))
def test_every_live_script_parses(name: str) -> None:
    """``ruff`` does not lint JavaScript.

    Without this gate a syntax error in these files passes ``ruff check .``
    and the whole Python suite, and surfaces only when CI reaches the
    Playwright step — several minutes and one pushed commit later.
    """
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is unavailable; CI's ubuntu-latest image provides it")
    result = subprocess.run(
        [node, "--check", str(JS_DIR / name)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"{name} failed to parse:\n{result.stderr}"


# ---------------------------------------------------------------------------
# 2. CUI §2d — what may reach the console
# ---------------------------------------------------------------------------


def test_reply_js_reports_nothing_and_asks_for_nothing() -> None:
    code = _code("reply.js")
    for way_out in ("console.", "fetch(", "XMLHttpRequest", "href", ".src", "import("):
        assert way_out not in code


@pytest.mark.parametrize("name", REPORTING_SCRIPTS)
def test_console_is_reached_only_through_the_reporting_shim(name: str) -> None:
    """One console call per file, and it lives inside ``reportFailure``.

    ``cui-compliance-constraints`` §2d permits logging error *classes*
    and forbids logging field values, because console output is copied
    into enterprise observability stacks and screenshots. Funnelling
    every call through one shim is what makes that rule checkable.
    """
    code = _code(name)
    assert code.count("console.") == 1, (
        f"{name} reaches the console outside the shim; §2d is only "
        f"enforceable while there is exactly one call site"
    )
    assert "function reportFailure(operation, afterSuccess, error)" in code


@pytest.mark.parametrize("name", LIVE_SCRIPTS)
def test_no_console_channel_other_than_error(name: str) -> None:
    code = _code(name)
    for channel in ("console.log", "console.warn", "console.info", "console.debug"):
        assert channel not in code, f"{name} uses {channel}"


@pytest.mark.parametrize("name", REPORTING_SCRIPTS)
def test_the_shim_logs_the_error_class_and_never_the_error_object(name: str) -> None:
    """An Error's ``message`` and ``stack`` are unbounded.

    They can carry an uploaded schedule's filename, a fragment of an
    extracted document, or a model reply. ``error.name`` is an error
    class, which §2d names as permitted.
    """
    code = _code(name)
    assert 'error && error.name ? error.name : "UnknownError"' in code
    assert "console.error(error)" not in code
    assert "error.message" not in code, f"{name} logs or renders an Error message"
    assert "error.stack" not in code


# ---------------------------------------------------------------------------
# 3. The five terminal handlers bind their error
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "terminal", "inner"),
    [
        ("upload.js", 3, 3),
        ("classification_toggle.js", 1, 1),
        ("ai_narrative.js", 1, 2),
    ],
)
def test_terminal_handlers_bind_the_error_and_inner_ones_are_left_alone(
    name: str, terminal: int, inner: int
) -> None:
    """Four of five terminal handlers used to discard the Error entirely.

    The parameterless inner handlers are a different thing: each covers
    exactly one failure mode — a body that will not parse — and returns
    a sentinel. A catch covering one failure mode is not a conflation,
    and widening them would buy nothing. This asserts both populations
    so a later session does not "fix" the half that is already correct.
    """
    code = _code(name)
    assert code.count(".catch(function (error) {") == terminal
    assert code.count(".catch(function () {") == inner


def test_chat_uses_try_catch_rather_than_promise_handlers() -> None:
    """chat.js is async/await throughout; it has no ``.catch`` chain."""
    code = _code("chat.js")
    assert ".catch(" not in code
    assert code.count("} catch (error) {") >= 4


# ---------------------------------------------------------------------------
# 4. Transport is never reported as failure of work the server completed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "flags"),
    [("upload.js", 3), ("classification_toggle.js", 1), ("ai_narrative.js", 1)],
)
def test_each_request_carries_a_per_call_phase_flag(name: str, flags: int) -> None:
    """Declared per call, never at module scope.

    Two concurrent uploads sharing one flag would let the second report
    the first's outcome.
    """
    code = _code(name)
    assert code.count("var succeeded = false;") == flags
    assert code.count("succeeded = true;") == flags


def test_upload_does_not_report_a_stored_file_as_a_failed_upload() -> None:
    """A throw in ``appendFileRow`` follows a 201. The file is on the server."""
    code = _code("upload.js")
    assert "Upload completed on the server, but this page could not be " in code
    assert "Upload failed — could not reach the server." in code


def test_remove_does_not_report_a_deleted_file_as_still_present() -> None:
    """A throw in ``removeChild`` follows a 204. The file is already gone."""
    code = _code("upload.js")
    assert "The file was removed on the server, but this page could not " in code


def test_classification_never_denies_a_change_the_server_accepted() -> None:
    """The most consequential instance in the tree.

    The handler used to print "Network or server error" for a CUI
    classification change the server accepted with 200 — telling an
    analyst the classification did not change when it did.
    """
    code = _code("classification_toggle.js")
    assert "The classification WAS changed on the server" in code
    assert "the classification was not " in code.lower()
    # The old message conflated both directions under one string.
    assert code.count('"Network or server error. Please try again.";') == 0


# ---------------------------------------------------------------------------
# 5. Regressions the remedy itself could introduce
# ---------------------------------------------------------------------------


def test_ai_narrative_still_discriminates_a_timeout() -> None:
    """The abort branch predates this work and must survive it."""
    code = _code("ai_narrative.js")
    assert 'error.name === "AbortError"' in code
    assert "AI narrative request timed out. Please try again." in code
    abort_at = code.index('error.name === "AbortError"')
    succeeded_at = code.index("} else if (succeeded) {")
    assert abort_at < succeeded_at, "a timeout must be classified before the phase split"


def test_ai_narrative_unparseable_200_is_not_reported_as_success() -> None:
    """A 200 with a body that will not parse is a bad response.

    Marking it post-success would tell the analyst to reload, which
    cannot help when the server is the thing producing garbage.
    """
    code = _code("ai_narrative.js")
    assert "AI narrative response could not be read. Please try again." in code


def test_chat_api_reports_whether_the_server_was_reached() -> None:
    code = _code("chat.js")
    assert "return { ok: false, status: 0, body: null, reached: false };" in code
    assert "reached: true" in code


def test_chat_rail_is_not_blanked_when_the_server_is_unreachable() -> None:
    """Clearing the rail on a failed refresh looks like lost work.

    ``refreshRail`` destructured only ``body``; a null body yielded an
    empty list and wiped the rail, which on screen is indistinguishable
    from the analyst's conversations having been deleted.
    """
    code = _code("chat.js")
    guard = code.index('const { ok, body } = await api("GET", "/chat/conversations");')
    blank = code.index('el.rail.textContent = "";')
    assert guard < blank
    assert "if (!ok) {" in code[guard:blank]
    assert "return;" in code[guard:blank]


def test_chat_send_frees_the_composer_however_a_question_ends() -> None:
    """``running`` is claimed before anything is waited for.

    It is let go in one place, the ``finally`` around everything that can go
    wrong, and before anything there that draws. It used to be let go in
    each branch, and one that was missed left the composer dead until the
    page was reloaded.
    """
    code = _code("chat.js")
    assert "Message not sent — the server was not reached." in code
    assert code.count("running = run;") == 1
    assert code.count("running = null;") == 2  # its declaration, and this
    after = code[code.index("whole = await ask(run);"):]
    let_go = after.index("running = null;")
    assert after.index("} finally {") < let_go < after.index("removeSign(run);")


def test_chat_upload_clears_the_hint_when_the_server_is_unreachable() -> None:
    """Otherwise the hint reads "Extracting …" for the rest of the session."""
    code = _code("chat.js")
    assert "— the server was not reached.`" in code
    hint = code.index("Could not upload ")
    assert 'el.hint.textContent = "";' in code[hint - 300 : hint]
