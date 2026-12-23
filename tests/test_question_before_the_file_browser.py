"""A question asked before its file has been read, as the analyst sees it.

A schedule takes minutes to read and the composer stays usable all the
while. A question sent in that time was answered without the file, and
nothing said so. The server refuses it now (``tests/test_chat.py``). The
page refuses it first, because only the page knows the rest of a drop: the
server learns of a file when its turn comes.

Refusing must not lose anything. So these tests look at the box, the
transcript and the tray, and at what the model was handed, which is the
one place that says whether the file went with the question.

A read takes minutes, so the analyst looks at other conversations while it
runs. What comes of a file or a question belongs to the one it was for, and
the tests go away and come back at every point where that can go wrong.

A slow read is a stand-in on the server that waits until the test lets it
go on. Nothing here sleeps for a fixed time.
"""

from __future__ import annotations

import os
import pathlib
import socket
import threading
from collections.abc import Callable, Iterator

import flask
import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Locator, Page, Route, expect  # noqa: E402

import app.routes.chat as chat_route  # noqa: E402
from app.ai.base import CuiViolationError  # noqa: E402
from app.chat.conversation import ConversationStore  # noqa: E402
from app.projects.store import ProjectStore  # noqa: E402
from tests._utils import StubAIClient  # noqa: E402

pytestmark = pytest.mark.browser

SECONDS = 10
"""How long one side waits for the other before the test counts as broken."""
WITHIN = SECONDS * 1000


def _xer(activity: str) -> str:
    return f"%T\tTASK\n%F\ttask_code\ttask_name\n%R\tA1000\t{activity}\n%E"


File = tuple[str, str]
REV_B: File = ("Rev B.xer", _xer("Excavate"))
REV_C: File = ("Rev C.xer", _xer("Pour footings"))
REV_D: File = ("Rev D.xer", _xer("Set steel"))
EMPTY: File = ("empty.xer", "no records")

FIRST = "First enquiry"
QUESTION = "Which tasks slipped?"
ANSWER = "The first half and the rest."

WAIT_FOR_REV_B = (
    "Not sent: Rev B.xer is still being read, and the answer would have been "
    "given without it. Send the question again when the file is listed under "
    "Attached, or ask in a new chat."
)
WAIT_FOR_REV_C = WAIT_FOR_REV_B.replace("Rev B.xer", "Rev C.xer")
WAIT_FOR_REV_D = WAIT_FOR_REV_B.replace("Rev B.xer", "Rev D.xer")
WAIT_FOR_C_AND_D = (
    "Not sent: Rev C.xer and Rev D.xer are still being read, and the answer "
    "would have been given without them. Send the question again when the files "
    "are listed under Attached, or ask in a new chat."
)
WAIT_FOR_ALL_THREE = WAIT_FOR_C_AND_D.replace("Rev C.xer", "Rev B.xer, Rev C.xer")

CONNECTION_LOST = (
    "The connection was lost before the answer was complete. The question is in "
    "the conversation. Open it again to see how much of the answer was kept."
)


# ---------------------------------------------------------------------------
# the server, in the hands of the test
# ---------------------------------------------------------------------------


class _Stop:
    """A point the server does not go past until the test lets it."""

    def __init__(self, point: str) -> None:
        self._point = point
        self._standing = threading.Event()
        self._go_on = threading.Event()

    def reached(self) -> None:
        """Wait, in the test, until a request stands here."""
        assert self._standing.wait(SECONDS), f"never reached: {self._point}"

    def release(self) -> None:
        self._go_on.set()

    def stand(self) -> None:
        """Wait, on the server's own thread, until the test lets go."""
        self._standing.set()
        assert self._go_on.wait(SECONDS * 3), f"never released: {self._point}"


class _Server:
    """What the test holds back, and what the server did."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        """What the model was handed, one text for each question."""
        self.refusal: Exception | None = None
        """What the gate raises, when it is to refuse."""
        self.failure: Exception | None = None
        """What the model raises in the middle of its answer, if anything."""
        self.connection: socket.socket | None = None
        """The one the last file or question came in on."""
        self._stops: list[_Stop] = []
        self._at: dict[str, _Stop] = {}

    def hold(self, point: str) -> _Stop:
        """Stop whatever comes to ``point`` from now on."""
        stop = _Stop(point)
        self._stops.append(stop)
        self._at[point] = stop
        return stop

    def pass_by(self, point: str) -> None:
        if point in self._at:
            self._at[point].stand()

    def release_all(self) -> None:
        for stop in self._stops:
            stop.release()


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Threaded, as ``app.run`` is, or a held read would hold the page too."""
    from werkzeug.serving import make_server

    from app import create_app
    from app.config import Config

    original_upload_root = Config.UPLOAD_ROOT
    original_root = os.environ.get("PROJECT_ROOT")
    Config.UPLOAD_ROOT = pathlib.Path(tmp_path_factory.mktemp("early_uploads"))
    os.environ["PROJECT_ROOT"] = str(tmp_path_factory.mktemp("early_projects"))

    running = make_server("127.0.0.1", 0, create_app(), threaded=True)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{running.server_port}"
    finally:
        running.shutdown()
        thread.join(timeout=5)
        Config.UPLOAD_ROOT = original_upload_root
        if original_root is None:
            os.environ.pop("PROJECT_ROOT", None)
        else:
            os.environ["PROJECT_ROOT"] = original_root


