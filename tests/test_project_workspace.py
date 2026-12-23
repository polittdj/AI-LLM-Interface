"""The project workspace as the analyst reaches it: selection, budget, gate.

The file exists mostly for one test.
``test_a_cui_workspace_escalates_an_unclassified_session`` covers a hole
that this feature opens if it is built the obvious way, and it is worth
stating plainly because the obvious way looks correct:

    ``app/routes/chat.py`` gated every request on the *browser
    session's* classification. A project workspace carries its own. Put
    a workspace's text into the prompt without telling the gate, and a
    session marked ``unclassified`` — with a gateway accredited for
    ``unclassified`` and nothing else — transmits a ``cui`` or ``itar``
    workspace under that authorization. Nothing raises. Nothing logs.
    The analyst sees an answer.

That is the ``cui-compliance-constraints §2a`` export this codebase is
built to prevent, and the only thing standing between the feature and
it is :func:`app.ai.router.effective_classification` being called on
the send path. So the send path is asserted here directly, by capturing
what ``select_client`` is actually handed.
"""

from __future__ import annotations

import io
import pathlib

import pytest
from flask.testing import FlaskClient
from openpyxl import Workbook

from app import create_app
from app.ai.router import effective_classification
from app.chat.conversation import (
    MIN_PROJECT_CONTEXT_CHARS,
    Attachment,
    Conversation,
    Message,
    Role,
)
from app.config import Config
from app.documents.base import DocumentSection, ExtractedDocument
from app.projects.retrieval import clear_cache
from tests._utils import StubAIClient


@pytest.fixture(autouse=True)
def _clean_cache() -> None:
    clear_cache()


@pytest.fixture()
def client(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> FlaskClient:
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "projects"))
    Config.TESTING = True
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _xlsx(cell_text: str) -> bytes:
    workbook = Workbook()
    workbook.active["A1"] = cell_text
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _pdf(text: str) -> bytes:
    """A real PDF carrying ``text`` in an extractable content stream.

    Hand-assembled rather than produced by a renderer, for two reasons.
    A drawing library (reportlab and friends) is a dependency this
    project does not otherwise need, and a fixture file checked into the
    tree would be an opaque blob nobody can diff. Every byte here is
    readable, and the bytes are the point: ``pypdf`` must find this
    string the same way it will find one in the operator's evidence.
    """
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"

    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF\n"
    ).encode()
    return bytes(out)


def _conversation(client: FlaskClient) -> str:
    return client.post("/chat/conversations").get_json()["conversation_id"]


def _project(
    client: FlaskClient, name: str = "Claim 14", classification: str = "cui"
) -> str:
    response = client.post(
        "/projects", json={"name": name, "classification": classification}
    )
    assert response.status_code == 201
    return response.get_json()["project_id"]


def _add_document(client: FlaskClient, project_id: str, text: str) -> None:
    _add_file(client, project_id, _xlsx(text), "exhibit.xlsx")


def _add_file(
    client: FlaskClient, project_id: str, payload: bytes, filename: str
) -> None:
    response = client.post(
        f"/projects/{project_id}/documents",
        data={"file": (io.BytesIO(payload), filename)},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201, response.get_json()


# ---------------------------------------------------------------------------
# effective_classification — the ordering itself
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ((), "cui"),
        (("unclassified",), "unclassified"),
        (("unclassified", "cui"), "cui"),
        (("cui", "unclassified"), "cui"),
        (("unclassified", "itar"), "itar"),
        (("itar", "cui"), "itar"),
        ((None, "unclassified"), "unclassified"),
        (("unclassified", None), "unclassified"),
        (("", "   "), "cui"),
        (("  CUI  ", "unclassified"), "cui"),
    ],
)
def test_the_most_restrictive_classification_wins(given, expected):
    assert effective_classification(*given) == expected


def test_an_unrecognized_classification_outranks_every_known_one():
    """A typo must refuse, not downgrade.

    Ranking an unknown marking as permissive would mean one mis-spelled
    string silently opens a remote path, and the request would succeed
    — which is the failure nobody notices.
    """
    assert effective_classification("unclassified", "SBU") == "sbu"
    assert effective_classification("itar", "nofornbutmisspelt") == (
        "nofornbutmisspelt"
    )


# ---------------------------------------------------------------------------
# the gate on the send path
# ---------------------------------------------------------------------------


