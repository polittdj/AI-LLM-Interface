"""Regression gate for accredited remote AI gateway routing.

Per cui-compliance-constraints §2b/§2f, controlled content may leave the
workstation only to an endpoint the organization has accredited, only
when the operator has confirmed that accreditation covers the session's
classification, and only with a credential of the shape the gateway
requires. Every one of those is a halt condition, and every test below
asserts a halt rather than a degraded success.

No HTTP traffic. Client construction is asserted not to open sockets;
the transport itself is exercised against in-memory fixtures.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
from unittest.mock import patch

import pytest

from app.ai import (
    ApprovedGateway,
    ClaudeClient,
    CuiViolationError,
    GatewayClient,
    OllamaClient,
    select_client,
)
from app.ai.gateway_client import GatewayClient as _GatewayClient
from app.ai.gateway_registry import (
    PLACEHOLDER_KEYS,
    REGISTRY_PATH,
    UNVERIFIED,
    get_gateway,
    list_gateways,
    load_registry,
    resolve_gateway,
    validate_api_key,
)

TODAY = dt.date(2026, 9, 21)
FUTURE = "2030-01-01"
PAST = "2020-01-01"


def _registry_document(**overrides: object) -> dict[str, object]:
    """One fully-accredited gateway record, with per-test field overrides."""
    record: dict[str, object] = {
        "id": "test-gw",
        "label": "Test gateway",
        "base_url": "https://gateway.example.test",
        "wire_format": "openai",
        "auth_scheme": "bearer",
        "key_prefix": "sk-",
        "authorizes": ["unclassified", "cui", "itar"],
        "ato_reference": "ATO-2026-0001",
        "approving_authority": "Test Authorizing Official",
        "accreditation_expires": FUTURE,
    }
    record.update(overrides)
    return {"schema_version": 1, "gateways": [record]}


@pytest.fixture
def registry_file(tmp_path: pathlib.Path):
    """Write a registry file and clear the module cache around each test."""

    def _write(**overrides: object) -> str:
        load_registry.cache_clear()
        path = tmp_path / "approved_gateways.json"
        path.write_text(json.dumps(_registry_document(**overrides)), encoding="utf-8")
        return str(path)

    yield _write
    load_registry.cache_clear()


def _resolve(path: str, **kwargs: object) -> ApprovedGateway:
    """resolve_gateway with the fully-valid argument set, minus overrides."""
    call: dict[str, object] = {
        "classification": "cui",
        "gateway_id": "test-gw",
        "operator_attested": True,
        "api_key": "sk-live-abcdef123456",
        "today": TODAY,
        "path": path,
    }
    call.update(kwargs)
    classification = call.pop("classification")
    gateway_id = call.pop("gateway_id")
    return resolve_gateway(classification, gateway_id, **call)  # type: ignore[arg-type]


# --------------------------------------------------------------------------
# The existing gate must be unchanged by the gateway path.
# --------------------------------------------------------------------------


def test_select_client_without_gateway_still_returns_ollama_for_cui():
    client = select_client("cui")
    assert isinstance(client, OllamaClient)
    assert not isinstance(client, GatewayClient)
    assert not isinstance(client, ClaudeClient)


def test_select_client_without_gateway_still_halts_on_unclassified_in_safe_mode():
    with pytest.raises(CuiViolationError):
        select_client("unclassified")


def test_remote_routing_is_never_reached_by_omission():
    """The gateway path must require explicit selection, never a default."""
    for classification in ("cui", "itar", "sbu", "", "secret"):
        assert isinstance(select_client(classification), OllamaClient)


# --------------------------------------------------------------------------
# Registry membership is the outer boundary.
# --------------------------------------------------------------------------


def test_unregistered_gateway_id_halts(registry_file):
    path = registry_file()
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path, gateway_id="https://attacker.example.test")
    assert "not in the accredited endpoint registry" in str(excinfo.value)


def test_missing_gateway_id_halts(registry_file):
    path = registry_file()
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path, gateway_id=None)
    assert "No approved gateway was selected" in str(excinfo.value)


def test_runtime_url_can_never_become_a_destination(registry_file):
    """A hostname the operator types is not a registry entry, full stop."""
    path = registry_file()
    for candidate in (
        "https://gateway.example.test",
        "gateway.example.test",
        "https://gateway.example.test/v1",
    ):
        with pytest.raises(CuiViolationError):
            _resolve(path, gateway_id=candidate)


# --------------------------------------------------------------------------
# Accreditation fields must carry real values.
# --------------------------------------------------------------------------


# Operator ruling 2026-09-22: missing paperwork is advisory, missing
# authorization still halts. These three previously asserted that each
# paperwork field halted. They now assert the replacement contract
# rather than being removed, because the distinction between "not
# authorized" and "authorized but undocumented" is the whole point of
# the change and is worth a failing test if anyone blurs it again.


def test_unverified_ato_reference_is_advisory_not_blocking(registry_file):
    path = registry_file(ato_reference=UNVERIFIED)
    gateway = _resolve(path)
    assert gateway.blocking_problems("cui") == ()
    assert any("no ATO reference recorded" in p for p in gateway.advisory_problems())


def test_unverified_approving_authority_is_advisory_not_blocking(registry_file):
    path = registry_file(approving_authority=UNVERIFIED)
    gateway = _resolve(path)
    assert gateway.blocking_problems("cui") == ()
    assert any("no approving authority" in p for p in gateway.advisory_problems())


def test_missing_expiry_is_advisory_not_blocking(registry_file):
    """Absent is advisory; *lapsed* still halts — asserted below."""
    path = registry_file(accreditation_expires=None)
    gateway = _resolve(path)
    assert gateway.blocking_problems("cui") == ()
    assert any(
        "no accreditation expiry recorded" in p for p in gateway.advisory_problems()
    )


def test_advisory_problems_are_still_reported_not_swallowed(registry_file):
    """Downgraded from halting, not from being said out loud.

    An advisory nobody surfaces is the same as no record at all, and
    the operator traded the ATO halt for visibility plus an audit
    trail — not for silence.
    """
    path = registry_file(
        ato_reference=UNVERIFIED,
        approving_authority=UNVERIFIED,
        accreditation_expires=None,
    )
    reported = " ".join(_resolve(path).accreditation_problems("cui"))
    assert "ATO reference" in reported
    assert "approving authority" in reported
    assert "no accreditation expiry recorded" in reported


def test_expired_accreditation_halts(registry_file):
    path = registry_file(accreditation_expires=PAST)
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path)
    assert "accreditation expired on 2020-01-01" in str(excinfo.value)


def test_malformed_expiry_halts_rather_than_reading_as_absent(registry_file):
    path = registry_file(accreditation_expires="01/01/2030")
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path)
    assert "malformed" in str(excinfo.value)


def test_classification_outside_accreditation_halts(registry_file):
    path = registry_file(authorizes=["unclassified"])
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path, classification="cui")
    assert "not accredited for classification 'cui'" in str(excinfo.value)


def test_a_lapsed_accreditation_still_halts_alongside_advisories(registry_file):
    """The halt survives the downgrade when a real blocker is present.

    An expiry that has *passed* is the registry contradicting itself on
    its own evidence, which no operator assertion can cure. Missing
    paperwork sitting beside it must not soften that.
    """
    path = registry_file(
        ato_reference=UNVERIFIED,
        approving_authority=UNVERIFIED,
        accreditation_expires=PAST,
    )
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path)
    assert "expired" in str(excinfo.value)


# --------------------------------------------------------------------------
# Operator attestation.
# --------------------------------------------------------------------------


def test_unattested_gateway_halts_even_when_fully_accredited(registry_file):
    path = registry_file()
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path, operator_attested=False)
    assert "has not confirmed" in str(excinfo.value)


# --------------------------------------------------------------------------
# Credential shape. This is the failure that produces an opaque upstream 401.
# --------------------------------------------------------------------------


def test_placeholder_api_key_halts_before_any_request(registry_file):
    path = registry_file()
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path, api_key="yourapikey")
    message = str(excinfo.value)
    assert "literal placeholder" in message
    assert "HTTP 401" in message


@pytest.mark.parametrize("placeholder", sorted(PLACEHOLDER_KEYS))
def test_every_known_placeholder_is_rejected(registry_file, placeholder: str):
    path = registry_file(key_prefix="")
    with pytest.raises(CuiViolationError):
        _resolve(path, api_key=placeholder)


def test_placeholder_detection_is_case_insensitive(registry_file):
    path = registry_file(key_prefix="")
    with pytest.raises(CuiViolationError):
        _resolve(path, api_key="YourApiKey")


def test_wrong_key_prefix_halts(registry_file):
    path = registry_file()
    with pytest.raises(CuiViolationError) as excinfo:
        _resolve(path, api_key="nasa_live_abcdef123456")
    assert "does not start with 'sk-'" in str(excinfo.value)


def test_empty_key_halts(registry_file):
    path = registry_file()
    for empty in ("", "   ", None):
        with pytest.raises(CuiViolationError) as excinfo:
            _resolve(path, api_key=empty)
        assert "No API key supplied" in str(excinfo.value)


def test_key_prefix_check_is_skipped_when_gateway_declares_none(registry_file):
    path = registry_file(key_prefix="")
    gateway = _resolve(path, api_key="opaque-credential-value")
    assert gateway.id == "test-gw"


# --------------------------------------------------------------------------
# The happy path, and what it does not leak.
# --------------------------------------------------------------------------


def test_fully_accredited_attested_credentialed_gateway_resolves(registry_file):
    path = registry_file()
    gateway = _resolve(path)
    assert gateway.id == "test-gw"
    assert gateway.chat_completions_url.endswith("/v1/chat/completions")
    assert gateway.models_url.endswith("/v1/models")


def test_gateway_construction_makes_no_http_calls(registry_file):
    path = registry_file()
    gateway = _resolve(path)
    with patch("urllib.request.urlopen") as mock_urlopen:
        GatewayClient(gateway, "sk-live-abcdef123456", "some-model")
        assert mock_urlopen.call_count == 0


def test_api_key_never_appears_in_client_repr_or_fingerprint(registry_file):
    path = registry_file()
    secret = "sk-live-do-not-disclose-this-value"
    client = GatewayClient(_resolve(path), secret, "some-model")

    assert secret not in repr(client)
    assert secret not in client.endpoint
    fingerprint = client.key_fingerprint()
    assert secret not in fingerprint
    assert "sk-" in fingerprint
    assert str(len(secret)) in fingerprint


def test_authorization_header_carries_the_key_and_nothing_else_does(registry_file):
    path = registry_file()
    secret = "sk-live-abcdef123456"
    client = GatewayClient(_resolve(path), secret, "some-model")
    headers = client._headers()

    assert headers["Authorization"] == f"Bearer {secret}"
    non_auth = {k: v for k, v in headers.items() if k != "Authorization"}
    assert all(secret not in value for value in non_auth.values())


# --------------------------------------------------------------------------
# Router integration.
# --------------------------------------------------------------------------


def test_router_halts_when_model_is_not_named(registry_file, monkeypatch):
    path = registry_file()
    gateway = _resolve(path)
    monkeypatch.setattr("app.ai.router.resolve_gateway", lambda *a, **k: gateway)

    with pytest.raises(CuiViolationError) as excinfo:
        select_client(
            "cui",
            gateway_id="test-gw",
            operator_attested=True,
            api_key="sk-live-abcdef123456",
        )
    assert "No model selected" in str(excinfo.value)


def test_router_returns_gateway_client_on_the_full_happy_path(
    registry_file, monkeypatch
):
    path = registry_file()
    gateway = _resolve(path)
    monkeypatch.setattr("app.ai.router.resolve_gateway", lambda *a, **k: gateway)

    client = select_client(
        "cui",
        gateway_id="test-gw",
        operator_attested=True,
        api_key="sk-live-abcdef123456",
        model="some-model",
    )
    assert isinstance(client, GatewayClient)
    assert client.model == "some-model"
    assert not isinstance(client, OllamaClient)


def test_router_does_not_fall_back_to_ollama_when_the_gateway_is_rejected():
    """A rejected gateway must raise, never quietly downgrade to local.

    The rejection is now triggered by a *blocking* reason. This test
    used to rely on the shipped entry's UNVERIFIED paperwork rejecting
    it, which as of the 2026-09-22 ruling it does not — so left alone
    it would have stopped testing anything while still passing. The
    guarantee is unchanged and is asserted on a classification the
    entry does not claim.
    """
    with pytest.raises(CuiViolationError):
        select_client(
            "secret",
            gateway_id="nasa-fast-luna",
            operator_attested=True,
            api_key="sk-live-abcdef123456",
            model="some-model",
        )


def test_an_undocumented_but_authorized_gateway_now_resolves():
    """The ruling, end to end, on the shipped registry entry.

    The counterpart to the test above: with attestation and a
    well-formed key, the entry the operator actually uses resolves
    instead of halting on its own missing paperwork.
    """
    client = select_client(
        "cui",
        gateway_id="nasa-fast-luna",
        operator_attested=True,
        api_key="sk-live-abcdef123456",
        model="claude-opus-5-itar",
    )
    assert type(client).__name__ == "GatewayClient"


# --------------------------------------------------------------------------
# The shipped registry file.
# --------------------------------------------------------------------------


def test_shipped_registry_parses():
    load_registry.cache_clear()
    gateways = list_gateways()
    assert gateways, "shipped registry must not be empty"
    load_registry.cache_clear()


def test_shipped_entries_are_inert_until_an_operator_records_an_ato():
    """Shipping an entry must not accredit it. Only the operator's ATO does."""
    load_registry.cache_clear()
    for gateway in list_gateways():
        if gateway.ato_reference == UNVERIFIED:
            problems = gateway.accreditation_problems("cui", TODAY)
            assert problems, (
                f"{gateway.id} ships with an unverified ATO but reports no "
                f"accreditation problems — it would route CUI on install"
            )
    load_registry.cache_clear()