@pytest.fixture()
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Server]:
    stand_in = _Server()
    extract = chat_route._extract_upload
    create = ConversationStore.create
    list_all = ConversationStore.list
    summarize = chat_route._project_summary
    add_document = ProjectStore.add_document

    class _Model(StubAIClient):
        def chat(self, messages):
            stand_in.asked.append("\n".join(m["content"] for m in messages))
            stand_in.pass_by("first word")
            yield "The first half"
            stand_in.pass_by("answer")
            if stand_in.failure is not None:
                raise stand_in.failure
            yield " and the rest."

    def slow_extract(upload, scratch_dir):
        stand_in.connection = flask.request.environ["werkzeug.socket"]
        stand_in.pass_by(f"read {upload.filename}")
        return extract(upload, scratch_dir)

    def slow_create(self, *args, **kwargs):
        stand_in.pass_by("make the conversation")
        return create(self, *args, **kwargs)

    def slow_list(self, session_id):
        stand_in.pass_by("list the conversations")
        return list_all(self, session_id)

    def slow_summary(conversation):
        stand_in.pass_by("draw the conversation")
        return summarize(conversation)

    def slow_add_document(self, *args, **kwargs):
        stand_in.pass_by("add to a project")
        return add_document(self, *args, **kwargs)

    def gate(*args, **kwargs) -> _Model:
        stand_in.connection = flask.request.environ["werkzeug.socket"]
        stand_in.pass_by("gate")
        if stand_in.refusal is not None:
            raise stand_in.refusal
        return _Model()

    monkeypatch.setattr(chat_route, "_extract_upload", slow_extract)
    monkeypatch.setattr(ConversationStore, "create", slow_create)
    monkeypatch.setattr(ConversationStore, "list", slow_list)
    monkeypatch.setattr(chat_route, "_project_summary", slow_summary)
    monkeypatch.setattr(ProjectStore, "add_document", slow_add_document)
    monkeypatch.setattr(chat_route, "select_client", gate)
    yield stand_in
    stand_in.release_all()  # or a failed test leaves a request standing


# ---------------------------------------------------------------------------
# the page, in the hands of the analyst
# ---------------------------------------------------------------------------


@pytest.fixture()
def page(playwright_browser, live_server: str, server: _Server) -> Iterator[Page]:
    context = playwright_browser.new_context()
    context.set_default_timeout(WITHIN)
    # The session's cookie first. The page opens with three requests at once,
    # and without it each of them would start a session of its own.
    context.request.get(f"{live_server}/chat/conversations")
    page = context.new_page()
    page.goto(f"{live_server}/chat")
    page.wait_for_selector("#composer")
    yield page
    context.close()


_DRAG = """
([kind, onto, files]) => {
  const transfer = new DataTransfer();
  for (const [name, text] of files) transfer.items.add(new File([text], name));
  document.querySelector(onto).dispatchEvent(
    new DragEvent(kind, { bubbles: true, cancelable: true, dataTransfer: transfer })
  );
}
"""


def _drop(page: Page, *files: File, onto: str = "#pane") -> None:
    page.evaluate(_DRAG, ["drop", onto, files])


def _pick(page: Page, file: File) -> None:
    name, text = file
    page.set_input_files(
        "#file-input",
        {"name": name, "mimeType": "text/plain", "buffer": text.encode()},
    )


def _ask(page: Page, typed: str) -> None:
    page.fill("#composer-input", typed)
    page.press("#composer-input", "Enter")


def _box(page: Page) -> str:
    return page.input_value("#composer-input")


def _turns(page: Page, role: str) -> Locator:
    return page.locator(f"#transcript .turn.{role} .body")


def _shows(found: Locator, *texts: str) -> None:
    """Wait until these are all there is, word for word and in this order."""
    if not texts:
        expect(found).to_have_count(0, timeout=WITHIN)
        return
    expect(found).to_have_text(list(texts), timeout=WITHIN)
    assert found.all_inner_texts() == list(texts)  # line breaks as well


def _lists(page: Page, *names: str) -> None:
    _shows(page.locator("#attachment-list li > span:first-child"), *names)


def _hints(page: Page, text: str) -> None:
    expect(page.locator("#composer-hint")).to_have_text(text, timeout=WITHIN)


def _rail(page: Page, title: str = "") -> Locator:
    return page.locator("#conversation-list button").filter(has_text=title)


def _open(page: Page, title: str) -> None:
    """Open the one conversation of this name, and wait until it is drawn."""
    _rail(page, title).click()
    active = page.locator("#conversation-list li.active")
    expect(active).to_contain_text(title, timeout=WITHIN)
    expect(page.locator("#conversation-title")).to_have_text(title, timeout=WITHIN)


def _new_chat(page: Page) -> None:
    others = _rail(page).count()
    page.click("#new-conversation")
    expect(_rail(page)).to_have_count(others + 1, timeout=WITHIN)


def _lose_the_reply(route: Route) -> None:
    """The server gets the request and answers it, and the page never hears."""
    route.fetch()
    route.abort()


# ---------------------------------------------------------------------------
# the question waits for its file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("hand_over", [_drop, _pick], ids=["dropped", "picked"])
def test_a_question_asked_too_early_stays_in_the_box_and_goes_out_with_the_file(
    page: Page, server: _Server, hand_over: Callable[..., None]
) -> None:
    reading = server.hold("read Rev B.xer")
    hand_over(page, REV_B)
    reading.reached()

    typed = "  Which tasks slipped?\nName them.  "
    _ask(page, typed)
    _shows(_turns(page, "error"), WAIT_FOR_REV_B)
    assert _box(page) == typed
    _shows(_turns(page, "user"))
    assert server.asked == []

    # Listed is enough, whatever the page still has to do: the message says so.
    server.hold("list the conversations")
    reading.release()
    _lists(page, "Rev B.xer")
    page.click("#send")
    _shows(_turns(page, "assistant"), ANSWER)
    _shows(_turns(page, "user"), typed.strip())
    assert _box(page) == ""
    assert len(server.asked) == 1
    assert "Excavate" in server.asked[0]


