"""An answer while it is being given: stopped, cut off, failed, and by whom.

The operator's first real question took 36 seconds, and a model can say
nothing in all that time. So what is tested here is mostly what happens in a
silence: the page has to be able to stop it, and the server has to notice that
the page is gone.

An answer that is not whole reads like one that is. Whatever ends it, the
conversation says so when it is read back, exported, or sent to the model
again.
"""

from __future__ import annotations

import http.client
import io
import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import docx
import pytest
from flask.testing import FlaskClient

from app.ai.egress_log import EgressContext, EgressLog, Outcome
from app.ai.gateway_client import GatewayClient
from app.ai.gateway_registry import get_gateway
from app.ai.ollama_client import OllamaClient
from app.chat.conversation import default_store
from app.chat.listening import listen
from tests._utils import StubAIClient

SECONDS = 10

STOPPED = "Not complete: it was stopped before the end."
CUT_OFF = "Not complete: the page was closed, or lost its connection."


@pytest.fixture(autouse=True)
def _clean_store() -> Iterator[None]:
    default_store().clear_all()
    yield
    default_store().clear_all()


class _Model(StubAIClient):
    """Says the first half, then nothing until it is let go."""

    model = "made-up-1"

    def __init__(self, first: str = "The first half") -> None:
        self.first = first
        self.asked: list[list[dict[str, str]]] = []
        self.go_on = threading.Event()
        self.closed = threading.Event()

    def chat(self, messages):
        self.asked.append(list(messages))
        try:
            if self.first:
                yield self.first
            assert self.go_on.wait(SECONDS)
            yield " and the rest."
        finally:
            self.closed.set()


@pytest.fixture()
def model(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Model]:
    stand_in = _Model()
    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: stand_in)
    yield stand_in
    stand_in.go_on.set()


@pytest.fixture()
def cid(client: FlaskClient) -> str:
    return client.post("/chat/conversations").get_json()["conversation_id"]


def _ask(client: FlaskClient, cid: str, words: str = "Why?", **more: object):
    return client.post(
        f"/chat/conversations/{cid}/messages", json={"content": words, **more}
    )


def _read(client: FlaskClient, cid: str) -> list[dict]:
    return client.get(f"/chat/conversations/{cid}").get_json()["messages"]


def _done(body: str) -> dict:
    last = [frame for frame in body.split("\n\n") if frame.startswith("event: done")]
    assert len(last) == 1
    return json.loads(last[0].split("data: ", 1)[1])


def _until(stream: Iterator[bytes], words: str) -> None:
    for frame in stream:
        if words in frame.decode():
            return
    raise AssertionError(f"the stream ended without {words!r}")


# ---------------------------------------------------------------------------
# stop
# ---------------------------------------------------------------------------


def test_an_answer_can_be_stopped_while_the_model_says_nothing(client, cid, model):
    response = _ask(client, cid, question_id="q1")
    stream = iter(response.response)
    _until(stream, "The first half")

    stop = client.post(f"/chat/conversations/{cid}/stop", json={"question_id": "q1"})
    assert stop.status_code == 202
    started = time.monotonic()
    rest = b"".join(stream).decode()
    assert time.monotonic() - started < 3, "it waited for the model"

    answer = _done(rest)["answer"]
    assert "event: error" not in rest
    assert (answer["content"], answer["note"]) == ("The first half", STOPPED)
    assert _read(client, cid)[-1] == answer
    # What the model says after that goes nowhere.
    model.go_on.set()
    assert model.closed.wait(SECONDS)
    assert _read(client, cid)[-1] == answer


def test_a_stop_that_overtakes_its_question_still_counts(client, cid, model):
    """Two requests, two connections. Nothing goes to the model then."""
    client.post(f"/chat/conversations/{cid}/stop", json={"question_id": "q1"})
    answer = _done(_ask(client, cid, question_id="q1").get_data(as_text=True))["answer"]
    assert answer["note"] == "No answer: it was stopped before the end."
    assert model.asked == []


def test_a_stop_is_for_one_question(client, cid, model):
    model.go_on.set()
    client.post(f"/chat/conversations/{cid}/stop", json={"question_id": "another"})
    answer = _done(_ask(client, cid, question_id="q1").get_data(as_text=True))["answer"]
    assert (answer["content"], answer["note"]) == ("The first half and the rest.", "")


def test_a_stop_needs_a_conversation_of_this_session_and_a_question(client, cid):
    stop = f"/chat/conversations/{cid}/stop"
    assert client.post(stop, json={}).status_code == 400
    assert client.post(stop, json={"question_id": 7}).status_code == 400
    elsewhere = "/chat/conversations/nobody/stop"
    assert client.post(elsewhere, json={"question_id": "q"}).status_code == 404


# ---------------------------------------------------------------------------
# an answer that is not whole says so
# ---------------------------------------------------------------------------