def _capture_classification(monkeypatch) -> dict[str, object]:
    captured: dict[str, object] = {}

    def _select(classification, **kwargs):
        captured.update(classification=classification, **kwargs)

        class _Local(StubAIClient):
            def chat(self, messages):
                captured["wire"] = messages
                yield "answer"

        return _Local()

    monkeypatch.setattr("app.routes.chat.select_client", _select)
    return captured


def test_a_cui_workspace_escalates_an_unclassified_session(client, monkeypatch):
    """The hole this feature would otherwise open. See the module docstring."""
    captured = _capture_classification(monkeypatch)

    with client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"

    project_id = _project(client, classification="cui")
    _add_document(client, project_id, "float consumed on task 1200")
    cid = _conversation(client)
    client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    )

    client.post(f"/chat/conversations/{cid}/messages", json={"content": "float?"})

    assert captured["classification"] == "cui"


def test_an_itar_workspace_escalates_past_cui(client, monkeypatch):
    captured = _capture_classification(monkeypatch)
    project_id = _project(client, classification="itar")
    cid = _conversation(client)
    client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    )
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "q"})
    assert captured["classification"] == "itar"


def test_an_unclassified_workspace_does_not_relax_a_cui_session(client, monkeypatch):
    """Escalation must be one-way."""
    captured = _capture_classification(monkeypatch)
    project_id = _project(client, classification="unclassified")
    cid = _conversation(client)
    client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    )
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "q"})
    assert captured["classification"] == "cui"


def test_no_workspace_leaves_the_session_classification_alone(client, monkeypatch):
    captured = _capture_classification(monkeypatch)
    with client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    cid = _conversation(client)
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "q"})
    assert captured["classification"] == "unclassified"


def test_workspace_text_reaches_the_model_as_cited_context(client, monkeypatch):
    captured = _capture_classification(monkeypatch)
    project_id = _project(client)
    _add_document(client, project_id, "float consumed on task 1200")
    cid = _conversation(client)
    client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    )
    client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "float?"}
    ).get_data()

    joined = "\n".join(m["content"] for m in captured["wire"])
    assert "float consumed on task 1200" in joined
    assert "PROJECT DOCUMENT" in joined
    assert "exhibit.xlsx" in joined


def test_pdf_text_reaches_the_model_as_cited_context(client, monkeypatch):
    """The seam nobody had crossed.

    Both halves were already proven: ``tests/test_documents.py`` extracts
    PDFs, and the test above carries an ``.xlsx`` from a workspace into
    the prompt. Nothing joined them. Before this test, *no* test in the
    suite drove a PDF through a project workspace — ``grep -i pdf`` over
    ``test_project_workspace.py``, ``test_projects_routes.py`` and
    ``test_projects_store.py`` returned nothing at all. Two verified
    halves and an unverified join is how a feature ships broken with a
    green suite behind it.
    """
    captured = _capture_classification(monkeypatch)
    project_id = _project(client)
    _add_file(client, project_id, _pdf("delay narrative for window three"), "letter.pdf")
    cid = _conversation(client)
    client.put(f"/chat/conversations/{cid}/project", json={"project_id": project_id})
    client.post(
        f"/chat/conversations/{cid}/messages",
        json={"content": "summarise the delay narrative"},
    ).get_data()

    joined = "\n".join(m["content"] for m in captured["wire"])
    assert "delay narrative for window three" in joined
    assert "PROJECT DOCUMENT" in joined
    assert "letter.pdf" in joined


def test_a_workspace_that_matched_nothing_says_so(client, monkeypatch):
    """The defect the PDF test above found on its first run.

    Retrieval is BM25 over unstemmed tokens, so an exhibit reading
    "delay narrative" matches nothing at all for a question asking
    "what delayed?" — measured, across ``.xlsx`` and ``.pdf`` alike, and
    for every inflection of the word. That is a defensible retrieval
    result. What was not defensible is what followed it: the provider
    returned ``""``, ``build_wire_messages`` had no ``else`` for that
    case, and the prompt went out carrying no workspace material and no
    mention of a workspace. The analyst had selected one, could see it
    selected, and was answered without it in silence.

    The budget-starvation branch beside it had been declared since the
    day it was written, which is how this one was spotted: two adjacent
    paths, one honest.
    """
    captured = _capture_classification(monkeypatch)
    project_id = _project(client)
    _add_file(client, project_id, _pdf("delay narrative for window three"), "letter.pdf")
    cid = _conversation(client)
    client.put(f"/chat/conversations/{cid}/project", json={"project_id": project_id})
    # This used to ask "what delayed?", which missed only because
    # matching was exact-token. Stemming fixed that, so the question is
    # now genuinely unrelated to the exhibit — the declaration still has
    # to fire, because a workspace can still legitimately match nothing.
    client.post(
        f"/chat/conversations/{cid}/messages",
        json={"content": "what is the turbopump bearing clearance?"},
    ).get_data()

    joined = "\n".join(m["content"] for m in captured["wire"])
    assert "delay narrative for window three" not in joined
    assert "retrieval matched no passage" in joined
    assert "workspace was not consulted" in joined


