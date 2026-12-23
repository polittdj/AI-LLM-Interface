"""The chat while a question is being answered, as the analyst sees it.

The operator, 2026-12-23, after a first question that took 36 seconds: *"I want
the Analyst AI tool to show some type of indicator that shows that it is
thinking when it is working so that I don't think its doing nothing or stuck. I
also want it to have the same setup as Claude does where I can pick the model
and enter responses where it holds them in memory until its finished or I can
send then by hitting a button and the other features as well."*

The server and the page are those of
``tests/test_question_before_the_file_browser.py``: a stand-in for the model
that waits where the test tells it to.
"""

# The fixtures are imported, and a test names them again.
# ruff: noqa: F811

from __future__ import annotations

import json
import re

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Page, Route, expect  # noqa: E402

from app.ai.base import CuiViolationError  # noqa: E402
from tests.test_question_before_the_file_browser import (  # noqa: E402, F401
    ANSWER,
    CONNECTION_LOST,
    FIRST,
    QUESTION,
    REV_C,
    REV_D,
    WAIT_FOR_C_AND_D,
    WITHIN,
    _ask,
    _box,
    _drop,
    _new_chat,
    _open,
    _rail,
    _Server,
    _shows,
    _turns,
    live_server,
    page,
    server,
)

pytestmark = pytest.mark.browser

STOPPED = "Not complete: it was stopped before the end."
HALF = "The first half"


def _stage(page: Page, text: str) -> None:
    expect(page.locator("#working-stage")).to_have_text(text, timeout=WITHIN)


def _idle(page: Page) -> None:
    expect(page.locator("#working")).to_be_hidden(timeout=WITHIN)


def _held(page: Page, *texts: str) -> None:
    _shows(page.locator("#held-list .held-text"), *texts)


def _press(page: Page, text: str, button: str) -> None:
    page.get_by_role("button", name=f"{button}: {text}", exact=True).click()


# ---------------------------------------------------------------------------
# the sign
# ---------------------------------------------------------------------------


def test_the_page_shows_that_it_is_working_from_the_moment_of_sending(
    page: Page, server: _Server
) -> None:
    page.clock.install()
    gate = server.hold("gate")
    first_word = server.hold("first word")
    answering = server.hold("answer")
    _idle(page)
    _ask(page, QUESTION)
    _stage(page, "Sending the question")
    expect(_turns(page, "working")).to_have_count(1, timeout=WITHIN)
    seconds = page.locator("#working-time")
    expect(seconds).to_have_text("0 s", timeout=WITHIN)
    gate.reached()
    page.clock.run_for(5_000)  # nothing comes from the server yet
    expect(seconds).to_have_text("5 s", timeout=WITHIN)

    gate.release()
    first_word.reached()
    _stage(page, "Waiting for the model")
    page.clock.run_for(31_000)
    expect(seconds).to_have_text("36 s", timeout=WITHIN)
    page.clock.run_for(30_000)
    expect(seconds).to_have_text("1 min 06 s", timeout=WITHIN)

    first_word.release()
    page.clock.run_for(1_000)
    _stage(page, "Answering")
    _shows(_turns(page, "working"))
    answering.release()
    _shows(_turns(page, "assistant"), ANSWER)
    _idle(page)


def test_the_sign_says_which_conversation_is_being_answered(
    page: Page, server: _Server
) -> None:
    first_word = server.hold("first word")
    _ask(page, QUESTION)
    first_word.reached()
    _new_chat(page)
    _stage(page, f'Waiting for the model, in "{QUESTION}"')
    _shows(_turns(page, "working"))
    _open(page, QUESTION)
    _stage(page, "Waiting for the model")
    expect(_turns(page, "working")).to_have_count(1, timeout=WITHIN)