def test_a_question_is_refused_from_the_drop_on_and_makes_no_second_conversation(
    page: Page, server: _Server
) -> None:
    """A drop on an empty page first has to make its conversation.

    Asked at every stop on the way: while there is no conversation, while
    there is one that has not been drawn, and while the file is being read.
    What was said must also outlast the drawing in between.
    """
    on_the_way = [
        server.hold("make the conversation"),
        server.hold("draw the conversation"),
        server.hold("read Rev B.xer"),
    ]
    _drop(page, REV_B)

    said: list[str] = []
    for stop in on_the_way:
        stop.reached()
        _shows(_turns(page, "error"), *said)
        said = [WAIT_FOR_REV_B]
        _ask(page, QUESTION)
        _shows(_turns(page, "error"), *said)
        assert _box(page) == QUESTION
        stop.release()

    _lists(page, "Rev B.xer")
    _shows(_turns(page, "error"), *said)
    page.click("#send")
    _shows(_turns(page, "assistant"), ANSWER)
    assert len(server.asked) == 1
    assert "Excavate" in server.asked[0]
    expect(_rail(page)).to_have_count(1, timeout=WITHIN)


def test_a_file_whose_conversation_is_not_known_yet_holds_every_question_back(
    page: Page, server: _Server
) -> None:
    """New chat, a drop and a question, all before the server has answered.

    The new chat opens while the drop's own conversation is still being
    made. By then something is open, and it is not the file's.
    """
    new_chat = server.hold("make the conversation")
    page.click("#new-conversation")
    new_chat.reached()
    for_the_drop = server.hold("make the conversation")
    _drop(page, REV_B)
    for_the_drop.reached()

    new_chat.release()
    expect(page.locator("#conversation-list li.active")).to_have_count(1, timeout=WITHIN)
    _ask(page, QUESTION)
    _shows(_turns(page, "error"), WAIT_FOR_REV_B)
    assert server.asked == []

    for_the_drop.release()
    _lists(page, "Rev B.xer")
    page.click("#send")
    _shows(_turns(page, "assistant"), ANSWER)
    assert "Excavate" in server.asked[0]


def test_whatever_needs_a_conversation_shares_the_one_being_made(
    page: Page, server: _Server, live_server: str
) -> None:
    """Two of them would part a file from its question, or from its project."""
    made = page.request.post(f"{live_server}/projects", data={"name": "Claim 7"})
    project = made.json()["project_id"]
    page.reload()
    page.wait_for_selector(
        f'#project-select option[value="{project}"]', state="attached"
    )

    making = server.hold("make the conversation")
    _drop(page, REV_B)
    making.reached()
    _drop(page, REV_C)
    page.select_option("#project-select", project)
    making.release()

    expect(_rail(page, "2 files")).to_have_count(1, timeout=WITHIN)
    expect(_rail(page)).to_have_count(1, timeout=WITHIN)
    expect(page.locator("#attachment-list li")).to_have_count(2, timeout=WITHIN)
    expect(page.locator("#project-select")).to_have_value(project, timeout=WITHIN)


def test_a_question_waits_for_the_whole_drop_and_is_told_what_is_left(
    page: Page, server: _Server
) -> None:
    """The server knows one file of a drop at a time. The page knows them all."""
    rev_b = server.hold("read Rev B.xer")
    rev_c = server.hold("read Rev C.xer")
    rev_d = server.hold("read Rev D.xer")
    _drop(page, REV_B, REV_C, REV_D)
    rev_b.reached()
    _ask(page, QUESTION)
    _shows(_turns(page, "error"), WAIT_FOR_ALL_THREE)

    rev_b.release()
    _lists(page, "Rev B.xer")
    page.click("#send")
    _shows(_turns(page, "error"), WAIT_FOR_ALL_THREE, WAIT_FOR_C_AND_D)

    rev_c.release()
    _lists(page, "Rev B.xer", "Rev C.xer")
    page.click("#send")
    _shows(_turns(page, "error"), WAIT_FOR_ALL_THREE, WAIT_FOR_C_AND_D, WAIT_FOR_REV_D)
    assert server.asked == []

    rev_d.release()
    _lists(page, "Rev B.xer", "Rev C.xer", "Rev D.xer")
    page.click("#send")
    _shows(_turns(page, "assistant"), ANSWER)
    for activity in ("Excavate", "Pour footings", "Set steel"):
        assert activity in server.asked[0]


def test_a_second_tab_is_refused_by_the_server_in_the_same_words(
    page: Page, server: _Server, live_server: str
) -> None:
    """It has no list of waiting files, and learns of this one by asking.

    There the question is on screen before the server has refused it, so it
    has to come off again and go back into the box. And the file has to turn
    up there under Attached, because that is what the refusal says to wait
    for.
    """
    _new_chat(page)
    other = page.context.new_page()
    other.goto(f"{live_server}/chat")
    _open(other, "New conversation")
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B)
    reading.reached()
    _ask(page, QUESTION)
    _shows(_turns(page, "error"), WAIT_FOR_REV_B)

    typed = "  Which tasks slipped?\nName them.  "
    _ask(other, typed)
    _shows(_turns(other, "error"), *_turns(page, "error").all_inner_texts())
    _shows(_turns(other, "user"))
    assert _box(other) == typed
    other.click("#send")
    other.wait_for_load_state("networkidle")  # refused again, and done with it
    _shows(_turns(other, "error"), WAIT_FOR_REV_B)
    assert _box(other) == typed
    _hints(other, "Extracting Rev B.xer…")
    assert server.asked == []

    reading.release()
    _lists(other, "Rev B.xer")
    other.click("#send")
    _shows(_turns(other, "assistant"), ANSWER)
    assert "Excavate" in server.asked[0]


