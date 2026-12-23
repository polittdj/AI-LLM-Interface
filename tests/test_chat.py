"""Tests for conversation state and the chat endpoints.

Two properties get the most attention, because both fail quietly:

* a conversation belongs to exactly one session, and a guessed id from
  another session must be indistinguishable from one that does not
  exist; and
* the routing gate runs to completion before any response stream opens,
  so a refusal is an HTTP error rather than an error frame inside a 200
  the browser is already rendering as an answer.

No network. The gateway client is substituted wherever a completion
would otherwise be attempted.
"""

from __future__ import annotations

import io
import json
from dataclasses import replace

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

import app.routes.chat as chat_route
from app.ai.egress_log import EgressLog
from app.chat.conversation import (
    Attachment,
    Conversation,
    ConversationStore,
    Message,
    Role,
    default_store,
    digest_bytes,
)
from app.documents.base import (
    DocumentSection,
    ExtractedDocument,
    MalformedDocumentError,
    UnsupportedDocumentError,
)
from tests._utils import StubAIClient

XER = (
    "%T\tTASK\n%F\ttask_code\ttask_name\ttotal_float_hr_cnt\n"
    "%R\tA1000\tMobilize\t0\n%R\tA1010\tExcavate\t16\n%E"
)


@pytest.fixture(autouse=True)
def _clean_store():
    default_store().clear_all()
    yield
    default_store().clear_all()


def _doc(name: str = "f.xer", sections: int = 2, empty: bool = False):
    return ExtractedDocument(
        source_name=name,
        kind="p6-xer",
        sections=tuple(
            DocumentSection(label=f"T{n}", text="" if empty else f"row {n}")
            for n in range(sections)
        ),
    )


def _attachment(name: str = "f.xer", empty: bool = False) -> Attachment:
    return Attachment(
        attachment_id=f"att-{name}",
        filename=name,
        kind="p6-xer",
        byte_size=100,
        sha256=digest_bytes(b"x"),
        document=_doc(name, empty=empty),
    )


# ---------------------------------------------------------------------------
# Conversation
# ---------------------------------------------------------------------------


def test_title_is_derived_from_the_first_user_message():
    """Naming a conversation must not require transmitting its content."""
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.append(Message(role=Role.USER, content="Why did CDR slip?\nmore"))
    assert conversation.title == "Why did CDR slip?"


def test_long_titles_are_elided_not_wrapped():
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.append(Message(role=Role.USER, content="x" * 200))
    assert len(conversation.title) <= 60
    assert conversation.title.endswith("…")


def test_assistant_turns_do_not_retitle():
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.append(Message(role=Role.ASSISTANT, content="Some answer"))
    assert conversation.title == "New conversation"


def test_summary_carries_no_message_bodies_but_the_title_is_derived_content():
    """The rail is not CUI-free, and the docstring must not claim it is."""
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.append(
        Message(role=Role.USER, content="Float on A1010?\nBODY-CANARY-not-in-title")
    )
    rendered = json.dumps(conversation.summary())

    assert "BODY-CANARY-not-in-title" not in rendered
    assert "Float on A1010?" in rendered, (
        "the title is derived from the analyst's first message by design; "
        "any surface showing it inherits the conversation's classification"
    )


def test_attachment_summary_carries_no_extracted_content():
    attachment = _attachment()
    assert "row 0" not in json.dumps(attachment.summary())
    assert attachment.summary()["sections"] == 2


# ---------------------------------------------------------------------------
# Prompt assembly and budgets
# ---------------------------------------------------------------------------


def test_wire_messages_lead_with_system_prompt_then_attachments():
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.attach(_attachment())
    conversation.append(Message(role=Role.USER, content="question"))

    wire = conversation.build_wire_messages(system_prompt="SYS")
    assert wire[0] == {"role": "system", "content": "SYS"}
    assert wire[1]["role"] == "system"
    assert "f.xer" in wire[1]["content"]
    assert wire[-1] == {"role": "user", "content": "question"}


def test_old_turns_drop_before_new_ones_and_the_drop_is_announced():
    conversation = Conversation(conversation_id="c", session_id="s")
    for index in range(40):
        conversation.append(Message(role=Role.USER, content=f"{index}:" + "x" * 500))

    wire = conversation.build_wire_messages(transcript_budget=2000)
    announcements = [m for m in wire if "were omitted" in m["content"]]
    assert announcements, "transcript was trimmed silently"
    assert wire[-1]["content"].startswith("39:"), "newest turn was dropped"