def test_the_transcript_stays_where_the_analyst_has_scrolled_to(
    page: Page, server: _Server
) -> None:
    _ask(page, FIRST + "\nand so on" * 100)
    _shows(_turns(page, "assistant"), ANSWER)
    first_word = server.hold("first word")
    answering = server.hold("answer")
    _ask(page, QUESTION)
    first_word.reached()
    transcript = page.locator("#transcript")
    transcript.evaluate("(element) => { element.scrollTop = 0; }")
    first_word.release()

    to_the_end = page.locator("#latest")
    to_the_end.wait_for()
    assert transcript.evaluate("(element) => element.scrollTop") == 0
    to_the_end.click()
    expect(to_the_end).to_be_hidden(timeout=WITHIN)
    assert transcript.evaluate(
        "(e) => e.scrollHeight - e.scrollTop - e.clientHeight < 2"
    )
    answering.release()
    _idle(page)


def test_the_held_messages_do_not_cover_the_end_of_the_answer(
    page: Page, server: _Server
) -> None:
    server.hold("answer")
    _ask(page, FIRST + "\nand so on" * 100)
    _shows(_turns(page, "assistant"), HALF)
    for number in range(4):
        _ask(page, f"Held {number}")
    expect(_turns(page, "assistant")).to_be_in_viewport(ratio=1, timeout=WITHIN)
    page.click("#stop")
    expect(page.locator(".ending")).to_be_in_viewport(ratio=1, timeout=WITHIN)


@pytest.mark.parametrize("by", [10, 100])
def test_scrolling_up_however_slowly_is_not_undone(
    page: Page, server: _Server, monkeypatch, by: int
) -> None:
    """Ten pixels at a time it was, by every word that came."""
    answering = server.hold("answer")
    _ask(page, FIRST + "\nand so on" * 100)
    _shows(_turns(page, "assistant"), HALF)
    transcript = page.locator("#transcript")
    box = transcript.bounding_box()
    page.mouse.move(box["x"] + 50, box["y"] + 50)
    for _ in range(12):
        top = transcript.evaluate("(element) => element.scrollTop")
        page.mouse.wheel(0, -by)
        page.wait_for_function(
            "(top) => document.getElementById('transcript').scrollTop < top", arg=top
        )
    answering.release()
    _shows(_turns(page, "assistant"), ANSWER)
    _idle(page)
    # The line over the box is gone, and gave the transcript its room back.
    from_the_end = transcript.evaluate("(e) => e.scrollHeight - e.scrollTop - e.clientHeight")
    assert from_the_end > 6 * by


def test_a_held_message_that_goes_by_itself_does_not_take_the_reader_along(
    page: Page, server: _Server
) -> None:
    answering = server.hold("answer")
    _ask(page, FIRST + "\nand so on" * 100)
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    transcript = page.locator("#transcript")
    transcript.evaluate("(element) => { element.scrollTop = 0; }")
    answering.release()
    _shows(_turns(page, "assistant"), ANSWER, ANSWER)
    _idle(page)
    assert transcript.evaluate("(element) => element.scrollTop") == 0


# ---------------------------------------------------------------------------
# stop
# ---------------------------------------------------------------------------