@pytest.mark.parametrize("file", [REV_B, EMPTY], ids=["arrives", "cannot be read"])
def test_a_reloaded_page_learns_how_the_read_ended(
    page: Page, server: _Server, file: File
) -> None:
    """It has forgotten the file. Were it not told, the question would go
    without the file, and without a word."""
    name, _ = file
    waiting = WAIT_FOR_REV_B.replace("Rev B.xer", name)
    reading = server.hold(f"read {name}")
    _drop(page, file)
    reading.reached()

    page.reload()
    _open(page, "New conversation")
    _hints(page, f"Extracting {name}…")
    _ask(page, QUESTION)
    _shows(_turns(page, "error"), waiting)

    reading.release()
    if file is REV_B:
        _lists(page, name)
        expect(_rail(page)).to_contain_text("1 file", timeout=WITHIN)
        _shows(_turns(page, "error"), waiting)
    else:
        _shows(
            _turns(page, "error"),
            waiting,
            "empty.xer is no longer being read and is not attached. Attach it again "
            "to see the reason.",
        )
        expect(page.locator("#attachment-tray")).to_be_hidden(timeout=WITHIN)
    _hints(page, "")


def test_a_page_stops_asking_about_a_file_whose_conversation_is_gone(
    page: Page, server: _Server
) -> None:
    """It asks every two seconds, and a page can stay open all day."""
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B)
    reading.reached()
    page.clock.install()
    page.reload()
    _open(page, "New conversation")
    _hints(page, "Extracting Rev B.xer…")
    page.click("#clear-all")
    expect(_rail(page)).to_have_count(0, timeout=WITHIN)

    with page.expect_response(lambda answer: answer.status == 404):
        page.clock.run_for(2_000)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    for _ in range(3):
        # Another answer in between, so that the page has dealt with the last one.
        page.evaluate("() => fetch('/chat/conversations').then((answer) => answer.text())")
        page.clock.run_for(2_000)

    assert [url.rsplit("/", 1)[1] for url in asked] == ["conversations"] * 3


def test_the_same_refusal_is_not_put_under_itself(page: Page, server: _Server) -> None:
    """Enter held down for a second added thirty."""
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B)
    reading.reached()
    page.fill("#composer-input", QUESTION)
    for _ in range(5):
        page.keyboard.down("Enter")  # what the browser sends while it is held
    page.keyboard.up("Enter")
    page.click("#send")
    _shows(_turns(page, "error"), WAIT_FOR_REV_B)


def test_a_long_drop_is_counted_and_not_named_file_by_file(
    page: Page, server: _Server
) -> None:
    """In the words of the server, which ``tests/test_chat.py`` holds it to."""
    server.hold("read Rev B.xer")
    _drop(page, REV_B, REV_C, REV_D, ("Rev E.xer", ""), ("Rev F.xer", ""))
    _ask(page, QUESTION)
    _shows(
        _turns(page, "error"),
        WAIT_FOR_ALL_THREE.replace(" and Rev D.xer", ", Rev D.xer and 2 more files"),
    )


# ---------------------------------------------------------------------------
# the rest of the page while a file is being read
# ---------------------------------------------------------------------------


def test_a_drop_stays_in_the_conversation_it_was_made_in(
    page: Page, server: _Server
) -> None:
    """The second file used to go to whatever was open when its turn came."""
    _ask(page, "Where it was dropped")
    _shows(_turns(page, "assistant"), ANSWER)
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B, REV_C)
    reading.reached()

    page.click("#new-conversation")
    _shows(_turns(page, "assistant"))
    _ask(page, "Asked elsewhere")
    _shows(_turns(page, "assistant"), ANSWER)
    assert "Rev B.xer" not in server.asked[-1]

    reading.release()
    expect(_rail(page, "Where it was dropped")).to_contain_text("2 files", timeout=WITHIN)
    expect(_rail(page, "Asked elsewhere")).not_to_contain_text("file", timeout=WITHIN)
    expect(page.locator("#attachment-tray")).to_be_hidden(timeout=WITHIN)

    _rail(page, "Where it was dropped").click()
    _lists(page, "Rev B.xer", "Rev C.xer")


def test_only_the_files_own_conversation_says_that_it_is_being_read(
    page: Page, server: _Server
) -> None:
    """In another, it was read as being for that one, whose question then went
    without it."""
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B, REV_C)
    reading.reached()
    _hints(page, "Extracting Rev B.xer…")

    _new_chat(page)
    _hints(page, "")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    _hints(page, "")

    _open(page, FIRST)
    _hints(page, "Extracting Rev B.xer…")
    # Dragging something across the page borrows the line, and gives it back.
    page.evaluate(_DRAG, ["dragenter", "#pane", [REV_D]])
    _hints(page, "Drop to attach to this conversation")
    page.evaluate(_DRAG, ["dragleave", "#pane", [REV_D]])
    _hints(page, "Extracting Rev B.xer…")

    reading.release()
    _lists(page, "Rev B.xer", "Rev C.xer")
    _hints(page, "")


def test_a_picker_closed_without_a_file_starts_nothing(
    page: Page, server: _Server
) -> None:
    faults: list[str] = []
    page.on("pageerror", lambda error: faults.append(str(error)))
    page.dispatch_event("#file-input", "change")
    page.wait_for_load_state("networkidle")
    expect(_rail(page)).to_have_count(0, timeout=WITHIN)
    assert faults == []


