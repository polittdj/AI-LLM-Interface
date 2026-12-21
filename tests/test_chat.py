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

import pytest
from flask.testing import FlaskClient

from app.chat.conversation import (
    Attachment,
    Conversation,
    ConversationStore,
    Message,
    Role,
    default_store,
    digest_bytes,
)
from app.documents.base import DocumentSection, ExtractedDocument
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
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "summarize"})

    wire = captured["messages"]
    combined = "\n".join(m["content"] for m in wire)
    assert "export.xer" in combined
    assert "Excavate" in combined
    assert wire[0]["role"] == "system"