def test_the_newest_turn_survives_even_when_it_alone_exceeds_budget():
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.append(Message(role=Role.USER, content="y" * 10_000))
    wire = conversation.build_wire_messages(transcript_budget=100)
    assert any(m["content"].startswith("yyy") for m in wire)


def test_attachment_budget_is_shared_so_one_file_cannot_starve_the_others():
    conversation = Conversation(conversation_id="c", session_id="s")
    for name in ("a.xer", "b.xer", "c.xer"):
        conversation.attach(
            Attachment(
                attachment_id=name,
                filename=name,
                kind="p6-xer",
                byte_size=1,
                sha256=digest_bytes(b"x"),
                document=ExtractedDocument(
                    source_name=name,
                    kind="p6-xer",
                    sections=(DocumentSection(label="T", text="z" * 50_000),),
                ),
            )
        )

    context = conversation.render_attachment_context(budget=9000)
    for name in ("a.xer", "b.xer", "c.xer"):
        assert name in context, f"{name} was starved out of the context window"


def test_an_empty_attachment_is_declared_rather_than_silently_contributing_nothing():
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.attach(_attachment("scan.pdf", empty=True))
    context = conversation.render_attachment_context()
    assert "No text could be extracted" in context


def test_no_attachments_yields_no_attachment_block():
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.append(Message(role=Role.USER, content="q"))
    wire = conversation.build_wire_messages(system_prompt="SYS")
    assert len(wire) == 2


# ---------------------------------------------------------------------------
# Store ownership
# ---------------------------------------------------------------------------


def test_a_conversation_is_invisible_to_another_session():
    store = ConversationStore()
    owned = store.create("session-a")
    assert store.get("session-a", owned.conversation_id) is owned
    assert store.get("session-b", owned.conversation_id) is None
    assert store.list("session-b") == []


def test_another_session_cannot_delete_a_conversation():
    store = ConversationStore()
    owned = store.create("session-a")
    assert store.delete("session-b", owned.conversation_id) is False
    assert store.get("session-a", owned.conversation_id) is not None


def test_listing_is_newest_first():
    store = ConversationStore()
    first = store.create("s")
    second = store.create("s")
    second.append(Message(role=Role.USER, content="bump"))
    assert [c.conversation_id for c in store.list("s")][0] == second.conversation_id
    assert first.conversation_id in {c.conversation_id for c in store.list("s")}


def test_ordering_is_stable_within_a_single_clock_tick():
    """Wall-clock timestamps tie; the rail must not reshuffle because of it."""
    store = ConversationStore()
    created = [store.create("s") for _ in range(20)]

    expected = [c.conversation_id for c in reversed(created)]
    assert [c.conversation_id for c in store.list("s")] == expected
    assert [c.conversation_id for c in store.list("s")] == expected


def test_touching_a_conversation_moves_it_to_the_front_immediately():
    store = ConversationStore()
    oldest = store.create("s")
    for _ in range(5):
        store.create("s")

    oldest.append(Message(role=Role.USER, content="bump"))
    assert store.list("s")[0].conversation_id == oldest.conversation_id


def test_eviction_drops_the_least_recently_touched_not_the_oldest_created():
    """Filling to the bound, then bumping the eldest, must save it."""
    store = ConversationStore(max_per_session=3)
    eldest = store.create("s")
    middle = store.create("s")
    store.create("s")

    eldest.append(Message(role=Role.USER, content="still working on this one"))
    store.create("s")

    surviving = {c.conversation_id for c in store.list("s")}
    assert len(surviving) == 3
    assert eldest.conversation_id in surviving, "a recently used conversation was evicted"
    assert middle.conversation_id not in surviving, "the stalest one survived"


def test_per_session_bound_evicts_least_recently_updated():
    store = ConversationStore(max_per_session=3)
    for _ in range(5):
        store.create("s")
    assert len(store.list("s")) == 3


def test_clear_session_leaves_other_sessions_alone():
    store = ConversationStore()
    store.create("a")
    store.create("a")
    store.create("b")
    assert store.clear_session("a") == 2
    assert len(store.list("b")) == 1


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


def _create(client: FlaskClient) -> str:
    return client.post("/chat/conversations").get_json()["conversation_id"]


def test_conversation_lifecycle(client: FlaskClient):
    cid = _create(client)
    assert client.get("/chat/conversations").get_json()["conversations"][0][
        "conversation_id"
    ] == cid

    body = client.get(f"/chat/conversations/{cid}").get_json()
    assert body["messages"] == []
    assert body["attachments"] == []

    assert client.delete(f"/chat/conversations/{cid}").status_code == 200
    assert client.get(f"/chat/conversations/{cid}").status_code == 404