def test_files_picked_one_by_one_leave_room_for_a_new_chat(
    page: Page, server: _Server
) -> None:
    """The browser keeps six requests to one server going. Six files side by
    side took them all, and New chat did nothing until one had been read."""
    files = [(f"Rev {number}.xer", _xer(f"Task {number}")) for number in range(1, 8)]
    reads = [server.hold(f"read {name}") for name, _ in files]
    for file in files:
        _pick(page, file)
    reads[0].reached()

    _new_chat(page)
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)

    for read in reads:
        read.release()
    expect(_rail(page, "New conversation")).to_contain_text("7 files", timeout=WITHIN)
    _open(page, "New conversation")
    _lists(page, *(name for name, _ in files))


def test_a_file_does_not_wait_for_one_of_another_conversation(
    page: Page, server: _Server
) -> None:
    """The refusal sends the analyst to a new chat. A small file dropped there
    is not to stand behind a schedule that takes minutes."""
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B)
    reading.reached()
    _new_chat(page)
    _drop(page, REV_C)
    _lists(page, "Rev C.xer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    assert "Pour footings" in server.asked[0]
    assert "Excavate" not in server.asked[0]


@pytest.mark.parametrize("there", ["another project", "no project"])
def test_a_drop_on_the_project_bar_stays_with_the_project_it_was_made_on(
    page: Page, server: _Server, live_server: str, there: str
) -> None:
    """The rest of it went to the project of whatever was open when its turn
    came, or nowhere where there was none."""
    projects = {}
    for name in ("Claim 7", "Claim 9"):
        made = page.request.post(f"{live_server}/projects", data={"name": name})
        projects[name] = made.json()["project_id"]
    page.reload()

    def documents(name: str) -> Locator:
        return page.locator(f'#project-select option[value="{projects[name]}"]')

    expect(documents("Claim 9")).to_contain_text("0 docs", timeout=WITHIN)
    if there == "another project":
        page.select_option("#project-select", projects["Claim 9"])
        expect(page.locator("#add-document")).to_be_visible(timeout=WITHIN)
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    _new_chat(page)
    expect(page.locator("#add-document")).to_be_hidden(timeout=WITHIN)
    page.select_option("#project-select", projects["Claim 7"])
    expect(page.locator("#add-document")).to_be_visible(timeout=WITHIN)

    adding = server.hold("add to a project")
    _drop(page, REV_B, REV_C, onto="#project-bar")
    adding.reached()
    _open(page, FIRST)
    _hints(page, "Extracting Rev B.xer…")  # a project is not one conversation's
    adding.release()

    expect(documents("Claim 7")).to_contain_text("2 docs", timeout=WITHIN)
    expect(documents("Claim 9")).to_contain_text("0 docs", timeout=WITHIN)
    _hints(page, "")
    _shows(_turns(page, "error"))
    chosen = projects["Claim 9"] if there == "another project" else ""
    expect(page.locator("#project-select")).to_have_value(chosen, timeout=WITHIN)


def test_exporting_and_removing_still_work_while_a_question_has_to_wait(
    page: Page, server: _Server
) -> None:
    _drop(page, REV_B)
    _lists(page, "Rev B.xer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)

    reading = server.hold("read Rev C.xer")
    _drop(page, REV_C)
    reading.reached()
    _ask(page, "And now?")
    _shows(_turns(page, "error"), WAIT_FOR_REV_C)

    with page.expect_download() as download:
        page.click("#export")
    assert download.value.suggested_filename == "Which tasks slipped-.docx"
    page.click("#attachment-list .drop")
    expect(page.locator("#attachment-tray")).to_be_hidden(timeout=WITHIN)
    expect(_rail(page)).not_to_contain_text("file", timeout=WITHIN)
    _shows(_turns(page, "error"), WAIT_FOR_REV_C)

    reading.release()
    _lists(page, "Rev C.xer")
    _shows(_turns(page, "assistant"), ANSWER)


def test_clearing_the_session_frees_the_composer_and_takes_the_drop_with_it(
    page: Page, server: _Server
) -> None:
    """The files left over must not turn up in the conversation made next."""
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B, REV_C)
    reading.reached()

    page.click("#clear-all")
    expect(_rail(page)).to_have_count(0, timeout=WITHIN)
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)

    reading.release()
    _shows(
        _turns(page, "error"),
        "Could not upload Rev C.xer: No such conversation in this session.",
    )
    expect(page.locator("#attachment-tray")).to_be_hidden(timeout=WITHIN)


# ---------------------------------------------------------------------------
# a file that does not arrive
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (500, "Could not start a new conversation. Please try again."),
        (None, "Could not start a new conversation — the server was not reached."),
    ],
    ids=["refused", "not reached"],
)
def test_a_drop_that_gets_no_conversation_says_so_and_holds_nothing_back(
    page: Page, server: _Server, status: int | None, said: str
) -> None:
    def fail(route: Route) -> None:
        if route.request.method != "POST":
            route.fallback()  # the rail's own reading of the list
        elif status is None:
            route.abort()
        else:
            route.fulfill(status=status, json={"message": "Internal server error."})

    page.route("**/chat/conversations", fail)
    _drop(page, REV_B, REV_C)
    everything_said = (
        said,
        "Could not upload Rev B.xer: no conversation could be started for it.",
        "Could not upload Rev C.xer: no conversation could be started for it.",
    )
    _shows(_turns(page, "error"), *everything_said)

    page.unroute("**/chat/conversations")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    # Answered without them, so what became of them has to stay in sight.
    _shows(_turns(page, "error"), *everything_said)


