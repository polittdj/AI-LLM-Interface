"""The curated library in the chat: when it speaks, and what it may say.

It was built, tested and never asked: no route called it until 2026-12-25. So
the first test goes through the route and reads what the model was handed.
"""

from __future__ import annotations

import pathlib

import pytest
from flask.testing import FlaskClient

import app.routes.chat as chat_route
from app import create_app
from app.chat.conversation import Conversation, Message, Role, default_store
from app.config import Config
from app.knowledge.corpus import load_skill_corpus
from app.knowledge.index import to_prompt_context
from app.knowledge.reference import (
    HEADER,
    MAX_CHARS,
    MAX_PASSAGES,
    REFERENCE_SKILLS,
    SKILLS_DIR,
    reference_base,
    render_reference,
)
from tests._utils import StubAIClient


class _Recorder(StubAIClient):
    def __init__(self) -> None:
        self.wires: list[list[dict[str, str]]] = []

    def chat(self, messages):
        self.wires.append([dict(message) for message in messages])
        yield "an answer"


@pytest.fixture()
def client(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> FlaskClient:
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(Config, "TESTING", True)
    default_store().clear_all()
    yield create_app().test_client()
    default_store().clear_all()


@pytest.fixture()
def model(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    recorder = _Recorder()
    monkeypatch.setattr(chat_route, "select_client", lambda *a, **k: recorder)
    return recorder


def _ask(client: FlaskClient, *questions: str) -> None:
    cid = client.post("/chat/conversations").get_json()["conversation_id"]
    for question in questions:
        reply = client.post(
            f"/chat/conversations/{cid}/messages", json={"content": question}
        )
        assert reply.status_code == 200
        reply.get_data()


def _sources(rendered: str) -> list[str]:
    return [
        line[1:].split(" › ")[0]
        for line in rendered.splitlines()
        if line.startswith("[") and " › " in line and line.endswith("]")
    ]


def test_a_question_about_method_reaches_the_model_with_the_library(client, model):
    _ask(client, "Is this concurrent delay?")
    [wire] = model.wires
    assert wire[0]["content"] == chat_route.SYSTEM_PROMPT
    assert wire[1]["role"] == "system"
    assert wire[1]["content"].startswith(HEADER)
    assert "6.2 Concurrent delay" in wire[1]["content"]
    assert wire[-1] == {"role": "user", "content": "Is this concurrent delay?"}


def test_the_library_goes_with_its_own_question_and_not_the_next(client, model):
    _ask(client, "What is the CPLI?", "Summarize this contract")
    first, second = model.wires
    assert any(HEADER in message["content"] for message in first)
    assert not any(HEADER in message["content"] for message in second)


@pytest.mark.parametrize(
    "question",
    [
        "hello",
        "What is the total of the bid price column?",
        "Summarize this contract",
        "What is the baseline price?",
        "Is payment delayed by the lag in approval?",
        "Which vendors are critical?",
        "List the tasks that finish in March",
        "Where are the as-built drawings listed?",
        "Write an email about the Slack channel",
    ],
)
def test_any_other_question_carries_none_of_it(question: str):
    assert render_reference(question) == ""


@pytest.mark.parametrize(
    ("question", "source", "section"),
    [
        ("Which delay analysis method should I use?", "forensic-delay-and-evidence", "5.2"),
        ("How do I run a windows analysis?", "forensic-delay-and-evidence", "5.4"),
        ("Build a time impact analysis fragnet", "forensic-delay-and-evidence", "5.5"),
        ("Explain collapsed as-built", "forensic-delay-and-evidence", "5.7"),
        ("Who owns the float?", "forensic-delay-and-evidence", "6.4"),
        ("What does TFCI mean?", "forensic-delay-and-evidence", "8.3"),
        ("What is the DCMA high float threshold?", "dcma-14-point-assessment", "4.6"),
        ("What drives UID 152 on the driving path?", "driving-slack-and-paths", "5."),
        ("Was logic manipulated between these versions?", "forensic-manipulation-patterns", "4."),
        ("What happens at a KDP?", "nasa-program-project-governance", ""),
    ],
)
def test_the_best_passage_is_the_one_asked_about(question, source, section):
    rendered = render_reference(question)
    first = next(line for line in rendered.splitlines() if line.startswith(f"[{source}"))
    assert _sources(rendered)[0] == source
    assert f"› {section}" in first


def test_every_name_on_the_list_is_a_skill_that_exists():
    """A renamed folder would drop out of the chat without a word."""
    assert set(reference_base().sources()) == REFERENCE_SKILLS


def test_what_tells_a_developer_how_to_build_the_tool_stays_out():
    present = {chunk.source_id for chunk in load_skill_corpus(SKILLS_DIR)}
    assert present - REFERENCE_SKILLS == {
        "cui-compliance-constraints",
        "mpp-parsing-com-automation",
    }, "a new skill: decide whether an analyst's question may draw on it"


def test_sections_that_manage_the_file_are_not_offered():
    everything = reference_base().search("references purpose cross-skill cover", limit=500)
    for hit in everything:
        title = hit.chunk.heading_trail[-1].lower()
        assert not title.endswith("references")
        assert "cross-skill" not in title
        assert "purpose" not in title


def test_it_says_that_its_figures_are_not_results():
    rendered = render_reference("What is earned schedule?")
    assert "never report one as a result" in rendered
    assert rendered.index(HEADER) == 0


def test_three_passages_always_fit_whole():
    longest = sorted(
        (hit for hit in reference_base().search("schedule float delay path", limit=500)),
        key=lambda hit: len(hit.chunk.text),
    )[-MAX_PASSAGES:]
    assert "TRUNCATED" not in to_prompt_context(longest, max_chars=MAX_CHARS)


def test_a_copy_without_the_library_answers_without_it(tmp_path: pathlib.Path):
    assert render_reference("What is the CPLI?", tmp_path) == ""


def test_the_workspace_stays_nearer_the_question_than_the_library():
    conversation = Conversation(conversation_id="c", session_id="s")
    conversation.append(Message(role=Role.USER, content="Q"))
    wire = conversation.build_wire_messages(
        system_prompt="SYS",
        project_context_provider=lambda budget: "WORKSPACE",
        reference_context="LIBRARY",
    )
    assert [message["content"] for message in wire] == ["SYS", "LIBRARY", "WORKSPACE", "Q"]
