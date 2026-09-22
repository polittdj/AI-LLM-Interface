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
    response = client.post(
        f"/projects/{project_id}/documents",
        data={"file": (io.BytesIO(_xlsx(text)), "exhibit.xlsx")},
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

        class _Local:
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
    client.post(f"/chat/conversations/{cid}/messages", json={"content": "float?"})

    joined = "\n".join(m["content"] for m in captured["wire"])
    assert "float consumed on task 1200" in joined
    assert "PROJECT DOCUMENT" in joined
    assert "exhibit.xlsx" in joined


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