def test_an_unknown_id_and_another_sessions_id_are_indistinguishable(
    client: FlaskClient,
):
    """Distinguishing them would confirm another session's conversation exists."""
    other = default_store().create("someone-elses-session")

    unknown = client.get("/chat/conversations/deadbeef")
    foreign = client.get(f"/chat/conversations/{other.conversation_id}")

    assert unknown.status_code == foreign.status_code == 404
    assert unknown.get_json() == foreign.get_json()


def test_clear_drops_this_sessions_conversations(client: FlaskClient):
    _create(client)
    _create(client)
    assert client.post("/chat/conversations/clear").get_json()["removed"] == 2
    assert client.get("/chat/conversations").get_json()["conversations"] == []


# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------


def test_uploading_an_xer_extracts_it_and_deletes_the_bytes(
    client: FlaskClient, tmp_path
):
    cid = _create(client)
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(XER.encode()), "export.xer")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    body = response.get_json()
    assert body["kind"] == "p6-xer"
    assert body["filename"] == "export.xer"
    assert body["is_empty"] is False
    assert len(body["sha256"]) == 64

    upload_root = client.application.config["UPLOAD_ROOT"]
    leftovers = list(upload_root.rglob("*.xer"))
    assert leftovers == [], f"CUI upload left on disk: {leftovers}"


def test_an_unsupported_extension_is_refused_with_415(client: FlaskClient):
    cid = _create(client)
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(b"payload"), "thing.exe")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 415
    assert response.get_json()["error"] == "unsupported_format"


def test_bytes_that_are_not_a_project_file_are_422_in_plain_words(client: FlaskClient):
    """``.mpp`` was a 415 naming a Python function until 2026-12-21."""
    cid = _create(client)
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(b"x"), "schedule.mpp")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 422
    message = response.get_json()["message"]
    assert "schedule.mpp is not a Microsoft Project file" in message
    assert "parse_mpp" not in message


def test_a_corrupt_file_of_a_supported_type_is_422_not_500(client: FlaskClient):
    cid = _create(client)
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(b"not a workbook"), "book.xlsx")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 422
    assert response.get_json()["error"] == "extraction_failed"


def test_missing_file_part_is_400(client: FlaskClient):
    cid = _create(client)
    response = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400


def test_attachments_can_be_removed(client: FlaskClient):
    cid = _create(client)
    created = client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(XER.encode()), "export.xer")},
        content_type="multipart/form-data",
    ).get_json()

    aid = created["attachment_id"]
    assert client.delete(f"/chat/conversations/{cid}/attachments/{aid}").status_code == 200
    assert client.delete(f"/chat/conversations/{cid}/attachments/{aid}").status_code == 404


# ---------------------------------------------------------------------------
# Completion
# ---------------------------------------------------------------------------


def test_the_gate_refuses_before_the_stream_opens(client: FlaskClient):
    """A refusal must be an HTTP error, not a frame inside a rendered 200."""
    cid = _create(client)
    client.post("/ai-settings", json={"gateway_id": "nasa-fast-luna"})
    client.post(
        "/ai-settings", json={"api_key": "sk-live-abc", "operator_attested": True}
    )

    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "hello"}
    )
    assert response.status_code == 409
    assert response.get_json()["error"] == "gate_refused"
    assert response.mimetype != "text/event-stream"


def test_a_refused_turn_is_not_appended_to_the_transcript(client: FlaskClient):
    cid = _create(client)
    client.post("/ai-settings", json={"gateway_id": "nasa-fast-luna"})
    client.post(
        "/ai-settings", json={"api_key": "sk-live-abc", "operator_attested": True}
    )

    assert (
        client.post(
            f"/chat/conversations/{cid}/messages", json={"content": "hello"}
        ).status_code
        == 409
    )
    assert client.get(f"/chat/conversations/{cid}").get_json()["messages"] == []


def test_no_gateway_selected_routes_local_rather_than_refusing(
    client: FlaskClient, monkeypatch
):
    """With nothing configured, CUI goes to local Ollama — the safe default.

    Asserted so a future change to the router's fallback cannot silently
    turn the chat surface into a remote path.
    """
    captured: dict[str, object] = {}

    def _capture(classification, **kwargs):
        captured.update(classification=classification, **kwargs)

        class _Local(StubAIClient):
            def chat(self, messages):
                yield "local answer"

        return _Local()

    monkeypatch.setattr("app.routes.chat.select_client", _capture)

    cid = _create(client)
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "q"})

    assert captured["classification"] == "cui"
    assert captured["gateway_id"] is None


