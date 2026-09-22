"""Every way this tool could answer with nothing at all.

**Written from a live incident, 2026-09-22.** The operator reported
that neither a project workspace nor a plain conversation produced "any
type of response". Their egress log settled where it was not: no chat
request had reached the gateway for fifty minutes, so the gateway was
innocent. What the investigation turned up instead was that the chat
path had *five* separate ways to end a turn with a blank rectangle and
no error — four in the server, one in the browser — and that nothing on
screen or in the audit trail distinguished them.

The rule these tests pin is one sentence: **a turn always produces
something to read.** An answer, or a statement of why there is none.
Silence is never an outcome.

Each test below was confirmed to fail with its fix reverted. A test
asserting that something *does not happen* passes identically against
deleted code unless you check — ``HANDOFF.md §8.1j``.
"""

from __future__ import annotations

import json

import pytest
from flask.testing import FlaskClient

from app.ai.base import AIClient
from app.ai.egress_log import EgressLog, Operation, record_refusal
from app.ai.gateway_client import GatewayClient
from tests._utils import StubAIClient


def _frames(body: str) -> list[tuple[str, dict]]:
    """Parse the SSE body into ``(event, payload)`` pairs."""
    out: list[tuple[str, dict]] = []
    for block in body.split("\n\n"):
        name, data = None, None
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if name and data:
            out.append((name, json.loads(data)))
    return out


def _conversation(client: FlaskClient) -> str:
    with client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    return client.post("/chat/conversations", json={}).get_json()["conversation_id"]


def _send(client: FlaskClient, stub, monkeypatch) -> list[tuple[str, dict]]:
    cid = _conversation(client)
    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: stub)
    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "what changed?"}
    )
    assert response.status_code == 200
    return _frames(response.get_data(as_text=True))


def _sse(*lines: str) -> list[bytes]:
    return [f"{line}\n".encode() for line in lines]


# ---------------------------------------------------------------------------
# 1. A backend failing with anything but RuntimeError
# ---------------------------------------------------------------------------


def test_a_non_runtime_error_is_reported_rather_than_killing_the_stream(
    client, monkeypatch
):
    """The measured defect: ``except RuntimeError`` was the only clause.

    Anything else escaped the generator, Flask closed the socket
    mid-stream, and the browser rendered an empty assistant bubble with
    no error. Reproduced before the fix; this asserts the replacement.
    """

    class _Exploding(StubAIClient):
        def chat(self, messages):
            raise ValueError("a defect with a message of its own")
            yield  # pragma: no cover

    frames = _send(client, _Exploding(), monkeypatch)
    errors = [payload for name, payload in frames if name == "error"]

    assert errors, "a failed turn produced no error frame at all"
    assert "ValueError" in errors[0]["message"]
    assert [name for name, _ in frames][-1] == "done"


def test_an_unexpected_exception_reports_its_class_and_not_its_text(
    client, monkeypatch
):
    """§2d. A RuntimeError's text is written for an operator to read; an
    arbitrary exception's is not, and may carry a fragment of the
    material under analysis. The class name is the whole disclosure."""

    class _Leaky(StubAIClient):
        def chat(self, messages):
            raise KeyError("CONTRACT-4471 mobilization float")
            yield  # pragma: no cover

    frames = _send(client, _Leaky(), monkeypatch)
    blob = json.dumps(frames)

    assert "KeyError" in blob
    assert "CONTRACT-4471" not in blob
    assert "mobilization" not in blob


# ---------------------------------------------------------------------------
# 2. A stream that completes having produced nothing
# ---------------------------------------------------------------------------


def test_a_completed_stream_with_no_answer_says_so(client, monkeypatch):
    """Measured: a gateway answering 200 with frames this tool cannot
    read emitted ``done`` alone. The browser rendered an empty bubble —
    no text, no error, nothing to act on."""

    class _Mute(StubAIClient):
        def chat(self, messages):
            return iter(())

    frames = _send(client, _Mute(), monkeypatch)
    names = [name for name, _ in frames]

    assert names != ["done"], "a stream that answered nothing said nothing"
    assert "error" in names
    message = next(p["message"] for n, p in frames if n == "error")
    assert "without returning any answer text" in message


def test_a_model_that_only_deliberated_is_named_as_such(client, monkeypatch):
    """Deliberated-and-never-concluded is a different failure from
    said-nothing-at-all, and the analyst's next move differs with it."""

    class _Ruminating(StubAIClient):
        def chat_events(self, messages):
            yield ("reasoning", "weighing the float values" * 10)

    frames = _send(client, _Ruminating(), monkeypatch)
    message = next(p["message"] for n, p in frames if n == "error")

    assert "reasoning" in message
    assert "deliberated and never concluded" in message


# ---------------------------------------------------------------------------
# 3. Reasoning models: visible, but never mistaken for the answer
# ---------------------------------------------------------------------------


def test_reasoning_deltas_surface_as_thinking_frames(client, monkeypatch):
    class _Thinker(StubAIClient):
        def chat_events(self, messages):
            yield ("reasoning", "reading exhibit B")
            yield ("content", "Activity A1010 slipped 16 days.")

    frames = _send(client, _Thinker(), monkeypatch)
    names = [name for name, _ in frames]

    assert "thinking" in names, "a deliberating model showed no sign of life"
    assert names.index("thinking") < names.index("delta")
    assert next(p for n, p in frames if n == "thinking")["characters"] > 0