def test_a_new_conversation_that_cannot_be_read_back_is_the_one_in_use_all_the_same(
    page: Page, server: _Server
) -> None:
    """The file went to it, and the question to a second one."""
    page.route("**/chat/conversations/*", lambda route: route.abort(), times=1)
    _drop(page, REV_B)
    _lists(page, "Rev B.xer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    assert "Excavate" in server.asked[0]
    expect(_rail(page)).to_have_count(1, timeout=WITHIN)


def test_a_conversation_that_cannot_be_fetched_leaves_the_one_on_screen_in_use(
    page: Page, server: _Server
) -> None:
    """The next question went to a new one, and so without the file listed there."""
    _new_chat(page)
    _new_chat(page)
    _drop(page, REV_B)
    _lists(page, "Rev B.xer")
    page.route("**/chat/conversations/*", lambda route: route.abort(), times=1)
    with page.expect_response("**/chat/conversations"):  # the rail, drawn last
        _rail(page).last.click()

    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    assert "Excavate" in server.asked[0]
    _lists(page, "Rev B.xer")
    expect(_rail(page)).to_have_count(2, timeout=WITHIN)


def test_a_conversation_that_is_gone_is_not_kept_in_use(
    page: Page, server: _Server, live_server: str
) -> None:
    """Cleared from another tab. Kept, it would turn every question away."""
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    page.request.post(f"{live_server}/chat/conversations/clear")
    _rail(page, FIRST).click()
    expect(_rail(page)).to_have_count(0, timeout=WITHIN)

    _ask(page, QUESTION)
    _shows(_turns(page, "user"), QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)


def test_a_failure_is_told_where_the_analyst_is_and_where_the_file_is_missing(
    page: Page, server: _Server
) -> None:
    """It was told in whatever was open, and never said which one it was for."""
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    reading = server.hold("read empty.xer")
    _drop(page, EMPTY)
    reading.reached()
    _new_chat(page)
    reading.release()

    said = _turns(page, "error")
    reason = "No XER records found."
    expect(said).to_contain_text(
        f'Could not upload empty.xer to "{FIRST}": {reason}', timeout=WITHIN
    )
    # A double-click is two clicks, and it is said once. Drawn a second time,
    # the conversation would be without it.
    _rail(page, FIRST).dblclick()
    page.wait_for_load_state("networkidle")
    expect(said).to_contain_text(f"Could not upload empty.xer: {reason}", timeout=WITHIN)

    _open(page, "New conversation")
    _open(page, FIRST)
    _shows(said)


def test_the_page_that_sent_a_file_is_told_once_how_that_ended(
    page: Page, server: _Server
) -> None:
    """Its upload brings it the reason. Drawing the conversation again during
    the read shows it a file being read, and that one is its own."""
    page.clock.install()
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    reading = server.hold("read empty.xer")
    _drop(page, EMPTY)
    reading.reached()
    _new_chat(page)
    _open(page, FIRST)
    reading.release()

    said = _turns(page, "error")
    expect(said).to_contain_text("Could not upload empty.xer: No XER", timeout=WITHIN)
    page.clock.fast_forward(60_000)  # well past the next look at a file followed
    page.wait_for_load_state("networkidle")
    expect(said).to_have_count(1, timeout=WITHIN)


def test_a_failure_is_not_lost_while_its_conversation_is_being_fetched(
    page: Page, server: _Server
) -> None:
    """Said at that moment, it is on a screen that is about to be replaced."""
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    reading = server.hold("read empty.xer")
    _drop(page, EMPTY)
    reading.reached()
    _new_chat(page)
    fetching = server.hold("draw the conversation")
    _rail(page, FIRST).click()
    fetching.reached()

    with page.expect_response("**/attachments"):
        reading.release()
    fetching.release()
    _shows(_turns(page, "user"), FIRST)
    expect(_turns(page, "error")).to_contain_text(
        "Could not upload empty.xer: No XER records found.", timeout=WITHIN
    )


def _not_uploaded(name: str) -> str:
    return (
        f"Could not upload {name}: the file may have been moved, or the connection "
        "was lost. If the server has received it, it is listed under Attached once it "
        "has been read."
    )


def test_a_file_is_listed_though_the_connection_was_lost_while_it_was_read(
    page: Page, server: _Server
) -> None:
    """The read goes on without it. The page said that the server had not been
    reached, and never listed the file."""
    reading = server.hold("read Rev B.xer")
    _drop(page, REV_B)
    reading.reached()
    server.connection.shutdown(socket.SHUT_RDWR)
    _shows(_turns(page, "error"), _not_uploaded("Rev B.xer"))
    _hints(page, "Extracting Rev B.xer…")

    reading.release()
    _lists(page, "Rev B.xer")
    _hints(page, "")
    _shows(_turns(page, "error"), _not_uploaded("Rev B.xer"))


def test_a_file_moved_away_while_it_waited_is_not_put_down_to_the_server(
    page: Page, server: _Server, tmp_path: pathlib.Path
) -> None:
    reading = server.hold("read Rev B.xer")
    _pick(page, REV_B)
    reading.reached()
    name, text = REV_C
    moved = tmp_path / name
    moved.write_text(text)
    page.set_input_files("#file-input", moved)
    moved.unlink()

    reading.release()
    _shows(_turns(page, "error"), _not_uploaded(name))
    _lists(page, "Rev B.xer")


def test_each_file_of_a_drop_keeps_its_own_message(page: Page, server: _Server) -> None:
    """The file that arrives last used to wipe what was said about the others."""
    replies = iter([Route.abort, lambda route: route.fulfill(status=500)])
    page.route("**/attachments", lambda route: next(replies)(route), times=2)
    _drop(
        page,
        ("Rev A.xer", _xer("Mobilize")),
        REV_C,
        EMPTY,
        ("book.xlsx", "not a workbook"),
        REV_B,
    )
    _lists(page, "Rev B.xer")

    lost, unexplained, unnamed, named = _turns(page, "error").all_inner_texts()
    assert lost == _not_uploaded("Rev A.xer")
    assert unexplained == (
        "Could not upload Rev C.xer: the server gave no reason (HTTP 500)."
    )
    # The server's sentence names no file here, so the page puts the name first.
    assert unnamed.startswith("Could not upload empty.xer: No XER records found.")
    assert named == "book.xlsx could not be opened as an Excel workbook: BadZipFile."

    # None of them is on its way any more, so none holds a question back.
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)


