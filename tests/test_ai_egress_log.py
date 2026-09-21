"""Tests for the outbound-transmission audit trail.

The central claim is that content cannot enter the audit trail. That is
asserted mechanically rather than by inspection: a recognizable secret
string is pushed through a real streaming transmission, and the
serialized records are searched for it.

No network. The transport is a fake that yields SSE frames in-process.
"""

from __future__ import annotations

import io
import json
import pathlib
import urllib.error
from unittest.mock import patch

import pytest

from app.ai.egress_log import (
    EgressContext,
    EgressLog,
    EgressRecord,
    Operation,
    Outcome,
    default_log,
    record_refusal,
    verify_no_content,
)
from app.ai.gateway_client import GatewayClient
from app.ai.gateway_registry import ApprovedGateway

SECRET_KEY = "sk-live-credential-never-logged"
PROMPT = "PROMPT-CANARY-task-name-that-is-CUI"
REPLY = "REPLY-CANARY-schedule-detail"

GATEWAY = ApprovedGateway(
    id="test-gw",
    label="Test gateway",
    base_url="https://gateway.example.test",
    wire_format="openai",
    auth_scheme="bearer",
    key_prefix="sk-",
    authorizes=("cui",),
    ato_reference="ATO-2026-0001",
    approving_authority="Test AO",
    accreditation_expires="2030-01-01",
)


def _record(**overrides: object) -> EgressRecord:
    fields: dict[str, object] = {
        "operation": Operation.CHAT,
        "outcome": Outcome.OK,
        "gateway_id": "test-gw",
        "base_url": "https://gateway.example.test",
        "classification": "cui",
        "model": "m",
        "session_id": "s1",
        "operator_attested": True,
        "ato_reference": "ATO-2026-0001",
    }
    fields.update(overrides)
    return EgressRecord.now(**fields)


class _FakeResponse(io.BytesIO):
    """Minimal stand-in for an HTTP response used as a context manager."""

    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()
        return False


def _sse_body(reply: str) -> bytes:
    frames = [
        json.dumps({"choices": [{"delta": {"content": reply}}]}),
        "[DONE]",
    ]
    return "".join(f"data: {frame}\n" for frame in frames).encode()


# ---------------------------------------------------------------------------
# The record type
# ---------------------------------------------------------------------------


def test_record_has_no_field_capable_of_holding_content():
    """Enforcement is the shape of the type, not a sanitizer someone runs."""
    fields = set(EgressRecord.__dataclass_fields__)
    for forbidden in ("prompt", "message", "content", "body", "text", "api_key"):
        assert not any(forbidden in name for name in fields), (
            f"EgressRecord has a field matching {forbidden!r}; content has "
            f"somewhere to go"
        )


def test_record_timestamp_is_timezone_aware_utc():
    assert _record().timestamp.endswith("+00:00")


def test_refusal_records_are_not_counted_as_transmissions():
    assert _record(outcome=Outcome.REFUSED).transmitted is False
    assert _record(outcome=Outcome.OK).transmitted is True
    assert _record(outcome=Outcome.HTTP_ERROR).transmitted is True


def test_record_serializes_to_one_json_line():
    line = _record().to_json()
    assert "\n" not in line
    assert json.loads(line)["gateway_id"] == "test-gw"


# ---------------------------------------------------------------------------
# The log
# ---------------------------------------------------------------------------


def test_log_is_append_only():
    log = EgressLog()
    for verb in ("update", "delete", "remove", "clear", "pop", "truncate"):
        assert not hasattr(log, verb), f"EgressLog exposes {verb}()"


def test_refusals_are_recorded_because_they_evidence_the_control():
    log = EgressLog()
    record_refusal(
        log,
        gateway_id="test-gw",
        classification="cui",
        session_id="s1",
        reason="accreditation expired",
    )
    entry = log.records()[0]
    assert entry.outcome is Outcome.REFUSED
    assert entry.request_bytes == 0
    assert entry.base_url == "", "a refusal must not imply a destination was used"
    assert "expired" in entry.refusal_reason


def test_refusal_with_no_selection_still_names_the_absence():
    log = EgressLog()
    record_refusal(
        log, gateway_id="", classification="cui", session_id="s", reason="none selected"
    )
    assert log.records()[0].gateway_id == "(none selected)"


def test_retention_drops_oldest_and_reports_the_loss():
    log = EgressLog(retention=5)
    for index in range(12):
        log.record(_record(model=f"m{index}"))
    assert len(log) == 5
    assert log.dropped_count == 7
    assert log.records()[-1].model == "m11"


def test_records_filter_by_session_gateway_and_outcome():
    log = EgressLog()
    log.record(_record(session_id="a", gateway_id="g1"))
    log.record(_record(session_id="b", gateway_id="g1"))
    log.record(_record(session_id="a", gateway_id="g2", outcome=Outcome.HTTP_ERROR))

    assert len(log.records(session_id="a")) == 2
    assert len(log.records(gateway_id="g1")) == 2
    assert len(log.records(outcome=Outcome.HTTP_ERROR)) == 1
    assert len(log.records(limit=1)) == 1


def test_summary_aggregates_without_exposing_records():
    log = EgressLog()
    log.record(_record(request_bytes=100, response_bytes=900))
    log.record(_record(request_bytes=50, response_bytes=450))
    record_refusal(
        log, gateway_id="g", classification="cui", session_id="s", reason="r"
    )

    summary = log.summary()
    assert summary["total_records"] == 3
    assert summary["transmissions"] == 2
    assert summary["refusals"] == 1
    assert summary["bytes_sent"] == 150
    assert summary["bytes_received"] == 1350
    assert summary["classifications"] == ["cui"]