def test_empty_and_malformed_messages_are_rejected(client: FlaskClient):
    cid = _create(client)
    assert (
        client.post(
            f"/chat/conversations/{cid}/messages", json={"content": "   "}
        ).status_code
        == 400
    )
    assert (
        client.post(f"/chat/conversations/{cid}/messages", json=[]).status_code == 400
    )


def test_a_successful_completion_streams_and_is_recorded(
    client: FlaskClient, monkeypatch
):
    cid = _create(client)

    class _Fake(StubAIClient):
        def chat(self, messages):
            self.seen = messages
            yield "Total float "
            yield "is 16 hours."

    fake = _Fake()
    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: fake)

    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "float on A1010?"}
    )
    assert response.status_code == 200
    assert response.mimetype == "text/event-stream"

    body = response.get_data(as_text=True)
    assert "Total float " in body
    assert "event: done" in body

    transcript = client.get(f"/chat/conversations/{cid}").get_json()
    assert [m["role"] for m in transcript["messages"]] == ["user", "assistant"]
    assert transcript["messages"][1]["content"] == "Total float is 16 hours."
    assert transcript["title"] == "float on A1010?"


def test_a_transport_failure_mid_stream_is_reported_and_the_turn_is_kept(
    client: FlaskClient, monkeypatch
):
    cid = _create(client)

    class _Fake(StubAIClient):
        def chat(self, messages):
            yield "partial "
            raise RuntimeError("Gateway returned HTTP 401")

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fake())

    body = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "q"}
    ).get_data(as_text=True)

    assert "event: error" in body
    assert "HTTP 401" in body
    assert "event: done" in body

    transcript = client.get(f"/chat/conversations/{cid}").get_json()
    assert transcript["messages"][0]["content"] == "q"
    assert transcript["messages"][1]["content"] == "partial "


def test_abandoning_the_stream_records_the_partial_reply_without_erroring(
    client: FlaskClient, monkeypatch
):
    """A browser disconnect must not raise 'generator ignored GeneratorExit'.

    Yielding the terminal frame from a finally block does exactly that,
    so the partial reply is persisted in finally and the frame is
    emitted after it.
    """
    cid = _create(client)

    class _Fake(StubAIClient):
        def chat(self, messages):
            yield "first "
            yield "second "
            yield "third"

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fake())

    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "q"}
    )
    stream = response.response
    next(iter(stream))
    response.close()

    transcript = client.get(f"/chat/conversations/{cid}").get_json()
    assert transcript["messages"][0]["content"] == "q"


def test_attachments_reach_the_model_as_cited_context(client: FlaskClient, monkeypatch):
    cid = _create(client)
    client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(XER.encode()), "export.xer")},
        content_type="multipart/form-data",
    )

    captured: dict[str, object] = {}

    class _Fake(StubAIClient):
        def chat(self, messages):
            captured["messages"] = messages
            yield "ok"

    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Fake())
    client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "summarize"}
    ).get_data()

    wire = captured["messages"]
    combined = "\n".join(m["content"] for m in wire)
    assert "export.xer" in combined
    assert "Excavate" in combined
    assert wire[0]["role"] == "system"


# ---------------------------------------------------------------------------
# A question while a file is being read
# ---------------------------------------------------------------------------
#
# A question sent during a read used to be answered without the file, and
# nothing said so. Here the reader is stood in for by a function that asks
# the question itself, from inside the read, so no thread is needed and
# nothing is left to timing.

QUESTION = "Which tasks slipped?"
WAIT_FOR_REV_B = (
    "Not sent: Rev B.xer is still being read, and the answer would have been "
    "given without it. Send the question again when the file is listed under "
    "Attached, or ask in a new chat."
)


@pytest.fixture()
def asker(app: Flask) -> FlaskClient:
    """A client that can post one request from inside another.

    The shared ``client`` sits in a ``with`` block, which keeps the context
    of every request it makes, and Flask cannot nest those.
    """
    return app.test_client()


class _Recorder(StubAIClient):
    """Answers every question and keeps what it was handed."""

    def __init__(self) -> None:
        self.built = 0
        self.wires: list[str] = []

    def chat(self, messages):
        self.wires.append("\n".join(message["content"] for message in messages))
        yield "an answer"