_FAILS_ONCE = """
([owner, name]) => {
  const thing = { badge: document.getElementById("classification-badge"),
                  form: FormData.prototype }[owner];
  const own = Object.getOwnPropertyDescriptor(thing, name);
  const fail = () => {
    delete thing[name];
    if (own) Object.defineProperty(thing, name, own);
    throw new Error("made-up fault");
  };
  Object.defineProperty(thing, name, { configurable: true, get: fail, set: fail });
}
"""


@pytest.mark.parametrize(
    ("fault", "arrives"),
    [(["badge", "className"], True), (["form", "append"], False)],
    ids=["while the conversation is drawn", "before the file is sent"],
)
def test_a_fault_of_the_page_does_not_hold_questions_back_for_good(
    page: Page, server: _Server, fault: list[str], arrives: bool
) -> None:
    """A file that stays on the list of those to come holds every question back."""
    page.evaluate(_FAILS_ONCE, fault)
    _drop(page, REV_B)
    if arrives:
        _lists(page, "Rev B.xer")
    else:
        _shows(
            _turns(page, "error"),
            "This page could not finish adding Rev B.xer. Open the conversation again "
            "to see whether it is attached.",
        )

    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    assert ("Excavate" in server.asked[0]) is arrives


def test_a_fault_while_drawing_one_file_does_not_lose_the_rest_of_the_drop(
    page: Page, server: _Server
) -> None:
    page.evaluate(
        "() => { document.getElementById('attachment-list').appendChild ="
        " () => { throw new Error('made-up fault'); }; }"
    )
    _drop(page, REV_B, REV_C)
    _shows(
        _turns(page, "error"),
        "This page could not finish adding Rev B.xer. Open the conversation again "
        "to see whether it is attached.",
        "This page could not finish adding Rev C.xer. Open the conversation again "
        "to see whether it is attached.",
    )

    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    assert "Excavate" in server.asked[0]
    assert "Pour footings" in server.asked[0]


# ---------------------------------------------------------------------------
# an answer belongs to the conversation it was asked in
# ---------------------------------------------------------------------------


def test_an_answer_is_not_drawn_into_another_conversation(
    page: Page, server: _Server
) -> None:
    """The refusal sends the analyst to a new chat, and they come back to look
    for the file. The answer given without it then stood under the file."""
    long = FIRST + "\nand so on" * 100
    _ask(page, long)
    _shows(_turns(page, "assistant"), ANSWER)
    _new_chat(page)
    first_word = server.hold("first word")
    _ask(page, QUESTION)
    first_word.reached()

    _open(page, FIRST)
    transcript = page.locator("#transcript")
    transcript.evaluate("(element) => { element.scrollTop = 0; }")
    first_word.release()
    # The page writes this once the answer has ended.
    expect(_rail(page, QUESTION)).to_contain_text("2 messages", timeout=WITHIN)
    _shows(_turns(page, "user"), long)
    _shows(_turns(page, "assistant"), ANSWER)
    expect(page.locator("#conversation-title")).to_have_text(FIRST, timeout=WITHIN)
    assert transcript.evaluate("(element) => element.scrollTop") == 0

    _open(page, QUESTION)
    _shows(_turns(page, "user"), QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)


@pytest.mark.parametrize(
    ("point", "shown"),
    [("gate", []), ("first word", []), ("answer", ["The first half"])],
    ids=["before the question has arrived", "before the first word", "halfway"],
)
def test_a_running_answer_is_there_when_its_conversation_is_opened_again(
    page: Page, server: _Server, point: str, shown: list[str]
) -> None:
    """The server has the answer only once it has ended, and the page showed the
    question alone, for good. The same question was asked there before, so that
    it cannot be told by its words."""
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    _new_chat(page)
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    stop = server.hold(point)
    _ask(page, QUESTION)
    stop.reached()
    _shows(_turns(page, "assistant"), ANSWER, *shown)

    _open(page, FIRST)
    _shows(_turns(page, "user"), FIRST)
    _open(page, QUESTION)
    _shows(_turns(page, "user"), QUESTION, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER, *shown)

    stop.release()
    _shows(_turns(page, "assistant"), ANSWER, ANSWER)
    _shows(_turns(page, "user"), QUESTION, QUESTION)


def test_an_answer_that_ends_while_its_conversation_is_fetched_is_not_lost(
    page: Page, server: _Server
) -> None:
    """What the server has written by then is the question alone."""
    answering = server.hold("answer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), "The first half")
    _new_chat(page)
    fetching = server.hold("draw the conversation")
    _rail(page, QUESTION).click()
    fetching.reached()

    answering.release()
    expect(_rail(page, QUESTION)).to_contain_text("2 messages", timeout=WITHIN)
    fetching.release()
    _shows(_turns(page, "assistant"), ANSWER)
    _shows(_turns(page, "user"), QUESTION)


def test_the_conversation_clicked_last_is_the_one_that_is_shown(
    page: Page, server: _Server
) -> None:
    """Whichever was fetched last was drawn, under the other one's name."""
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    _new_chat(page)
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)

    slow = server.hold("draw the conversation")
    _rail(page, FIRST).click()
    slow.reached()
    server.hold("draw the conversation").release()  # the next one is not held up
    _open(page, QUESTION)
    with page.expect_response("**/chat/conversations/*"):
        slow.release()
    _ask(page, "And since May?")
    _shows(_turns(page, "assistant"), ANSWER, ANSWER)
    _shows(_turns(page, "user"), QUESTION, "And since May?")