def test_reasoning_text_never_reaches_the_transcript(client, monkeypatch):
    """Scratch work is not a finding. A thinking frame carries a
    character count and nothing else — the deliberation's text must not
    be transmitted to the browser or recorded as an answer."""
    secret = "maybe the contractor fabricated this"

    class _Thinker(StubAIClient):
        def chat_events(self, messages):
            yield ("reasoning", secret)
            yield ("content", "No evidence of fabrication.")

    cid = _conversation(client)
    monkeypatch.setattr("app.routes.chat.select_client", lambda *a, **k: _Thinker())
    body = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "any tampering?"}
    ).get_data(as_text=True)

    assert secret not in body
    stored = client.get(f"/chat/conversations/{cid}").get_json()
    assert secret not in json.dumps(stored)
    assert "No evidence of fabrication." in json.dumps(stored)


# ---------------------------------------------------------------------------
# 4. The parser that dropped a thinking model's only output
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["reasoning_content", "reasoning", "thinking"])
def test_the_parser_reads_every_reasoning_field_in_use(key: str):
    """Measured 2026-09-22: the parser read ``delta.content`` alone, so
    a thinking model's entire stream parsed to the empty list. Three
    field names because three shims use three names and none is in the
    OpenAI specification."""
    stream = _sse(
        "data: " + json.dumps({"choices": [{"delta": {key: "deliberating"}}]}),
        'data: {"choices":[{"delta":{"content":"done"}}]}',
        "data: [DONE]",
    )
    assert list(GatewayClient._iter_sse_events(iter(stream))) == [
        ("reasoning", "deliberating"),
        ("content", "done"),
    ]


def test_a_delta_carrying_two_reasoning_fields_emits_one_frame():
    stream = _sse(
        'data: {"choices":[{"delta":{"reasoning_content":"x","thinking":"x"}}]}',
        "data: [DONE]",
    )
    assert list(GatewayClient._iter_sse_events(iter(stream))) == [("reasoning", "x")]


def test_chat_yields_answer_text_only(monkeypatch):
    """``chat`` is the answer; ``chat_events`` is the answer plus the
    evidence that work is happening. Conflating them would record the
    model's scratch work as a finding."""

    class _Gateway(GatewayClient):
        def __init__(self):
            pass

        def chat_events(self, messages):
            yield ("reasoning", "scratch")
            yield ("content", "answer")

    assert list(_Gateway().chat([])) == ["answer"]


def test_the_default_chat_events_reports_everything_as_content():
    """A backend that cannot distinguish the two must not be guessed at.

    Deliberately a default on the ABC rather than a ``hasattr`` probe:
    the last capability probe on this class cost every local backend
    the whole conversation. ``HANDOFF.md §6.6``.
    """

    class _Plain(AIClient):
        def is_available(self):
            return True

        def generate(self, prompt):
            yield "from the flattened prompt"

    assert list(_Plain().chat_events([{"role": "user", "content": "hi"}])) == [
        ("content", "from the flattened prompt")
    ]


# ---------------------------------------------------------------------------
# 5. The audit trail's own honesty
# ---------------------------------------------------------------------------


def test_a_refusal_records_the_attestation_that_was_actually_in_force():
    """``operator_attested`` was hardcoded ``False`` on every refusal.

    An auditor reading "attested: false" beside a refusal would conclude
    the attestation gate fired, when the refusal was in fact a missing
    credential. This is the field that misled the 2026-09-22
    investigation before it was read against the source.
    """
    log = EgressLog()
    record_refusal(
        log,
        gateway_id="nasa-fast-luna",
        classification="cui",
        session_id="s1",
        reason="No API key supplied.",
        operation=Operation.CHAT,
        operator_attested=True,
    )
    assert [r.operator_attested for r in log] == [True]


def test_a_failed_turn_names_the_backend_that_failed(client, monkeypatch):
    """The gap that misled the 2026-09-22 investigation.

    Only the gateway client writes to the egress log; the local path is
    localhost traffic and logs nothing, by design. So an empty trail
    means "no *remote* request" and not "no request" — which was read
    the wrong way round for an hour. A failing turn names its own
    destination rather than leaving it to a log that would never have
    mentioned it.
    """

    class _Mute(StubAIClient):
        model = "schedule-analyst"

        def chat(self, messages):
            return iter(())

    frames = _send(client, _Mute(), monkeypatch)
    message = next(p["message"] for n, p in frames if n == "error")
    assert "_Mute / schedule-analyst" in message


def test_an_unparseable_ollama_response_halts_instead_of_vanishing():
    """A 200 carrying a non-JSON line raised a bare JSONDecodeError,
    which escaped the route's RuntimeError-only handler and produced an
    empty bubble. A protocol failure is a halt like any other. §2f."""
    import urllib.request
    from contextlib import contextmanager

    from app.ai.ollama_client import OllamaClient

    class _Body:
        status = 200

        def __iter__(self):
            return iter([b"<html>proxy interception page</html>\n"])

    @contextmanager
    def _fake_urlopen(*args, **kwargs):
        yield _Body()

    original = urllib.request.urlopen
    urllib.request.urlopen = _fake_urlopen
    try:
        with pytest.raises(RuntimeError, match="could not parse"):
            list(OllamaClient().generate("anything"))
    finally:
        urllib.request.urlopen = original