def test_a_page_that_goes_away_in_a_silence_is_noticed(client, cid, model):
    """Written only when the model spoke, the answer went on for nobody."""
    response = _ask(client, cid)
    stream = iter(response.response)
    _until(stream, "The first half")
    next(stream)  # a frame, and the model has said nothing
    response.close()
    answer = _read(client, cid)[-1]
    assert (answer["content"], answer["note"]) == ("The first half", CUT_OFF)


def test_an_answer_that_fails_halfway_is_marked(client, cid, monkeypatch):
    class _Fails(StubAIClient):
        def chat(self, messages):
            yield "The first half"
            raise RuntimeError("The gateway gave up.")

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fails())
    _ask(client, cid).get_data()
    answer = _read(client, cid)[-1]
    assert (answer["content"], answer["note"]) == (
        "The first half",
        "Not complete: an error ended it.",
    )


def test_a_question_without_an_answer_does_not_stand_there_alone(
    client, cid, monkeypatch
):
    class _Fails(StubAIClient):
        def chat(self, messages):
            raise RuntimeError("The gateway gave up.")
            yield  # pragma: no cover

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fails())
    _ask(client, cid).get_data()
    assert [m["note"] for m in _read(client, cid)] == [
        "",
        "No answer: an error ended it.",
    ]


@contextmanager
def _response(stream: Iterator[bytes]) -> Iterator[Iterator[bytes]]:
    """Closed with its block, as a real one is."""
    try:
        yield stream
    finally:
        getattr(stream, "close", lambda: None)()


def _answers(monkeypatch: pytest.MonkeyPatch, stream: Iterator[bytes]) -> EgressLog:
    """The real client of the gateway, with this for the gateway's answer."""
    monkeypatch.setattr(
        "app.ai.gateway_client.urllib.request.urlopen",
        lambda *a, **k: _response(stream),
    )
    log = EgressLog()
    backend = GatewayClient(
        get_gateway("nasa-fast-luna"), "key", "made-up-1", egress=EgressContext(log=log)
    )
    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: backend)
    return log


def _gateway_stream(finish: str | None) -> Iterator[bytes]:
    yield b'data: {"choices":[{"delta":{"content":"Ten of the"}}]}\n'
    if finish:
        ending = {"choices": [{"delta": {}, "finish_reason": finish}]}
        yield f"data: {json.dumps(ending)}\n".encode()
    yield b"data: [DONE]\n"


@pytest.mark.parametrize(
    ("finish", "note"),
    [
        ("length", "Not complete: it was cut off at the length limit for one answer."),
        ("max_tokens", "Not complete: it was cut off at the length limit for one answer."),
        ("content_filter", "Not complete: the gateway ended it before the model had finished."),
        ("stop", ""),
        (None, ""),
    ],
)
def test_an_answer_cut_off_at_its_length_limit_is_marked(
    client, cid, monkeypatch, finish, note
):
    """The gateway says so in a frame that carries no words, and it was skipped."""
    _answers(monkeypatch, _gateway_stream(finish))
    _ask(client, cid).get_data()
    answer = _read(client, cid)[-1]
    assert (answer["content"], answer["note"]) == ("Ten of the", note)


HALF = b'data: {"choices":[{"delta":{"content":"Finish slipped by 5"}}]}\n'


def _broken_off() -> Iterator[bytes]:
    yield HALF
    raise http.client.IncompleteRead(b"")


@pytest.mark.parametrize(
    ("stream", "said"),
    [
        (lambda: iter([HALF]), "ended before the answer did"),
        (_broken_off, "transport error"),
        (
            lambda: iter([HALF, b'data: {"error":{"message":"overloaded"}}\n', b"data: [DONE]\n"]),
            'broke off the answer (it said: "overloaded")',
        ),
    ],
    ids=["just stops", "breaks off", "an error in the middle"],
)
def test_an_answer_whose_connection_ends_early_is_not_taken_for_a_whole_one(
    client, cid, monkeypatch, stream, said
):
    """It read "Finish slipped by 5", and nothing said that there was more."""
    log = _answers(monkeypatch, stream())
    body = _ask(client, cid).get_data(as_text=True)
    assert said.replace('"', '\\"') in body
    answer = _read(client, cid)[-1]
    assert (answer["content"], answer["note"]) == (
        "Finish slipped by 5",
        "Not complete: an error ended it.",
    )
    assert [record.outcome for record in log] == [Outcome.TRANSPORT_ERROR]


@pytest.mark.parametrize(
    ("last", "note"),
    [
        ({"done": True, "done_reason": "stop"}, ""),
        (
            {"done": True, "done_reason": "length"},
            "Not complete: it was cut off at the length limit for one answer.",
        ),
        (None, "Not complete: an error ended it."),
    ],
)
def test_the_same_holds_for_a_local_model(client, cid, monkeypatch, last, note):
    lines = [b'{"response":"Ten of the"}'] + ([json.dumps(last).encode()] if last else [])
    monkeypatch.setattr(
        "app.ai.ollama_client.urllib.request.urlopen",
        lambda *a, **k: _response(iter(lines)),
    )
    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: OllamaClient())
    _ask(client, cid).get_data()
    answer = _read(client, cid)[-1]
    assert (answer["content"], answer["note"]) == ("Ten of the", note)