def test_a_workspace_of_excel_and_pdf_delivers_both(client, monkeypatch):
    """The operator's actual described workflow, end to end.

    A workspace holding a spreadsheet *and* a PDF, one conversation, one
    prompt. Asserting each format separately would not catch a retrieval
    stage that returns only the first match, or a budget that silently
    spends itself on whichever document happens to sort first.
    """
    captured = _capture_classification(monkeypatch)
    project_id = _project(client)
    _add_file(client, project_id, _xlsx("baseline finish 2026-03-14"), "schedule.xlsx")
    _add_file(client, project_id, _pdf("contractor letter cites weather"), "letter.pdf")
    cid = _conversation(client)
    client.put(f"/chat/conversations/{cid}/project", json={"project_id": project_id})
    client.post(
        f"/chat/conversations/{cid}/messages",
        json={"content": "reconcile the baseline finish against the letter"},
    ).get_data()

    joined = "\n".join(m["content"] for m in captured["wire"])
    assert "baseline finish 2026-03-14" in joined, "the spreadsheet was dropped"
    assert "contractor letter cites weather" in joined, "the PDF was dropped"
    assert "schedule.xlsx" in joined
    assert "letter.pdf" in joined


# ---------------------------------------------------------------------------
# selection surface
# ---------------------------------------------------------------------------


def test_selecting_a_project_reports_the_effective_classification(client):
    project_id = _project(client, classification="itar")
    cid = _conversation(client)
    body = client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    ).get_json()

    assert body["project_id"] == project_id
    assert body["project"]["classification"] == "itar"
    assert body["effective_classification"] == "itar"


def test_clearing_a_project_returns_to_the_session_classification(client):
    project_id = _project(client, classification="itar")
    cid = _conversation(client)
    client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    )
    body = client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": None}
    ).get_json()

    assert body["project_id"] is None
    assert body["project"] is None
    assert body["effective_classification"] == "cui"


def test_an_unknown_project_is_a_404_rather_than_a_silent_clear(client):
    """Being answered without the workspace you believe is applied is worse
    than being refused."""
    cid = _conversation(client)
    assert (
        client.put(
            f"/chat/conversations/{cid}/project", json={"project_id": "f" * 32}
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/chat/conversations/{cid}/project", json={"project_id": "nope"}
        ).status_code
        == 404
    )


def test_a_malformed_body_is_rejected(client):
    cid = _conversation(client)
    assert client.put(f"/chat/conversations/{cid}/project", json={}).status_code == 400
    assert (
        client.put(
            f"/chat/conversations/{cid}/project", json={"project_id": 7}
        ).status_code
        == 400
    )


def test_another_sessions_conversation_is_not_reachable(client):
    cid = _conversation(client)
    with client.session_transaction() as flask_session:
        flask_session.clear()
    assert (
        client.put(
            f"/chat/conversations/{cid}/project", json={"project_id": None}
        ).status_code
        == 404
    )


def test_reading_a_conversation_carries_its_workspace(client):
    project_id = _project(client)
    _add_document(client, project_id, "float")
    cid = _conversation(client)
    client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    )

    body = client.get(f"/chat/conversations/{cid}").get_json()
    assert body["project"]["name"] == "Claim 14"
    assert body["project"]["document_count"] == 1
    assert body["effective_classification"] == "cui"


def test_a_deleted_workspace_leaves_the_conversation_readable(client):
    """An analyst whose project vanished gets an empty selector, not a 500."""
    project_id = _project(client)
    cid = _conversation(client)
    client.put(
        f"/chat/conversations/{cid}/project", json={"project_id": project_id}
    )
    client.delete(f"/projects/{project_id}")

    body = client.get(f"/chat/conversations/{cid}").get_json()
    assert body["project"] is None
    assert body["effective_classification"] == "cui"


