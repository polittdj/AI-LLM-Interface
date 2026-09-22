"""The failure mode the uncapped prompt budget introduced.

Attachment and transcript budgets were uncapped by operator ruling on
2026-09-22 (``app.chat.conversation.DEFAULT_ATTACHMENT_BUDGET_CHARS``).
That was the right call for a forensic tool — a silently trimmed
spreadsheet is worse than a loud failure — but it is a trade, and this
file holds the other half of it.

Before the ruling an over-long prompt was *declared*: the text said what
had been cut. After it, an over-long prompt is *refused by the
endpoint*, and the analyst sees a bare ``HTTP 400``. Nothing on that
screen connects "HTTP 400" to "your nine pricing workbooks were too
big", and an analyst who cannot make that connection will go and debug
their network, or their API key, or conclude the tool is broken.

So the error names its own cause. These tests pin that it keeps doing
so — including for the awkward case, which is that the OpenAI wire
format does not use 413 for this and answers 400 with the reason in
prose.
"""

from __future__ import annotations

import io
import urllib.error

import pytest

from app.ai.gateway_client import GatewayClient
from app.ai.gateway_registry import ApprovedGateway

GATEWAY = ApprovedGateway(
    id="test-gateway",
    label="Test endpoint",
    base_url="https://example.invalid",
    wire_format="openai",
    auth_scheme="bearer",
    key_prefix="sk-",
    authorizes=("unclassified",),
    ato_reference="ATO-1",
    approving_authority="Someone Real",
    accreditation_expires="2099-01-01",
)


def _client() -> GatewayClient:
    return GatewayClient(GATEWAY, "sk-live-abcdef123456", "some-model")


def _http_error(code: int, body: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="https://example.invalid/v1/chat/completions",
        code=code,
        msg="error",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


# ---------------------------------------------------------------------------
# classification
# ---------------------------------------------------------------------------


def test_413_is_oversize_without_reading_the_body():
    """The unambiguous case. No prose to match, and none needed."""
    assert GatewayClient._looks_oversized(413, "") is True


@pytest.mark.parametrize(
    "body",
    [
        "This model's maximum context length is 128000 tokens",
        "error: context_length_exceeded",
        "Please reduce the length of the messages.",
        "Request entity too large",
        "prompt is too long for this model",
        "you have exceeded the token limit",
    ],
)
def test_a_400_saying_so_in_prose_is_oversize(body: str):
    """The case that actually happens.

    OpenAI-wire endpoints answer 400, not 413, and put the reason in the
    body. Several phrasings are matched because the wording belongs to
    the endpoint and is not standardised — a false positive costs one
    extra sentence of advice, a false negative costs the analyst the
    only clue they had.
    """
    assert GatewayClient._looks_oversized(400, body) is True


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (401, "invalid api key"),
        (403, "forbidden"),
        (500, "internal error"),
        (400, "model 'nonesuch' does not exist"),
        (400, ""),
    ],
)
def test_other_failures_are_not_reported_as_oversize(status: int, body: str):
    """A wrong key must not be diagnosed as a big spreadsheet.

    This is the assertion that keeps the advice worth reading. A
    classifier that says "too large" on every 4xx is a classifier the
    analyst learns to skip.
    """
    assert GatewayClient._looks_oversized(status, body) is False


# ---------------------------------------------------------------------------
# the message itself
# ---------------------------------------------------------------------------


def test_the_oversize_message_names_the_cause_and_the_remedy():
    error = _http_error(400, "maximum context length is 128000 tokens")

    described = _client()._describe_http_error(error, request_bytes=2_500_000)

    assert "OVERSIZED REQUEST" in described
    assert "2,500,000 bytes" in described
    assert "2,441 KB" in described
    assert "uncapped" in described
    assert "Detach some files" in described
    assert "DEFAULT_ATTACHMENT_BUDGET_CHARS" in described


def test_an_ordinary_error_gains_no_oversize_advice():
    error = _http_error(401, "invalid api key")

    described = _client()._describe_http_error(error, request_bytes=2_500_000)

    assert "OVERSIZED" not in described
    assert "HTTP 401" in described
    assert "invalid api key" in described


def test_the_message_still_never_discloses_the_key():
    """The pre-existing guarantee, re-asserted on the new path.

    A diagnostic that grew a new branch is a diagnostic that could leak
    on that branch. The fingerprint is prefix and length only.
    """
    error = _http_error(413, "too large")

    described = _client()._describe_http_error(error, request_bytes=9_000_000)

    assert "sk-live-abcdef123456" not in described
    assert "sk-" in described


def test_size_is_omitted_rather_than_guessed_when_unknown():
    """``list_models`` has no payload to measure, and must not invent one."""
    error = _http_error(413, "too large")

    described = _client()._describe_http_error(error)

    assert "OVERSIZED REQUEST" in described
    assert "bytes were sent" not in described