def test_the_model_and_the_export_are_told_as_well(client, cid, model):
    response = _ask(client, cid)
    _until(iter(response.response), "The first half")
    response.close()
    model.go_on.set()
    _ask(client, cid, "And then?").get_data()

    told = [m["content"] for m in model.asked[-1]]
    assert told[-3:] == ["Why?", f"The first half\n\n[{CUT_OFF}]", "And then?"]
    exported = client.get(f"/chat/conversations/{cid}/export/docx").data
    text = [p.text for p in docx.Document(io.BytesIO(exported)).paragraphs]
    assert f"The first half\n\n[{CUT_OFF}]" in text


# ---------------------------------------------------------------------------
# who answered
# ---------------------------------------------------------------------------


def test_each_answer_keeps_the_model_that_gave_it(client, cid, monkeypatch):
    """The export named the model selected at the time of the export."""
    chosen: list[str | None] = []

    def gate(*args, model=None, **kwargs):
        chosen.append(model)
        stand_in = _Model()
        stand_in.model = model
        stand_in.go_on.set()
        return stand_in

    monkeypatch.setattr("app.routes.chat.select_client", gate)
    with client.session_transaction() as session:
        session["gateway_id"], session["gateway_model"] = "nasa-fast-luna", "stored"
    _ask(client, cid, model="made-up-1").get_data()
    _ask(client, cid, model="made-up-2").get_data()
    _ask(client, cid).get_data()
    assert chosen == ["made-up-1", "made-up-2", "stored"]

    answers = _read(client, cid)[1::2]
    assert [a["answered_by"] for a in answers] == [
        "_Model / made-up-1",
        "_Model / made-up-2",
        "_Model / stored",
    ]
    assert all(a["seconds"] >= 0 for a in answers)

    exported = docx.Document(
        io.BytesIO(client.get(f"/chat/conversations/{cid}/export/docx").data)
    )
    text = "\n".join(p.text for p in exported.paragraphs)
    assert "Assistant (_Model / made-up-1)" in text
    assert "Assistant (_Model / made-up-2)" in text
    provenance = {row.cells[0].text: row.cells[1].text for row in exported.tables[0].rows}
    assert provenance["Answered by"] == (
        "_Model / made-up-1, _Model / made-up-2, _Model / stored"
    )


@pytest.mark.parametrize("wrong", [{"model": 7}, {"question_id": ["q"]}])
def test_a_model_or_a_question_id_that_is_no_text_is_refused(client, cid, wrong):
    assert _ask(client, cid, **wrong).status_code == 400
    assert _read(client, cid) == []


# ---------------------------------------------------------------------------
# listening
# ---------------------------------------------------------------------------


class _Says(StubAIClient):
    def __init__(self, answer: Callable[[], Iterator[str]]) -> None:
        self._answer = answer

    def chat(self, messages):
        return self._answer()


def test_a_listener_hears_every_word_in_order_and_then_the_end():
    words = [str(n) for n in range(500)]
    heard = [e for e in listen(_Says(lambda: iter(words)), []) if e is not None]
    assert heard == [("content", word) for word in words]


def test_a_listener_gets_what_the_client_raises():
    def answer() -> Iterator[str]:
        yield "a"
        raise LookupError("made up")

    listening = listen(_Says(answer), [])
    assert next(listening) == ("content", "a")
    with pytest.raises(LookupError, match="made up"):
        list(listening)


def test_a_model_nobody_listens_to_is_closed_at_its_next_word():
    """Or it would talk on, at the gateway's cost, to its last word."""
    word, closed = threading.Event(), threading.Event()

    def answer() -> Iterator[str]:
        try:
            yield "a"
            assert word.wait(SECONDS)
            while True:
                yield "and on"
        finally:
            closed.set()

    listening = listen(_Says(answer), [])
    next(listening)
    listening.close()
    word.set()
    assert closed.wait(SECONDS)


def test_a_stopped_answer_is_in_the_audit_trail_at_once_and_once(client, cid, monkeypatch):
    """Its question was sent. Recorded only when the gateway spoke again, it was
    lost when the tool was closed before that."""
    word, closed = threading.Event(), threading.Event()

    def stream() -> Iterator[bytes]:
        try:
            yield HALF
            assert word.wait(SECONDS)
            while True:
                yield HALF
        finally:
            closed.set()

    log = _answers(monkeypatch, stream())
    response = _ask(client, cid)
    _until(iter(response.response), "Finish slipped by 5")
    response.close()
    [record] = list(log)
    assert (record.outcome, record.error_class) == (Outcome.OK, "ConsumerAbandoned")
    assert record.request_bytes > 0
    assert record.response_bytes == len(HALF)
    word.set()
    assert closed.wait(SECONDS)
    time.sleep(0.1)
    assert len(log) == 1


def test_an_answer_carries_the_id_of_its_question(client, cid, model):
    model.go_on.set()
    _ask(client, cid, question_id="q1").get_data()
    assert [m["question_id"] for m in _read(client, cid)] == ["q1", "q1"]