# ---------------------------------------------------------------------------
# the prompt budget
# ---------------------------------------------------------------------------


def _attachment(text: str, filename: str = "big.xlsx") -> Attachment:
    document = ExtractedDocument(
        source_name=filename,
        kind="xlsx",
        sections=(DocumentSection(label="Sheet1", text=text),),
        metadata={},
        warnings=(),
    )
    return Attachment(
        attachment_id="a" * 32,
        filename=filename,
        kind="xlsx",
        byte_size=len(text),
        sha256="0" * 64,
        document=document,
    )


def _bare() -> Conversation:
    conversation = Conversation(conversation_id="c" * 32, session_id="s")
    conversation.append(Message(role=Role.USER, content="what is the float?"))
    return conversation


def test_workspace_context_joins_the_prompt():
    conversation = _bare()
    wire = conversation.build_wire_messages(
        project_context_provider=lambda budget: "WORKSPACE"
    )
    assert any(m["content"] == "WORKSPACE" for m in wire)


def test_the_workspace_is_offered_only_what_the_attachments_leave():
    """A workspace joins the budget; it does not extend it."""
    seen: list[int] = []
    conversation = _bare()
    conversation.attach(_attachment("x" * 50_000))
    conversation.build_wire_messages(
        attachment_budget=60_000,
        project_context_provider=lambda budget: seen.append(budget) or "",
    )
    assert seen and seen[0] < 60_000


def test_a_starved_workspace_is_declared_rather_than_dropped():
    """Silence here would let the model answer as though it had the workspace."""
    conversation = _bare()
    conversation.attach(_attachment("x" * 200_000))
    wire = conversation.build_wire_messages(
        attachment_budget=MIN_PROJECT_CONTEXT_CHARS + 10,
        project_context_provider=lambda budget: "WORKSPACE",
    )
    joined = "\n".join(m["content"] for m in wire)
    assert "WORKSPACE" not in joined
    assert "consumed the whole context budget" in joined


def _distinct_attachment(text: str, index: int) -> Attachment:
    """Like ``_attachment`` but with a unique id, so several can coexist.

    ``_attachment`` hardcodes ``"a" * 32``. Attachments live in a dict
    keyed on that id, so building nine of them with the helper yields
    one attachment, and a budget test written on it would pass for the
    wrong reason.
    """
    name = f"exhibit-{index:02d}.xlsx"
    document = ExtractedDocument(
        source_name=name,
        kind="xlsx",
        sections=(DocumentSection(label="Sheet1", text=text),),
        metadata={},
        warnings=(),
    )
    return Attachment(
        attachment_id=f"{index:032d}",
        filename=name,
        kind="xlsx",
        byte_size=len(text),
        sha256=f"{index:064d}",
        document=document,
    )


def test_nine_attachments_each_reach_the_model_whole():
    """The analyst's actual screen, and the reason the budget was uncapped.

    The cap was 60,000 characters shared across every attachment. With
    nine files that is ``60000 // 9`` — about 6,600 each, roughly eighty
    rows of a wide pricing sheet — and the analyst had exactly nine
    attached. One sheet announced a 500-row cut; the far larger loss
    underneath it was this division, and it announced itself only
    per-file, where it read as nine small trims rather than one large
    one.

    Each document here is 40,000 characters, so all nine together are
    360,000 — six times the old total budget. Every one must arrive
    intact.
    """
    conversation = _bare()
    for index in range(9):
        conversation.attach(
            _distinct_attachment(f"MARKER-{index} " + ("x" * 40_000), index)
        )

    wire = conversation.build_wire_messages()
    joined = "\n".join(m["content"] for m in wire)

    assert len(conversation.attachments) == 9
    for index in range(9):
        assert f"MARKER-{index}" in joined, f"attachment {index} never reached the wire"
    assert "TRUNCATED" not in joined
    assert len(joined) > 350_000, "the attachments were trimmed somewhere"