@pytest.fixture()
def model(monkeypatch) -> _Recorder:
    recorder = _Recorder()

    def select(*args, **kwargs) -> _Recorder:
        recorder.built += 1
        return recorder

    monkeypatch.setattr(chat_route, "select_client", select)
    return recorder


def _attach(client: FlaskClient, cid: str, name: str = "Rev B.xer") -> TestResponse:
    return client.post(
        f"/chat/conversations/{cid}/attachments",
        data={"file": (io.BytesIO(XER.encode()), name)},
        content_type="multipart/form-data",
    )


def _ask(client: FlaskClient, cid: str, content: str = QUESTION) -> TestResponse:
    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": content}
    )
    response.get_data()  # the reply is recorded when the stream has run out
    return response


def _contents(client: FlaskClient, cid: str) -> list[str]:
    body = client.get(f"/chat/conversations/{cid}").get_json()
    return [message["content"] for message in body["messages"]]


def _while_reading(monkeypatch, *acts) -> None:
    """The nth file from here on runs ``acts[n]`` during its read."""
    real = chat_route._extract_upload
    pending = iter(acts)

    def read(upload, scratch_dir):
        next(pending, lambda: None)()
        return real(upload, scratch_dir)

    monkeypatch.setattr(chat_route, "_extract_upload", read)