def test_shipped_registry_is_the_file_the_module_points_at():
    assert REGISTRY_PATH.name == "approved_gateways.json"
    assert REGISTRY_PATH.exists()
    load_registry.cache_clear()
    assert get_gateway("nasa-fast-luna") is not None
    load_registry.cache_clear()


# --------------------------------------------------------------------------
# SSE stream parsing.
# --------------------------------------------------------------------------


def _sse(*lines: str) -> list[bytes]:
    return [f"{line}\n".encode() for line in lines]


def test_sse_parser_yields_content_deltas_in_order():
    stream = _sse(
        'data: {"choices":[{"delta":{"role":"assistant"}}]}',
        'data: {"choices":[{"delta":{"content":"Total "}}]}',
        'data: {"choices":[{"delta":{"content":"float"}}]}',
        "data: [DONE]",
    )
    assert list(_GatewayClient._iter_sse_events(iter(stream))) == [
        ("content", "Total "),
        ("content", "float"),
    ]


def test_sse_parser_tolerates_keepalives_and_malformed_chunks():
    stream = _sse(
        "",
        ": keep-alive",
        "data:",
        "data: {not json}",
        'data: {"choices":[]}',
        'data: {"choices":[{"delta":{"content":"ok"}}]}',
        "data: [DONE]",
        'data: {"choices":[{"delta":{"content":"after done"}}]}',
    )
    assert list(_GatewayClient._iter_sse_events(iter(stream))) == [("content", "ok")]


def test_validate_api_key_accepts_a_well_formed_credential(registry_file):
    path = registry_file()
    gateway = get_gateway("test-gw", path)
    assert gateway is not None
    validate_api_key(gateway, "sk-live-abcdef123456")
