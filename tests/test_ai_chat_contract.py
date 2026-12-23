"""Every backend must receive the whole prompt, not the last message.

This file exists because a green test suite certified the opposite.

`app/routes/chat.py` dispatched on ``hasattr(client, "chat")`` and fell
back to ``generate(user_message.content)``. Only ``GatewayClient``
defined ``chat``, so on the local backends — the ones
``cui-compliance-constraints §2b`` makes the default for all CUI work —
the system prompt, the attached documents, the selected project
workspace and the entire transcript were computed and then **discarded**.
The model answered from the latest message alone and the answer looked
plausible, which is the worst way for this to fail.

**Why the existing tests passed.** `tests/test_project_workspace.py`
asserts that workspace text reaches the model, and it does so by
monkeypatching ``select_client`` with a stub that defines ``chat``. The
stub therefore took the branch the real local clients could not, and
the assertion proved the *wire was assembled* correctly rather than
that any real backend receives it. A fake standing in for the thing
under test cannot be more capable than the thing under test.

So the tests here are written against the **real client classes**. The
transport is stubbed at the last possible moment — the method that
opens a socket — and nothing else is substituted.
"""

from __future__ import annotations

import io
import pathlib
from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient
from openpyxl import Workbook

from app import create_app
from app.ai.base import AIClient, flatten_messages
from app.ai.claude_client import ClaudeClient
from app.ai.ollama_client import OllamaClient
from app.config import Config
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


# ---------------------------------------------------------------------------
# the contract itself
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", [OllamaClient, ClaudeClient])
def test_every_client_answers_chat(cls: type[AIClient]):
    """Not ``hasattr``-optional. A backend without it silently degrades."""
    assert hasattr(cls, "chat")
    assert callable(cls.chat)


@pytest.mark.parametrize("cls", [OllamaClient, ClaudeClient])
def test_the_default_chat_forwards_every_turn_to_generate(
    cls: type[AIClient], monkeypatch: pytest.MonkeyPatch
):
    """The real client, with only its transport replaced.

    This is the assertion the old suite could not make: that a backend
    which defines *only* ``generate`` still sees the system prompt, the
    workspace and the attachment rather than the last message alone.
    """
    seen: list[str] = []

    def _capture(self, prompt: str) -> Iterator[str]:
        seen.append(prompt)
        yield "ok"

    monkeypatch.setattr(cls, "generate", _capture)
    # ClaudeClient refuses to be constructed while CUI-safe mode is on
    # — a separate and correct gate, asserted in tests/test_ai_cui_gate.py.
    # It is relaxed here only so the prompt-assembly contract can be
    # exercised, and monkeypatch restores it.
    monkeypatch.setattr(Config, "CUI_SAFE_MODE", False)

    wire = [
        {"role": "system", "content": "SYSTEM PROMPT"},
        {"role": "system", "content": "PROJECT WORKSPACE EXHIBIT"},
        {"role": "system", "content": "ATTACHED DOCUMENT TEXT"},
        {"role": "user", "content": "earlier question"},
        {"role": "assistant", "content": "earlier answer"},
        {"role": "user", "content": "what is the float?"},
    ]
    assert list(cls().chat(wire)) == ["ok"]

    assert len(seen) == 1
    for expected in (
        "SYSTEM PROMPT",
        "PROJECT WORKSPACE EXHIBIT",
        "ATTACHED DOCUMENT TEXT",
        "earlier question",
        "earlier answer",
        "what is the float?",
    ):
        assert expected in seen[0], f"{expected!r} was dropped"


def test_flattening_labels_the_speakers():
    """Unlabelled concatenation lets a model answer its own question."""
    rendered = flatten_messages(
        [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "U"},
            {"role": "assistant", "content": "A"},
        ]
    )
    assert rendered == "System: S\n\nAnalyst: U\n\nAssistant: A"


def test_an_unknown_role_is_labelled_rather_than_dropped():
    """Losing a turn is worse than labelling it oddly."""
    rendered = flatten_messages([{"role": "auditor", "content": "note"}])
    assert "note" in rendered
    assert "Auditor" in rendered


def test_empty_content_is_skipped():
    assert flatten_messages([{"role": "user", "content": ""}]) == ""


# ---------------------------------------------------------------------------
# end to end through the route, against a real client class
# ---------------------------------------------------------------------------


def test_the_route_sends_the_workspace_to_a_generate_only_backend(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
):
    """The regression, end to end.

    Nothing is faked except ``OllamaClient.generate``, the one method
    that opens a socket. Before the fix this prompt contained the
    analyst's question and nothing else.
    """
    seen: list[str] = []

    def _capture(self, prompt: str) -> Iterator[str]:
        seen.append(prompt)
        yield "answer"

    monkeypatch.setattr(OllamaClient, "generate", _capture)

    project_id = client.post(
        "/projects", json={"name": "Claim 14", "classification": "cui"}
    ).get_json()["project_id"]
    assert (
        client.post(
            f"/projects/{project_id}/documents",
            data={
                "file": (
                    io.BytesIO(_xlsx("float consumed on task 1200")),
                    "exhibit.xlsx",
                )
            },
            content_type="multipart/form-data",
        ).status_code
        == 201
    )

    cid = client.post("/chat/conversations").get_json()["conversation_id"]
    assert (
        client.put(
            f"/chat/conversations/{cid}/project", json={"project_id": project_id}
        ).status_code
        == 200
    )

    client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "float?"}
    ).get_data()

    assert len(seen) == 1, "the backend was not reached exactly once"
    prompt = seen[0]
    assert "float consumed on task 1200" in prompt, "workspace text was dropped"
    assert "exhibit.xlsx" in prompt, "the citation was dropped"
    assert "PROJECT DOCUMENT" in prompt, "the trust marker was dropped"
    assert "float?" in prompt, "the question itself was dropped"