def test_an_explicit_budget_still_trims_and_still_says_so():
    """Uncapped is the default, not the only setting.

    A caller with a reason to bound the prompt must still be able to,
    and the trim must still be declared — the ruling removed the
    default, it did not remove the mechanism.
    """
    conversation = _bare()
    conversation.attach(_distinct_attachment("y" * 40_000, 0))

    wire = conversation.build_wire_messages(attachment_budget=5_000)
    joined = "\n".join(m["content"] for m in wire)

    assert "TRUNCATED" in joined


def test_a_long_transcript_is_kept_whole_by_default():
    """The transcript budget was uncapped by the same ruling.

    Dropping the analyst's earlier turns is the same class of loss as
    dropping their spreadsheet rows, and it was declared the same way —
    which made it easy to accept and easy to miss.
    """
    conversation = _bare()
    for index in range(40):
        conversation.append(Message(role=Role.USER, content=f"TURN-{index} " + "z" * 3_000))

    wire = conversation.build_wire_messages()
    joined = "\n".join(m["content"] for m in wire)

    assert "earlier turn(s) of this conversation were omitted" not in joined
    for index in (0, 20, 39):
        assert f"TURN-{index}" in joined


def test_no_provider_means_no_workspace_message():
    wire = _bare().build_wire_messages()
    joined = "\n".join(m["content"] for m in wire)
    assert "workspace" not in joined.lower()


def test_the_workspace_sits_before_this_conversations_attachments():
    """Background first, the analyst's own attachment nearest the question."""
    conversation = _bare()
    conversation.attach(_attachment("attached text"))
    wire = conversation.build_wire_messages(
        system_prompt="SYS", project_context_provider=lambda budget: "WORKSPACE"
    )
    contents = [m["content"] for m in wire]
    workspace = next(i for i, c in enumerate(contents) if c == "WORKSPACE")
    attachment = next(i for i, c in enumerate(contents) if "attached text" in c)
    assert contents[0] == "SYS"
    assert workspace < attachment


def test_a_conversation_summary_carries_its_project_id():
    conversation = _bare()
    assert conversation.summary()["project_id"] is None
    conversation.project_id = "b" * 32
    assert conversation.summary()["project_id"] == "b" * 32


# ---------------------------------------------------------------------------
# pre-flight refusal — the 348 MB prompt
# ---------------------------------------------------------------------------


def test_an_impossible_prompt_is_refused_before_anything_is_transmitted(client):
    """The operator's own failure, reproduced small.

    Measured from their egress log on 2026-09-22: twenty-nine attached
    workbooks assembled to **348,119,854 bytes**, and the gateway
    answered ``413`` after nine seconds of uploading a third of a
    gigabyte of CUI. A 635-byte question on the same session and key
    answered ``200``, so nothing was wrong except the size.

    The refusal is local and says so. An analyst reading "413" has to
    know whether their material crossed the wire, and here it did not.
    """
    from app.routes import chat as chat_route

    cid = _conversation(client)
    original = chat_route.REQUEST_SANITY_LIMIT_CHARS
    chat_route.REQUEST_SANITY_LIMIT_CHARS = 500
    try:
        response = client.post(
            f"/chat/conversations/{cid}/messages",
            json={"content": "deep dive these documents " + ("x" * 2_000)},
        )
    finally:
        chat_route.REQUEST_SANITY_LIMIT_CHARS = original

    assert response.status_code == 413
    body = response.get_json()
    assert body["error"] == "request_too_large"
    assert "did not leave this machine" in body["message"]
    assert "project workspace" in body["message"]
    assert body["assembled_bytes"] > body["limit_bytes"]


def test_an_ordinary_prompt_is_not_refused(client, monkeypatch):
    """The guard must not become the cap the operator rejected."""
    captured = _capture_classification(monkeypatch)
    cid = _conversation(client)

    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "what is the float?"}
    )
    response.get_data()

    assert response.status_code == 200
    assert captured["wire"]


def test_the_guard_can_be_switched_off_entirely(client, monkeypatch):
    """Zero disables it. The operator uncapped this tool on purpose."""
    from app.routes import chat as chat_route

    _capture_classification(monkeypatch)
    cid = _conversation(client)
    original = chat_route.REQUEST_SANITY_LIMIT_CHARS
    chat_route.REQUEST_SANITY_LIMIT_CHARS = 0
    try:
        response = client.post(
            f"/chat/conversations/{cid}/messages",
            json={"content": "x" * 50_000},
        )
    finally:
        chat_route.REQUEST_SANITY_LIMIT_CHARS = original

    assert response.status_code == 200