def test_stop_keeps_what_has_arrived_and_says_that_it_is_not_all(
    page: Page, server: _Server
) -> None:
    server.hold("answer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), HALF)
    page.click("#stop")
    _idle(page)
    _shows(_turns(page, "assistant"), HALF)
    _shows(page.locator(".ending"), STOPPED)
    _shows(_turns(page, "error"))

    # And it is still said when the conversation is opened again.
    _new_chat(page)
    _open(page, QUESTION)
    _shows(_turns(page, "assistant"), HALF)
    _shows(page.locator(".ending"), STOPPED)


def test_stop_before_the_first_word(page: Page, server: _Server) -> None:
    first_word = server.hold("first word")
    _ask(page, QUESTION)
    first_word.reached()
    page.click("#stop")
    _shows(_turns(page, "assistant"), "No answer: it was stopped before the end.")
    _shows(_turns(page, "working"))


def test_stop_works_when_the_server_cannot_be_told(page: Page, server: _Server) -> None:
    server.hold("answer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), HALF)
    page.route("**/stop", lambda route: route.abort())
    page.click("#stop")
    _idle(page)
    _shows(_turns(page, "assistant"), HALF)
    _shows(_turns(page, "error"), CONNECTION_LOST)


def test_stop_while_the_first_conversation_is_being_made(
    page: Page, server: _Server
) -> None:
    making = server.hold("make the conversation")
    _ask(page, QUESTION)
    making.reached()
    page.click("#stop")
    making.release()
    _idle(page)
    assert _box(page) == QUESTION
    _shows(_turns(page, "user"))
    assert server.asked == []


def test_clearing_the_session_ends_the_answer(page: Page, server: _Server) -> None:
    server.hold("answer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "And then?")
    with page.expect_response("**/stop") as told:
        page.click("#clear-all")
    assert told.value.status == 202
    _idle(page)
    _held(page)
    expect(_rail(page)).to_have_count(0, timeout=WITHIN)
    assert len(server.asked) == 1

    # Nor does what was held come back with the next answer.
    server._at.pop("answer")
    sent: list[str] = []
    page.on(
        "request",
        lambda request: sent.append(json.loads(request.post_data)["content"])
        if request.url.endswith("/messages")
        else None,
    )
    _ask(page, "A new start")
    _shows(_turns(page, "assistant"), ANSWER)
    expect(_rail(page)).to_contain_text("2 messages", timeout=WITHIN)
    _idle(page)
    assert sent == ["A new start"]


# ---------------------------------------------------------------------------
# messages held during an answer
# ---------------------------------------------------------------------------


def test_messages_sent_during_an_answer_are_held_and_follow_in_order(
    page: Page, server: _Server
) -> None:
    answering = server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    expect(page.locator("#send")).to_have_text("Hold", timeout=WITHIN)
    _ask(page, "Two")
    page.fill("#composer-input", "Three")
    page.click("#send")
    _held(page, "Two", "Three")
    assert _box(page) == ""
    assert len(server.asked) == 1

    answering.release()
    _shows(_turns(page, "assistant"), ANSWER, ANSWER, ANSWER)
    _shows(_turns(page, "user"), "One", "Two", "Three")
    _held(page)
    # Each was asked after the answer before it had been kept.
    assert server.asked[2].endswith(f"One\n{ANSWER}\nTwo\n{ANSWER}\nThree")
    expect(page.locator("#send")).to_have_text("Send", timeout=WITHIN)


def test_a_held_message_can_be_sent_at_once(page: Page, server: _Server) -> None:
    server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    _ask(page, "Three")
    server._at.pop("answer")  # the next one is not held up
    _press(page, "Three", "Send now")
    _shows(_turns(page, "assistant"), HALF, ANSWER, ANSWER)
    _shows(_turns(page, "user"), "One", "Three", "Two")
    # The half answer was kept, and marked, before the next question went.
    assert server.asked[1].endswith(f"One\n{HALF}\n\n[{STOPPED}]\nThree")


def test_after_a_stop_the_held_messages_wait(page: Page, server: _Server) -> None:
    """They were written for an answer that never came."""
    answering = server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    page.click("#stop")
    _idle(page)
    _held(page, "Two")
    expect(page.locator("#held-state")).to_contain_text("Press Send now", timeout=WITHIN)
    assert len(server.asked) == 1

    answering.release()
    _press(page, "Two", "Send now")
    _shows(_turns(page, "assistant"), HALF, ANSWER)
    _held(page)


def test_a_stop_that_comes_too_late_still_keeps_the_held_messages(
    page: Page, server: _Server
) -> None:
    """The answer had ended by the time the server heard of it, and was whole."""
    answering = server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    page.route("**/stop", lambda route: answering.release() or route.fulfill(json={}))
    page.click("#stop")
    _shows(_turns(page, "assistant"), ANSWER)
    _idle(page)
    _held(page, "Two")
    assert len(server.asked) == 1


def test_after_a_failure_the_held_messages_wait(page: Page, server: _Server) -> None:
    answering = server.hold("answer")
    server.failure = RuntimeError("The gateway gave up.")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    answering.release()
    _shows(_turns(page, "error"), "The gateway gave up.")
    _idle(page)
    _held(page, "Two")
    assert len(server.asked) == 1


def test_a_held_message_can_be_edited_and_removed(page: Page, server: _Server) -> None:
    server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "  Two\nlines")
    _ask(page, "Three")
    _press(page, "Three", "Remove")
    page.fill("#composer-input", "Half typed")
    page.locator("#held-list li").get_by_text("Edit").click()
    _held(page)
    assert _box(page) == "Half typed\n\n  Two\nlines"
    expect(page.locator("#composer-input")).to_be_focused(timeout=WITHIN)


def test_a_double_click_removes_one_held_message(page: Page, server: _Server) -> None:
    server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    texts = list("ABCDEFGHIJ")  # so many that the next one moves up under the pointer
    for text in texts:
        _ask(page, text)
    page.get_by_role("button", name="Remove: A", exact=True).dblclick()
    _held(page, *texts[1:])


def test_a_held_message_stays_with_its_conversation(page: Page, server: _Server) -> None:
    answering = server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    _new_chat(page)
    _held(page)
    answering.release()
    expect(_rail(page, "One")).to_contain_text("4 messages", timeout=WITHIN)
    _shows(_turns(page, "user"))
    _open(page, "One")
    _shows(_turns(page, "user"), "One", "Two")
    _shows(_turns(page, "assistant"), ANSWER, ANSWER)


def test_a_held_message_does_not_go_without_a_file_that_is_being_read(
    page: Page, server: _Server
) -> None:
    answering = server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    reading = server.hold("read Rev C.xer")
    _drop(page, REV_C, REV_D)
    reading.reached()
    answering.release()
    # Both, though the server knows of the first alone.
    _shows(_turns(page, "error"), WAIT_FOR_C_AND_D)
    _held(page, "Two")

    reading.release()
    expect(page.locator("#attachment-list li")).to_have_count(2, timeout=WITHIN)
    assert len(server.asked) == 1
    _press(page, "Two", "Send now")
    _shows(_turns(page, "assistant"), ANSWER, ANSWER)
    assert "Set steel" in server.asked[1]


def test_a_held_message_that_is_refused_is_held_again(page: Page, server: _Server) -> None:
    answering = server.hold("answer")
    _ask(page, "One")
    _shows(_turns(page, "assistant"), HALF)
    _ask(page, "Two")
    _ask(page, "Three")
    server.refusal = CuiViolationError("A made-up reason.")
    answering.release()
    _shows(_turns(page, "error"), "A made-up reason.")
    _held(page, "Two", "Three")
    _shows(_turns(page, "user"), "One")
    assert _box(page) == ""


def test_two_questions_while_the_first_conversation_is_being_made(
    page: Page, server: _Server
) -> None:
    """Both went out side by side, and neither saw the other's answer."""
    making = server.hold("make the conversation")
    _ask(page, "One")
    making.reached()
    _ask(page, "Two")
    _held(page, "Two")
    making.release()
    _shows(_turns(page, "assistant"), ANSWER, ANSWER)
    _shows(_turns(page, "user"), "One", "Two")
    expect(_rail(page)).to_have_count(1, timeout=WITHIN)
    assert server.asked[1].endswith(f"One\n{ANSWER}\nTwo")


@pytest.mark.parametrize("then", ["the same page", "a new chat"])
def test_questions_are_kept_when_no_conversation_can_be_made(
    page: Page, server: _Server, then: str
) -> None:
    replies = []
    page.route(
        "**/chat/conversations",
        lambda route: replies.append(route) if route.request.method == "POST" else route.fallback(),
    )
    _ask(page, "One")
    _ask(page, "Two")
    page.wait_for_timeout(0)
    replies[0].abort()
    _shows(
        _turns(page, "error"),
        "Could not start a new conversation — the server was not reached.",
    )
    assert _box(page) == "One"
    _held(page, "Two")
    page.unroute("**/chat/conversations")
    if then == "the same page":
        page.click("#send")
        _shows(_turns(page, "user"), "One", "Two")
        _shows(_turns(page, "assistant"), ANSWER, ANSWER)
        return
    # It vanished from every screen, and blocked all that was held after it.
    _new_chat(page)
    _held(page, "Two")
    _press(page, "Two", "Send now")
    _shows(_turns(page, "user"), "Two")
    _shows(_turns(page, "assistant"), ANSWER)
    _held(page)


# ---------------------------------------------------------------------------
# the models
# ---------------------------------------------------------------------------

LISTED = ["fam-2", "fam-1", "other-9"]


class _Settings:
    """The settings as the server would keep them, without a gateway."""

    def __init__(self, page: Page, *, listed: bool = True, model: str | None = "fam-1"):
        self.model = model
        self.listed = listed
        self.attested = True
        page.route("**/ai-settings", self._serve)
        page.route("**/ai-settings/test", self._test)
        page.reload()

    def _state(self) -> dict:
        return {
            "classification": "cui",
            "selected_gateway_id": "gw",
            "selected_model": self.model,
            "models": LISTED if self.listed else [],
            "operator_attested": self.attested,
            "credential": "sk-… (9 characters)",
            "credential_present": True,
            "gateways": [
                {
                    "id": "gw",
                    "label": "Gateway",
                    "base_url": "https://gateway.invalid",
                    "usable_for_classification": True,
                    "problems": [],
                    "advisories": [],
                }
            ],
        }

    def _serve(self, route: Route) -> None:
        if route.request.method == "POST":
            self.model = json.loads(route.request.post_data).get("model", self.model)
        route.fulfill(json=self._state())

    def _test(self, route: Route) -> None:
        self.listed = True
        route.fulfill(
            json={
                "ok": True,
                "models": [*LISTED, "text-embedding-9"],
                "chat_models": LISTED,
                "credential": "sk-… (9 characters)",
            }
        )


def _asked_for(page: Page) -> list[str | None]:
    models: list[str | None] = []
    page.on(
        "request",
        lambda request: models.append(json.loads(request.post_data)["model"])
        if request.url.endswith("/messages")
        else None,
    )
    return models


def test_the_picked_model_is_the_one_that_is_asked(page: Page, server: _Server) -> None:
    settings = _Settings(page)
    asked_for = _asked_for(page)
    picker = page.locator("#model-picker")
    expect(picker).to_have_value("fam-1", timeout=WITHIN)
    assert picker.locator("optgroup").evaluate_all("(all) => all.map((g) => g.label)") == [
        "fam",
        "other",
    ]
    _ask(page, "One")
    _shows(_turns(page, "assistant"), ANSWER)
    picker.select_option("other-9")
    _ask(page, "Two")
    _shows(_turns(page, "assistant"), ANSWER, ANSWER)
    assert asked_for == ["fam-1", "other-9"]
    expect(picker).to_have_value("other-9", timeout=WITHIN)
    assert settings.model == "other-9"


@pytest.mark.parametrize("late", ["POST", "GET"])
def test_an_earlier_pick_does_not_come_back(page: Page, server: _Server, late: str) -> None:
    """The server's answer to it did, and the next question went to that model.

    What comes late is the answer to the pick, or the settings asked for after
    it.
    """
    _Settings(page)
    picker = page.locator("#model-picker")
    expect(picker).to_have_value("fam-1", timeout=WITHIN)
    waiting: list[Route] = []
    first = {"selected_model": "fam-2", "selected_gateway_id": "gw", "models": LISTED}

    def hold(route: Route) -> None:
        if route.request.method == late:
            waiting.append(route)
        elif route.request.method == "POST" and "other-9" in route.request.post_data:
            pass  # still on its way
        else:
            route.fulfill(json={})

    page.route("**/ai-settings", hold)
    picker.select_option("fam-2")
    while not waiting:
        page.wait_for_timeout(10)
    picker.select_option("other-9")
    waiting[0].fulfill(json={**first, "classification": "cui", "gateways": []})
    page.wait_for_timeout(150)
    expect(picker).to_have_value("other-9", timeout=WITHIN)


def test_a_model_that_has_not_been_saved_yet_is_still_the_one_that_is_asked(
    page: Page, server: _Server
) -> None:
    _Settings(page)
    asked_for = _asked_for(page)
    expect(page.locator("#model-picker")).to_have_value("fam-1", timeout=WITHIN)
    page.route("**/ai-settings", lambda route: None)  # never answered
    page.select_option("#model-picker", "fam-2")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    assert asked_for == ["fam-2"]


@pytest.mark.parametrize("listed", [True, False], ids=["listed before", "first time"])
def test_testing_the_connection_keeps_the_model(page: Page, listed: bool) -> None:
    """It selected the first of the list, and Save then stored that one."""
    settings = _Settings(page, listed=listed)
    expect(page.locator("#model-picker")).to_have_value("fam-1", timeout=WITHIN)
    page.click("#open-settings")
    expect(page.locator("#attested")).to_be_checked(timeout=WITHIN)
    page.click("#test-connection")
    status = page.locator("#settings-status")
    expect(status).to_contain_text("3 model(s) available, and 1 not for chat", timeout=WITHIN)
    expect(page.locator("#model-select")).to_have_value("fam-1", timeout=WITHIN)
    page.click("#save-settings")
    expect(status).to_contain_text("Saved.", timeout=WITHIN)
    assert settings.model == "fam-1"
    expect(page.locator("#model-picker")).to_have_value("fam-1", timeout=WITHIN)


def test_testing_the_connection_picks_no_model_by_itself(page: Page) -> None:
    settings = _Settings(page, listed=False, model=None)
    page.click("#open-settings")
    expect(page.locator("#attested")).to_be_checked(timeout=WITHIN)
    page.click("#test-connection")
    expect(page.locator("#settings-status")).to_contain_text("Reachable", timeout=WITHIN)
    page.click("#save-settings")
    expect(page.locator("#settings-status")).to_have_text("Saved.", timeout=WITHIN)
    assert settings.model is None
    expect(page.locator("#model-picker option:checked")).to_have_text(
        "Choose a model…", timeout=WITHIN
    )


def test_a_model_the_gateway_does_not_list_is_kept_and_marked(page: Page) -> None:
    _Settings(page, model="gone-1")
    expect(page.locator("#model-picker option:checked")).to_have_text(
        "gone-1 (not in the gateway's list)", timeout=WITHIN
    )


def test_the_list_can_be_got_from_the_picker(page: Page) -> None:
    _Settings(page, listed=False, model=None)
    picker = page.locator("#model-picker")
    expect(picker.locator("option")).to_have_count(2, timeout=WITHIN)
    picker.select_option(index=1)
    expect(picker.locator("optgroup option")).to_have_count(3, timeout=WITHIN)
    expect(picker).to_have_value("", timeout=WITHIN)


def test_without_a_gateway_there_is_nothing_to_pick(page: Page) -> None:
    expect(page.locator("#model-picker")).to_be_disabled(timeout=WITHIN)
    expect(page.locator("#model-picker")).to_have_text(re.compile("Local model"))


# ---------------------------------------------------------------------------
# the reply
# ---------------------------------------------------------------------------


def _reply(page: Page, server: _Server, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    """Have the model say ``text``, in pieces, and wait for the end of it."""
    import app.routes.chat as chat_route
    from tests._utils import StubAIClient

    class _Says(StubAIClient):
        model = "made-up-1"

        def chat(self, messages):
            for at in range(0, len(text), 7):
                yield text[at : at + 7]

    monkeypatch.setattr(chat_route, "select_client", lambda *a, **k: _Says())
    _ask(page, QUESTION)
    page.locator(".turn.assistant .by").wait_for()
    _idle(page)


def _cells(page: Page) -> list[list[str]]:
    return page.locator(".turn.assistant tr").evaluate_all(
        "(rows) => rows.map((row) => [...row.cells].map((cell) => cell.innerText))"
    )


TABLE = """Two tasks finish last.

| UID | Task | Finish | Slack |
|---:|:---|---|---|
| 7 | **Pour** the `A|B` slab | 5/1/2027 | -5 d |
| 9 | a \\| b | =1+1 | 0 d | extra |
| 11 | Set_steel_now |

That is all."""


def test_a_table_is_shown_as_a_table_and_loses_nothing(
    page: Page, server: _Server, monkeypatch
) -> None:
    _reply(page, server, monkeypatch, TABLE)
    assert _cells(page) == [
        ["UID", "Task", "Finish", "Slack"],
        ["7", "Pour the `A", "B` slab", "5/1/2027", "-5 d"],
        ["9", "a | b", "=1+1", "0 d", "extra"],
        ["11", "Set_steel_now"],
    ]
    _shows(page.locator(".turn.assistant p"), "Two tasks finish last.", "That is all.")
    assert page.locator(".turn.assistant strong").all_inner_texts() == ["Pour"]
    _new_chat(page)
    _open(page, QUESTION)
    assert len(_cells(page)) == 4


def test_nothing_in_a_reply_becomes_an_element_of_its_own(
    page: Page, server: _Server, monkeypatch
) -> None:
    hostile = (
        "<img src=x onerror=\"window.hit = 1\"> <script>window.hit = 1</script>\n\n"
        "![p](https://out.invalid/p.png) [here](javascript:window.hit=1)\n\n"
        "| <b>a</b> | b |\n|---|---|\n| <img src=x onerror=window.hit=1> | x<br>y |"
    )
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    _reply(page, server, monkeypatch, hostile)
    body = page.locator(".turn.assistant .body")
    assert body.locator("img, script, a, b").count() == 0
    assert page.evaluate("() => window.hit") is None
    assert not [url for url in asked if "invalid" in url]
    text = body.inner_text()
    for piece in hostile.replace("<br>", "\n").split("\n")[:3]:
        assert piece in text
    assert _cells(page)[1] == ["<img src=x onerror=window.hit=1>", "x\ny"]


@pytest.mark.parametrize(
    "text",
    [
        "x**2 + y**2 and 2*3*4",
        r"C:\Tool\*.mpp and C:\_x and *.xer",
        "Task_Name_1 and __init__",
        "> 10 days late, or >5",
        ">  10 days late",
        "> -5 days of float\n> five days",
        "del *.* /s, *.mpp;*.xer and (*.mpp,*.xer)",
        "(BCWP/BCWS)*100*(1-x) and (EF-ES)*8*(rate)",
        "$(a)**2**(b)",
        "days*8* and (a)**2** more",
        "UID 7 (*) and UID 9 (*) are critical, UID 8 (**) and UID 6 (**) are not",
        "Finish* and Start*, *see below",
        "# of tasks: 12",
        "| no | divider |",
        "a **b and `c",
        "=1+1",
    ],
)
def test_what_only_looks_like_a_mark_is_shown_as_it_was_written(
    page: Page, server: _Server, monkeypatch, text: str
) -> None:
    _reply(page, server, monkeypatch, text)
    _shows(_turns(page, "assistant"), text)


def test_headings_lists_and_code(page: Page, server: _Server, monkeypatch) -> None:
    _reply(
        page,
        server,
        monkeypatch,
        "## Late *now*\n\n3. three\n   - under\n     more\n\n7. seven\n\n- a\n- b\n\n"
        "```sql\n| not | a table |\n|---|---|\n**raw**\n```\n\n---",
    )
    found = page.locator(".turn.assistant .body").evaluate(
        """(body) => ({
          tags: [...body.children].map((child) => child.tagName),
          numbers: [...body.querySelectorAll("ol > li")].map((li) => li.value),
          under: body.querySelector("ol ul").innerText,
          code: body.querySelector("pre").textContent,
          marker: getComputedStyle(body.querySelector(":scope > ul")).listStyleType,
        })"""
    )
    assert found == {
        "tags": ["H4", "OL", "UL", "DIV", "HR"],
        "numbers": [3, 7],
        "under": "under\nmore",
        "code": "| not | a table |\n|---|---|\n**raw**",
        "marker": '"-  "',
    }


@pytest.mark.parametrize(
    ("text", "bold", "italic"),
    [
        ("**-4 d**, (**A1000**) and **$5,000**.", ["-4 d", "A1000", "$5,000"], []),
        ("*Tasks 301-420* and **both *at* once**", ["both at once"], ["Tasks 301-420", "at"]),
    ],
)
def test_bold_and_italic(
    page: Page, server: _Server, monkeypatch, text, bold, italic
) -> None:
    _reply(page, server, monkeypatch, text)
    body = page.locator(".turn.assistant .body")
    assert body.locator("strong").all_inner_texts() == bold
    assert body.locator("em").all_inner_texts() == italic
    assert body.inner_text() == text.replace("*", "")


_DRAWN = """
([part, times, last]) => {
  const place = document.createElement("div");
  const text = part.repeat(times) + last;
  const started = performance.now();
  window.Reply.draw(place, text);
  const letters = (all) => all.replace(/[^a-z]/g, "");
  return {
    ms: performance.now() - started,
    elements: place.querySelectorAll("*").length,
    whole: letters(place.textContent) === letters(text),
  };
}
"""


@pytest.mark.parametrize(
    ("part", "times", "last"),
    [
        ("- ", 1000, "a"),
        ("> ", 2000, "a"),
        ("1. ", 2000, "a"),
        ("|a" * 100 + "|\n" + "|-" * 100 + "|\n" + "|b\n" * 2000, 1, ""),
        (" **a", 50_000, ""),
        (" *a", 60_000, ""),
        (" `a", 60_000, ""),
        ("~", 200_000, "`"),
        ("```" + " " * 100_000, 1, "`a"),
        ("|a|\n|" + " " * 100_000, 1, "-"),
        ("- a\n" + "\n" * 50_000, 1, "b"),
        ("- a\n", 20_000, ""),
        ("a b c.\n", 25_000, ""),
    ],
)
def test_no_reply_can_hold_the_page_up(page: Page, part: str, times: int, last: str) -> None:
    """Two thousand characters of dashes took the page down, and a table of eight
    thousand needed two million cells."""
    drawn = page.evaluate(_DRAWN, [part, times, last])
    assert drawn["whole"]
    assert drawn["ms"] < 2_000
    assert drawn["elements"] < 70_000


def test_an_answer_says_which_model_gave_it_and_how_long_it_took(
    page: Page, server: _Server, monkeypatch
) -> None:
    _reply(page, server, monkeypatch, "Yes.")
    by = page.locator(".turn.assistant .by")
    expect(by).to_have_text(re.compile(r"^_Says / made-up-1 · \d+ s$"))
    _new_chat(page)
    _open(page, QUESTION)
    expect(by).to_have_text(re.compile(r"^_Says / made-up-1 · \d+ s$"))


_CLIPBOARD = """
async () => {
  const [item] = await navigator.clipboard.read();
  const read = async (kind) =>
    item.types.includes(kind) ? (await item.getType(kind)).text() : null;
  return [await read("text/plain"), await read("text/html")];
}
"""


@pytest.mark.parametrize(
    "formula", ["", "=1+1", "+A1", "@SUM(1)", "-A1", "x<br>=1+1", "x |\n\n=HYPERLINK(1)\n\n|"]
)
def test_copy_gives_the_text_and_the_table(
    page: Page, server: _Server, monkeypatch, formula: str
) -> None:
    """A cell written to be a formula would run in Excel, so then no cells."""
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    text = TABLE.replace("=1+1", formula or "5/2/2027")
    _reply(page, server, monkeypatch, text)
    page.click(".turn.assistant .copy")
    said = "Copied as plain text" if formula else "Copied"
    expect(page.locator(".turn.assistant .copy")).to_have_text(said, timeout=WITHIN)
    plain, markup = page.evaluate(_CLIPBOARD)
    assert plain == text
    if formula:
        assert markup is None
    else:
        assert "<table" in markup and "5/2/2027</td>" in markup


def test_copy_takes_along_that_the_answer_is_not_complete(
    page: Page, server: _Server
) -> None:
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    server.hold("answer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), HALF)
    page.click("#stop")
    page.click(".turn.assistant .copy")
    expect(page.locator(".turn.assistant .copy")).to_have_text("Copied", timeout=WITHIN)
    assert page.evaluate(_CLIPBOARD) == [f"{HALF}\n\n[{STOPPED}]", None]


def test_a_reply_that_cannot_be_drawn_is_shown_as_it_came(
    page: Page, server: _Server, monkeypatch
) -> None:
    page.evaluate("() => { window.Reply.draw = () => { throw new Error('made up'); }; }")
    _reply(page, server, monkeypatch, "**All** of it")
    _shows(_turns(page, "assistant"), "**All** of it")