def test_a_question_during_a_read_is_refused_and_nothing_of_it_is_kept(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    cid = _create(asker)
    during: list[TestResponse] = []
    _while_reading(monkeypatch, lambda: during.append(_ask(asker, cid)))
    assert _attach(asker, cid).status_code == 201

    [refused] = during
    assert refused.status_code == 409, "answered without the file being read"
    assert refused.get_json() == {
        "error": "still_reading",
        "files": ["Rev B.xer"],
        "message": WAIT_FOR_REV_B,
    }
    assert model.built == 0
    after = asker.get(f"/chat/conversations/{cid}").get_json()
    assert after["messages"] == []
    assert after["title"] == "New conversation"

    # The same question, sent again, has the file with it and comes after it.
    assert _ask(asker, cid).status_code == 200
    assert "Excavate" in model.wires[-1]
    assert model.wires[-1].count(QUESTION) == 1
    assert model.wires[-1].endswith(QUESTION)

    # And after the turns there were before it.
    assert _ask(asker, cid, "And since May?").status_code == 200
    assert "an answer" in model.wires[-1]
    assert model.wires[-1].endswith("And since May?")


def test_an_empty_question_during_a_read_is_told_that_it_is_empty(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    """Sending it again when the file is attached would not help it."""
    cid = _create(asker)
    during: list[TestResponse] = []

    def ask() -> None:
        during.extend(_ask(asker, cid, content) for content in (" ", QUESTION))

    _while_reading(monkeypatch, ask)
    _attach(asker, cid)

    assert [response.status_code for response in during] == [400, 409]
    assert during[0].get_json()["error"] == "empty_message"


def test_a_question_refused_for_a_read_leaves_no_line_in_the_audit_trail(
    asker: FlaskClient, monkeypatch
):
    """The gate writes one for each refusal. This question stops short of it."""
    trail = EgressLog()
    monkeypatch.setattr(chat_route, "default_log", lambda: trail)
    cid = _create(asker)
    asker.post("/ai-settings", json={"gateway_id": "nasa-fast-luna"})
    asker.post(
        "/ai-settings", json={"api_key": "sk-live-abc", "operator_attested": True}
    )
    refusals: list[tuple[str, int]] = []

    def ask() -> None:
        refusals.append((_ask(asker, cid).get_json()["error"], len(trail)))

    _while_reading(monkeypatch, ask)
    _attach(asker, cid)
    ask()

    assert refusals == [("still_reading", 0), ("gate_refused", 1)]


def test_a_file_is_never_neither_being_read_nor_attached(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    """Asked after the read and before the file is attached, the last gap."""
    cid = _create(asker)
    in_between: list[int] = []
    attach = Conversation.attach

    def ask_then_attach(self: Conversation, attachment: Attachment) -> Attachment:
        in_between.append(_ask(asker, cid).status_code)
        return attach(self, attachment)

    monkeypatch.setattr(Conversation, "attach", ask_then_attach)
    _attach(asker, cid)

    assert in_between == [409]
    assert _ask(asker, cid).status_code == 200
    assert "Excavate" in model.wires[-1]


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (UnsupportedDocumentError("No reader for this file."), 415),
        (MalformedDocumentError("The file is broken."), 422),
        (RuntimeError("the reader crashed"), 500),
    ],
    ids=["unsupported", "malformed", "crash"],
)
def test_a_read_that_fails_holds_questions_back_only_while_it_lasts(
    asker: FlaskClient, model: _Recorder, monkeypatch, failure: Exception, status: int
):
    # As in a real launch, where a crash is a 500 and not a raise in the test.
    monkeypatch.setitem(asker.application.config, "PROPAGATE_EXCEPTIONS", False)
    cid = _create(asker)
    during: list[int] = []

    def read(upload, scratch_dir):
        during.append(_ask(asker, cid).status_code)
        raise failure

    monkeypatch.setattr(chat_route, "_extract_upload", read)

    assert _attach(asker, cid).status_code == status
    assert during == [409]
    assert _ask(asker, cid).status_code == 200


def test_only_the_conversation_the_file_is_for_waits(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    """The refusal offers a new chat, so a new chat has to answer."""
    cid = _create(asker)
    statuses: dict[str, int] = {}

    def ask_here_and_in_a_new_chat() -> None:
        statuses["here"] = _ask(asker, cid).status_code
        statuses["new chat"] = _ask(asker, _create(asker)).status_code

    _while_reading(monkeypatch, ask_here_and_in_a_new_chat)
    _attach(asker, cid)

    assert statuses == {"here": 409, "new chat": 200}


@pytest.mark.parametrize(
    "names",
    [("Rev B.xer", "Rev C.xer", "Rev D.xer"), ("Rev B.xer",) * 3],
    ids=["three files", "one file three times"],
)
def test_a_question_waits_for_every_file_being_read_and_is_told_which(
    asker: FlaskClient, model: _Recorder, monkeypatch, names: tuple[str, str, str]
):
    """Three reads, one inside another, and a question as each of them ends."""
    first, second, third = names
    cid = _create(asker)
    refused: list[TestResponse] = []

    def ask() -> None:
        refused.append(_ask(asker, cid))

    def attach_then_ask(name: str) -> None:
        _attach(asker, cid, name)
        ask()

    _while_reading(
        monkeypatch,
        lambda: attach_then_ask(second),
        lambda: attach_then_ask(third),
        ask,
    )
    _attach(asker, cid, first)

    assert [response.status_code for response in refused] == [409, 409, 409]
    three, two, one = (response.get_json() for response in refused)
    several = (
        "are still being read, and the answer would have been given without them. "
        "Send the question again when the files are listed under Attached, or ask "
        "in a new chat."
    )
    assert three["files"] == [first, second, third]
    assert three["message"] == f"Not sent: {first}, {second} and {third} {several}"
    assert two["files"] == [first, second]
    assert two["message"] == f"Not sent: {first} and {second} {several}"
    assert one["files"] == [first]
    assert one["message"] == WAIT_FOR_REV_B
    assert _ask(asker, cid).status_code == 200


@pytest.mark.parametrize(
    ("count", "listed"),
    [
        (3, "Rev 1.mpp, Rev 2.mpp and Rev 3.mpp"),
        (4, "Rev 1.mpp, Rev 2.mpp, Rev 3.mpp and 1 more file"),
        (29, "Rev 1.mpp, Rev 2.mpp, Rev 3.mpp and 26 more files"),
    ],
)
def test_the_refusal_names_three_files_and_counts_the_rest(
    asker: FlaskClient, model: _Recorder, count: int, listed: str
):
    """The operator has attached 29 to one conversation. Named one by one they
    fill the screen each time the question is sent."""
    cid = _create(asker)
    [conversation] = default_store()
    names = [f"Rev {number}.mpp" for number in range(1, count + 1)]
    conversation.reading.update(enumerate(names))

    refused = _ask(asker, cid).get_json()

    assert refused["files"] == names
    assert refused["message"].startswith(f"Not sent: {listed} are still being read, ")


@pytest.mark.parametrize(
    ("sent_as", "shown"), [("plans/Rev B.xer", "Rev B.xer"), (".", "upload")]
)
def test_the_refusal_calls_a_file_what_its_attachment_would_be_called(
    asker: FlaskClient, model: _Recorder, monkeypatch, sent_as: str, shown: str
):
    cid = _create(asker)
    during: list[TestResponse] = []
    _while_reading(monkeypatch, lambda: during.append(_ask(asker, cid)))
    _attach(asker, cid, sent_as)

    [refused] = during
    assert refused.status_code == 409
    assert refused.get_json()["files"] == [shown]
    assert f"Not sent: {shown} is still being read" in refused.get_json()["message"]


def test_the_rest_of_a_conversation_still_answers_during_a_read(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    cid = _create(asker)
    here = f"/chat/conversations/{cid}"
    earlier = _attach(asker, cid, "Rev A.xer").get_json()["attachment_id"]
    _ask(asker, cid)
    statuses: dict[str, int] = {}

    def use_everything() -> None:
        statuses["question"] = _ask(asker, cid).status_code
        statuses["export"] = asker.get(f"{here}/export/xlsx").status_code
        statuses["removal"] = asker.delete(f"{here}/attachments/{earlier}").status_code
        statuses["reopening"] = asker.get(here).status_code
        statuses["new chat"] = asker.post("/chat/conversations").status_code

    _while_reading(monkeypatch, use_everything)
    _attach(asker, cid, "Rev B.xer")

    assert statuses == {
        "question": 409,
        "export": 200,
        "removal": 200,
        "reopening": 200,
        "new chat": 201,
    }
    attached = asker.get(here).get_json()["attachments"]
    assert [item["filename"] for item in attached] == ["Rev B.xer"]


def test_a_conversation_says_which_files_are_being_read_for_it(
    asker: FlaskClient, monkeypatch
):
    """For a page that did not send them: a reloaded one, or a second tab.

    It also has to find out whether they arrived. The name does not say so
    where two files share one. The id does.
    """
    cid = _create(asker)
    here = f"/chat/conversations/{cid}"
    _attach(asker, cid)
    during: list[dict] = []
    _while_reading(monkeypatch, lambda: during.append(asker.get(here).get_json()))
    second = _attach(asker, cid).get_json()

    [seen] = during
    assert seen["reading"] == [
        {"attachment_id": second["attachment_id"], "filename": "Rev B.xer"}
    ]
    assert len(seen["attachments"]) == 1

    after = asker.get(here).get_json()
    assert after["reading"] == []
    assert after["attachments"][1:] == [second]


# Requests run side by side, so a file can be attached while another request
# goes through the files. These two stand in for that: looking at the first
# file is what lets the second one in.


@pytest.mark.parametrize("asked_for", ["an answer", "the conversation", "an export"])
def test_a_file_that_arrives_meanwhile_breaks_nothing(
    asker: FlaskClient, model: _Recorder, monkeypatch, asked_for: str
):
    """It broke the loop, and the question or the page got a 500 for it."""
    cid = _create(asker)
    here = f"/chat/conversations/{cid}"
    _attach(asker, cid, "Rev B.xer")
    _ask(asker, cid)
    [conversation] = default_store()
    [rev_b] = conversation.attachments.values()
    late = [replace(rev_b, attachment_id="late", filename="Rev C.xer")]

    def look(document: ExtractedDocument) -> bool:
        if late:
            conversation.attach(late.pop())
        return False

    monkeypatch.setattr(ExtractedDocument, "is_empty", property(look))
    response = {
        "an answer": lambda: _ask(asker, cid),
        "the conversation": lambda: asker.get(here),
        "an export": lambda: asker.get(f"{here}/export/xlsx"),
    }[asked_for]()

    assert response.status_code == 200
    assert not late, "nothing arrived, so nothing was tried"


def test_a_file_that_arrives_while_a_page_asks_is_in_one_list_or_the_other(
    asker: FlaskClient, monkeypatch
):
    """In neither, the page would say that it was not attached."""
    cid = _create(asker)
    _attach(asker, cid, "Rev B.xer")
    [conversation] = default_store()
    [rev_b] = conversation.attachments.values()
    conversation.reading["late"] = "Rev C.xer"

    def look(document: ExtractedDocument) -> bool:
        if conversation.reading:
            conversation.attach(replace(rev_b, attachment_id="late", filename="Rev C.xer"))
            conversation.reading.clear()
        return False

    monkeypatch.setattr(ExtractedDocument, "is_empty", property(look))
    told = asker.get(f"/chat/conversations/{cid}").get_json()

    assert not conversation.reading, "nothing arrived, so nothing was tried"
    listed = told["reading"] + told["attachments"]
    assert "Rev C.xer" in [each["filename"] for each in listed]


# ---------------------------------------------------------------------------
# A question that never went out
# ---------------------------------------------------------------------------
#
# The page hands such a question back to be sent again, so it must not be in
# the conversation already.

TOO_LONG = "Compare every one of these: " + "x" * 5_000


@pytest.fixture()
def _small_limit(monkeypatch) -> None:
    """Room for the system prompt and a short question, and not for TOO_LONG."""
    monkeypatch.setattr(chat_route, "REQUEST_SANITY_LIMIT_CHARS", 5_000)


@pytest.mark.usefixtures("_small_limit")
def test_a_question_refused_for_its_size_does_not_go_out_with_the_next_one(
    asker: FlaskClient, model: _Recorder
):
    """It used to stay in the conversation, and was sent twice the next time."""
    cid = _create(asker)
    assert _ask(asker, cid).status_code == 200
    assert _ask(asker, cid, TOO_LONG).status_code == 413
    assert _contents(asker, cid) == [QUESTION, "an answer"]

    assert _ask(asker, cid, "And since May?").status_code == 200
    assert "Compare every one" not in model.wires[-1]
    assert QUESTION in model.wires[-1]


@pytest.mark.usefixtures("_small_limit")
def test_a_refused_question_takes_nobody_elses_turn_with_it(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    """A second tab can add a turn while this question is being refused."""
    cid = _create(asker)
    [conversation] = default_store()
    refuse = chat_route._refuse_if_impossible

    def after_another_tab(wire):
        conversation.append(Message(role=Role.USER, content="from another tab"))
        return refuse(wire)

    monkeypatch.setattr(chat_route, "_refuse_if_impossible", after_another_tab)

    assert _ask(asker, cid, TOO_LONG).status_code == 413
    assert _contents(asker, cid) == ["from another tab"]
    assert conversation.title == "from another tab"


@pytest.mark.usefixtures("_small_limit")
def test_a_conversation_is_not_named_after_a_question_it_does_not_hold(
    asker: FlaskClient, model: _Recorder
):
    cid = _create(asker)

    def title() -> str:
        return asker.get(f"/chat/conversations/{cid}").get_json()["title"]

    assert _ask(asker, cid, TOO_LONG).status_code == 413
    assert title() == "New conversation"
    assert _ask(asker, cid).status_code == 200
    assert title() == QUESTION

    # The refused one has the same first line. The name is the first one's.
    assert _ask(asker, cid, f"{QUESTION}\n{TOO_LONG}").status_code == 413
    assert title() == QUESTION


def test_a_question_is_in_its_conversation_while_its_request_is_put_together(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    """Searching a workspace took 25 seconds with 15 files in it. A page opened
    in that time showed the chat without the question, and later the answer to
    it alone."""
    cid = _create(asker)
    seen: list[dict] = []
    build = Conversation.build_wire_messages

    def look_and_build(self: Conversation, *args, **kwargs):
        seen.append(asker.get(f"/chat/conversations/{cid}").get_json())
        return build(self, *args, **kwargs)

    monkeypatch.setattr(Conversation, "build_wire_messages", look_and_build)
    assert _ask(asker, cid).status_code == 200

    [meanwhile] = seen
    assert [turn["content"] for turn in meanwhile["messages"]] == [QUESTION]
    assert meanwhile["title"] == QUESTION
    assert _contents(asker, cid) == [QUESTION, "an answer"]
    assert model.wires[-1].count(QUESTION) == 1


def test_a_question_from_another_tab_does_not_come_between_a_question_and_its_answer(
    asker: FlaskClient, model: _Recorder, monkeypatch, tmp_path
):
    """Asked while the workspace is searched for this one, it would be the last
    thing the model reads, and the one it answers."""
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path))
    project = asker.post("/projects", json={"name": "Claim 7"}).get_json()
    cid = _create(asker)
    asker.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project["project_id"]}
    )
    [conversation] = default_store()

    def search(*args) -> str:
        conversation.append(Message(role=Role.USER, content="from another tab"))
        return "a passage"

    monkeypatch.setattr(chat_route, "render_context", search)
    assert _ask(asker, cid).status_code == 200

    assert "a passage" in model.wires[-1]
    assert model.wires[-1].endswith(QUESTION)
    assert _contents(asker, cid) == [QUESTION, "from another tab", "an answer"]


def test_a_question_that_could_not_be_put_together_is_not_kept_either(
    asker: FlaskClient, model: _Recorder, monkeypatch
):
    """A workspace that cannot be read, for one, ends as a 500."""
    monkeypatch.setitem(asker.application.config, "PROPAGATE_EXCEPTIONS", False)
    cid = _create(asker)

    def unreadable(self, *args, **kwargs):
        raise OSError("the workspace cannot be read")

    with monkeypatch.context() as broken:
        broken.setattr(Conversation, "build_wire_messages", unreadable)
        assert _ask(asker, cid).status_code == 500
    assert _contents(asker, cid) == []

    assert _ask(asker, cid).status_code == 200
    assert model.wires[-1].count(QUESTION) == 1