def test_sink_writes_json_lines(tmp_path: pathlib.Path):
    sink = tmp_path / "audit" / "egress.jsonl"
    log = EgressLog()
    log.attach_sink(sink)
    log.record(_record(model="alpha"))
    log.record(_record(model="beta"))

    lines = sink.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert [json.loads(line)["model"] for line in lines] == ["alpha", "beta"]


def test_an_unwritable_sink_does_not_break_recording(tmp_path: pathlib.Path):
    """A failed audit write must not abort the transmission it describes."""
    log = EgressLog()
    log.attach_sink(tmp_path / "audit.jsonl")
    with patch("pathlib.Path.open", side_effect=OSError("disk full")):
        log.record(_record())
    assert len(log) == 1


def test_default_log_is_a_process_singleton():
    assert default_log() is default_log()


# ---------------------------------------------------------------------------
# Client integration — the claim that matters
# ---------------------------------------------------------------------------


def _client(log: EgressLog) -> GatewayClient:
    return GatewayClient(
        GATEWAY,
        SECRET_KEY,
        "test-model",
        egress=EgressContext(
            log=log,
            session_id="sess-1",
            classification="cui",
            operator_attested=True,
        ),
    )


def test_a_successful_chat_is_recorded_with_byte_counts():
    log = EgressLog()
    with patch(
        "urllib.request.urlopen", return_value=_FakeResponse(_sse_body(REPLY))
    ):
        chunks = list(_client(log).chat([{"role": "user", "content": PROMPT}]))

    assert chunks == [REPLY]
    entry = log.records()[0]
    assert entry.operation is Operation.CHAT
    assert entry.outcome is Outcome.OK
    assert entry.status_code == 200
    assert entry.request_bytes > 0
    assert entry.response_bytes > 0
    assert entry.classification == "cui"
    assert entry.ato_reference == "ATO-2026-0001"


@pytest.mark.parametrize("canary", [PROMPT, REPLY, SECRET_KEY])
def test_no_content_and_no_credential_reaches_the_audit_trail(canary: str):
    """The central claim, asserted mechanically rather than by review."""
    log = EgressLog()
    with patch(
        "urllib.request.urlopen", return_value=_FakeResponse(_sse_body(REPLY))
    ):
        list(_client(log).chat([{"role": "user", "content": PROMPT}]))

    assert verify_no_content(log.records(), canary)


def test_an_http_error_is_recorded_with_its_status(tmp_path: pathlib.Path):
    log = EgressLog()
    error = urllib.error.HTTPError(
        url="https://gateway.example.test/v1/chat/completions",
        code=401,
        msg="Unauthorized",
        hdrs=None,
        fp=io.BytesIO(b"LiteLLM Virtual Key expected"),
    )
    with patch("urllib.request.urlopen", side_effect=error):
        with pytest.raises(RuntimeError):
            list(_client(log).chat([{"role": "user", "content": PROMPT}]))

    entry = log.records()[0]
    assert entry.outcome is Outcome.HTTP_ERROR
    assert entry.status_code == 401
    assert entry.error_class == "HTTPError"
    assert entry.request_bytes > 0


def test_a_transport_failure_is_recorded_without_a_status():
    log = EgressLog()
    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        with pytest.raises(RuntimeError):
            list(_client(log).chat([{"role": "user", "content": PROMPT}]))

    entry = log.records()[0]
    assert entry.outcome is Outcome.TRANSPORT_ERROR
    assert entry.status_code is None
    assert entry.error_class == "TimeoutError"


def test_abandoning_the_stream_still_records_the_transmission():
    """Bytes that left still left, whether or not anyone read them."""
    log = EgressLog()
    body = "".join(
        f'data: {json.dumps({"choices": [{"delta": {"content": f"tok{n}"}}]})}\n'
        for n in range(50)
    ).encode()

    with patch("urllib.request.urlopen", return_value=_FakeResponse(body)):
        stream = _client(log).chat([{"role": "user", "content": PROMPT}])
        next(stream)
        stream.close()

    entry = log.records()[0]
    assert entry.outcome is Outcome.OK
    assert entry.error_class == "ConsumerAbandoned"
    assert entry.request_bytes > 0


def test_list_models_is_recorded_too():
    log = EgressLog()
    payload = json.dumps({"data": [{"id": "gpt-4o"}, {"id": "llama"}]}).encode()
    with patch("urllib.request.urlopen", return_value=_FakeResponse(payload)):
        models = _client(log).list_models()

    assert models == ("gpt-4o", "llama")
    entry = log.records()[0]
    assert entry.operation is Operation.LIST_MODELS
    assert entry.outcome is Outcome.OK
    assert entry.response_bytes == len(payload)


def test_a_client_without_an_egress_context_records_nothing_and_still_works():
    """Auditing is opt-in at construction; absence must not break the client."""
    log = EgressLog()
    client = GatewayClient(GATEWAY, SECRET_KEY, "m")
    with patch(
        "urllib.request.urlopen", return_value=_FakeResponse(_sse_body(REPLY))
    ):
        assert list(client.chat([{"role": "user", "content": PROMPT}])) == [REPLY]
    assert len(log) == 0