def test_an_answer_that_fails_says_so_in_its_own_conversation(
    page: Page, server: _Server
) -> None:
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    _new_chat(page)
    server.failure = RuntimeError("The gateway gave up.")
    first_word = server.hold("first word")
    _ask(page, QUESTION)
    first_word.reached()

    _open(page, FIRST)
    first_word.release()
    expect(_rail(page, QUESTION)).to_contain_text("2 messages", timeout=WITHIN)
    _shows(_turns(page, "error"))
    _open(page, QUESTION)
    _shows(_turns(page, "error"), "The gateway gave up.")
    _shows(_turns(page, "assistant"), "The first half")


def test_an_answer_does_not_outlive_the_session_it_was_asked_in(
    page: Page, server: _Server
) -> None:
    """Drawn on the page that Clear session left empty, it would be the one thing
    there."""
    first_word = server.hold("first word")
    _ask(page, QUESTION)
    first_word.reached()
    page.click("#clear-all")
    _shows(_turns(page, "user"))

    first_word.release()
    expect(page.locator("#working")).to_be_hidden(timeout=WITHIN)
    _shows(_turns(page, "assistant"))
    expect(page.locator("#conversation-title")).to_have_text("New conversation")


def test_a_question_refused_after_another_conversation_was_opened_is_not_lost(
    page: Page, server: _Server
) -> None:
    """The box is the other one's by then, and it would be sent there."""
    _ask(page, FIRST)
    _shows(_turns(page, "assistant"), ANSWER)
    _new_chat(page)
    server.refusal = CuiViolationError("A made-up reason.")
    refusing = server.hold("gate")
    _ask(page, QUESTION)
    refusing.reached()

    _open(page, FIRST)
    refusing.release()
    expect(page.locator("#working")).to_be_hidden(timeout=WITHIN)
    _shows(_turns(page, "error"))
    assert _box(page) == ""
    _open(page, "New conversation")
    _shows(_turns(page, "error"), f"A made-up reason.\n\nThe question was:\n{QUESTION}")
    _shows(_turns(page, "user"))


# ---------------------------------------------------------------------------
# what is on the screen is not taken away
# ---------------------------------------------------------------------------


def test_the_end_of_an_upload_leaves_a_running_answer_alone(
    page: Page, server: _Server
) -> None:
    answering = server.hold("answer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), "The first half")

    _drop(page, REV_B)
    _lists(page, "Rev B.xer")
    _shows(_turns(page, "user"), QUESTION)
    _shows(_turns(page, "assistant"), "The first half")

    answering.release()
    _shows(_turns(page, "assistant"), ANSWER)


@pytest.mark.parametrize(
    ("reached", "said"),
    [
        (True, "A made-up reason."),
        (False, "Message not sent — the server was not reached."),
    ],
    ids=["refused", "not reached"],
)
def test_a_question_that_was_not_taken_goes_back_as_it_was_typed(
    page: Page, server: _Server, reached: bool, said: str
) -> None:
    if reached:
        server.refusal = CuiViolationError("A made-up reason.")
    else:
        page.route("**/messages", lambda route: route.abort(), times=1)
    typed = "  Which tasks slipped?\nName them.\nAll of them.  "
    page.fill("#composer-input", typed)
    height = page.locator("#composer-input").bounding_box()["height"]
    page.click("#send")

    _shows(_turns(page, "error"), said)
    assert _box(page) == typed
    assert page.locator("#composer-input").bounding_box()["height"] == height
    _shows(_turns(page, "user"))

    # Sent again it is there once, on the screen and in what the model gets.
    server.refusal = None
    page.click("#send")
    _shows(_turns(page, "assistant"), ANSWER)
    _shows(_turns(page, "user"), typed.strip())
    assert server.asked[-1].count("Name them.") == 1


def test_a_refused_question_neither_overwrites_the_next_one_nor_is_lost(
    page: Page, server: _Server
) -> None:
    server.refusal = CuiViolationError("A made-up reason.")
    refusing = server.hold("gate")
    _ask(page, QUESTION)
    refusing.reached()
    page.fill("#composer-input", "The next question")
    refusing.release()

    _shows(
        _turns(page, "error"),
        f"A made-up reason.\n\nThe question was:\n{QUESTION}",
    )
    assert _box(page) == "The next question"
    _shows(_turns(page, "user"))


# ---------------------------------------------------------------------------
# a connection that is lost after the question has arrived
# ---------------------------------------------------------------------------


def test_a_question_that_arrived_is_not_given_back(page: Page, server: _Server) -> None:
    """The page said that the server had not been reached and put the question
    back in the box, and it went to the model twice."""
    page.route("**/messages", _lose_the_reply, times=1)
    _ask(page, QUESTION)
    _shows(_turns(page, "error"), CONNECTION_LOST)
    _shows(_turns(page, "user"), QUESTION)
    assert _box(page) == ""

    _open(page, QUESTION)
    _shows(_turns(page, "assistant"), ANSWER)
    assert len(server.asked) == 1


def test_an_answer_that_was_cut_off_does_not_look_like_a_whole_one(
    page: Page, server: _Server
) -> None:
    answering = server.hold("answer")
    _ask(page, QUESTION)
    _shows(_turns(page, "assistant"), "The first half")
    server.connection.shutdown(socket.SHUT_RDWR)
    _shows(_turns(page, "error"), CONNECTION_LOST)
    _shows(_turns(page, "assistant"), "The first half")

    # And the composer is free again.
    answering.release()
    _ask(page, "And since May?")
    _shows(_turns(page, "assistant"), "The first half", ANSWER)
