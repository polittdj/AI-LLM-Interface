"""Tests for the accredited-gateway settings endpoints and credential store.

Two properties are asserted everywhere they could fail, because both are
the kind that pass review by inspection and then leak in production:

* the API key never appears in any response body, and
* an operator's approval assertion never survives a change of gateway
  or of classification.

No HTTP traffic leaves the process. The one endpoint that would open a
socket has its client patched.
"""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

from app.ai.credential_store import (
    CredentialFingerprint,
    InMemoryCredentialStore,
    KeyringCredentialStore,
    default_store,
)

SECRET = "sk-live-do-not-disclose-0123456789"
PLACEHOLDER = "yourapikey"
REGISTERED = "nasa-fast-luna"


@pytest.fixture(autouse=True)
def _clean_store():
    """Credential store is process-wide; isolate every test from the last."""
    default_store().clear_all()
    yield
    default_store().clear_all()


def _select(client: FlaskClient, gateway_id: str = REGISTERED):
    return client.post("/ai-settings", json={"gateway_id": gateway_id})


# ---------------------------------------------------------------------------
# Credential fingerprints
# ---------------------------------------------------------------------------


def test_fingerprint_distinguishes_a_real_key_from_a_placeholder():
    """The exact discrimination an operator needs when a gateway says 401."""
    real = CredentialFingerprint.of("sk-live-abcdef")
    fake = CredentialFingerprint.of(PLACEHOLDER)
    assert real.prefix == "sk-"
    assert fake.prefix == "you"
    assert fake.length == 10
    assert str(fake) == "you… (10 characters)"


def test_fingerprint_never_contains_the_secret():
    fingerprint = CredentialFingerprint.of(SECRET)
    assert SECRET not in str(fingerprint)
    assert SECRET not in repr(fingerprint)


# ---------------------------------------------------------------------------
# InMemoryCredentialStore
# ---------------------------------------------------------------------------


def test_in_memory_store_round_trips_and_scopes_by_session_and_gateway():
    store = InMemoryCredentialStore()
    store.put("s1", "gw-a", SECRET)

    assert store.get("s1", "gw-a") == SECRET
    assert store.get("s2", "gw-a") is None, "credential leaked across sessions"
    assert store.get("s1", "gw-b") is None, "credential leaked across gateways"


def test_in_memory_store_treats_empty_secret_as_deletion():
    store = InMemoryCredentialStore()
    store.put("s1", "gw", SECRET)
    store.put("s1", "gw", "")
    assert store.get("s1", "gw") is None


def test_clear_session_drops_only_that_session():
    store = InMemoryCredentialStore()
    store.put("s1", "gw-a", SECRET)
    store.put("s1", "gw-b", SECRET)
    store.put("s2", "gw-a", SECRET)

    assert store.clear_session("s1") == 2
    assert store.get("s1", "gw-a") is None
    assert store.get("s2", "gw-a") == SECRET


def test_keyring_store_fails_closed_when_the_backend_is_absent(monkeypatch):
    """A credential manager that degrades to plaintext is worse than none."""
    import builtins

    real_import = builtins.__import__

    def _no_keyring(name, *args, **kwargs):
        if name == "keyring":
            raise ImportError("no keyring")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_keyring)

    from app.ai.credential_store import CredentialError

    with pytest.raises(CredentialError) as excinfo:
        KeyringCredentialStore().put("s", "gw", SECRET)
    assert "pip install keyring" in str(excinfo.value)


# ---------------------------------------------------------------------------
# GET /ai-settings
# ---------------------------------------------------------------------------


def test_read_settings_lists_the_registry_with_accreditation_problems(
    client: FlaskClient,
):
    body = client.get("/ai-settings").get_json()
    assert body["classification"] == "cui"
    assert body["selected_gateway_id"] is None
    assert body["credential_present"] is False

    entry = next(g for g in body["gateways"] if g["id"] == REGISTERED)
    assert any("ATO reference" in p for p in entry["advisories"])
    assert entry["key_prefix"] == "sk-"


def test_missing_paperwork_is_advisory_and_does_not_mark_the_entry_unusable(
    client: FlaskClient,
):
    """The regression this file exists to prevent a second time.

    Until 2026-09-22 this surface computed ``usable_for_classification``
    from blocking *plus* advisory problems, so the shipped gateway —
    whose only defects are three unrecorded paperwork fields — was
    reported as unusable for CUI while
    :func:`~app.ai.gateway_registry.resolve_gateway` resolved it without
    complaint. The panel refused on the engine's behalf, and the engine
    had not refused.
    """
    entry = next(
        g
        for g in client.get("/ai-settings").get_json()["gateways"]
        if g["id"] == REGISTERED
    )

    assert entry["problems"] == []
    assert entry["usable_for_classification"] is True
    assert len(entry["advisories"]) == 3
    assert entry["ato_reference"] == "UNVERIFIED"


def test_the_panel_agrees_with_the_router_on_the_shipped_registry(
    client: FlaskClient,
):
    """Pin the two surfaces together so they cannot drift apart again.

    The defect was not a wrong constant; it was two surfaces answering
    the same question from different methods. Asserting the panel's
    verdict in isolation would have passed before the fix as happily as
    after, so this asserts the *agreement* instead.
    """
    from app.ai.gateway_registry import CuiViolationError, resolve_gateway

    entry = next(
        g
        for g in client.get("/ai-settings").get_json()["gateways"]
        if g["id"] == REGISTERED
    )

    try:
        resolve_gateway(
            "cui",
            REGISTERED,
            operator_attested=True,
            api_key=SECRET,
        )
    except CuiViolationError:  # pragma: no cover - the bug, if it returns
        router_would_send = False
    else:
        router_would_send = True

    assert entry["usable_for_classification"] is router_would_send is True


def test_a_classification_the_entry_excludes_still_blocks(client: FlaskClient):
    """Attestation cannot talk an endpoint into a classification it
    never claimed, and the panel must keep saying so."""
    from app.ai.gateway_registry import ApprovedGateway
    from app.routes.ai_settings import _describe

    narrow = ApprovedGateway(
        id="narrow",
        label="Unclassified-only endpoint",
        base_url="https://example.invalid",
        wire_format="openai",
        auth_scheme="bearer",
        key_prefix="sk-",
        authorizes=("unclassified",),
        ato_reference="ATO-1",
        approving_authority="Someone Real",
        accreditation_expires="2099-01-01",
    )

    described = _describe(narrow, "cui")
    assert described["usable_for_classification"] is False
    assert any("not accredited for" in p for p in described["problems"])
    assert described["advisories"] == []


def test_a_lapsed_accreditation_still_blocks():
    """An expiry in the past is registry evidence, not paperwork."""
    from app.ai.gateway_registry import ApprovedGateway
    from app.routes.ai_settings import _describe

    lapsed = ApprovedGateway(
        id="lapsed",
        label="Expired endpoint",
        base_url="https://example.invalid",
        wire_format="openai",
        auth_scheme="bearer",
        key_prefix="sk-",
        authorizes=("cui",),
        ato_reference="ATO-2",
        approving_authority="Someone Real",
        accreditation_expires="2000-01-01",
    )

    described = _describe(lapsed, "cui")
    assert described["usable_for_classification"] is False
    assert any("expired on 2000-01-01" in p for p in described["problems"])


def test_read_settings_never_returns_a_credential(client: FlaskClient):
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET})

    raw = client.get("/ai-settings").get_data(as_text=True)
    assert SECRET not in raw
    assert "sk-live" not in raw

    body = client.get("/ai-settings").get_json()
    assert body["credential_present"] is True
    assert body["credential"] == "sk-… (34 characters)"


# ---------------------------------------------------------------------------
# POST /ai-settings
# ---------------------------------------------------------------------------


def test_a_url_cannot_be_supplied_as_a_gateway(client: FlaskClient):
    """The settings layer selects; it never mints a destination."""
    for candidate in (
        "https://attacker.example.test",
        "proxy.fast.luna.nasa.gov",
        "",
    ):
        response = client.post("/ai-settings", json={"gateway_id": candidate})
        assert response.status_code == 400
        assert response.get_json()["error"] == "unregistered_gateway"


def test_selecting_a_registered_gateway_succeeds(client: FlaskClient):
    body = _select(client).get_json()
    assert body["selected_gateway_id"] == REGISTERED
    assert body["operator_attested"] is False


def test_attestation_requires_a_selected_gateway(client: FlaskClient):
    response = client.post("/ai-settings", json={"operator_attested": True})
    assert response.status_code == 400
    assert response.get_json()["error"] == "no_gateway_selected"


def test_attestation_is_recorded_once_a_gateway_is_selected(client: FlaskClient):
    _select(client)
    body = client.post("/ai-settings", json={"operator_attested": True}).get_json()
    assert body["operator_attested"] is True


def test_changing_gateway_revokes_a_prior_attestation(client: FlaskClient):
    """Confirming endpoint A says nothing about endpoint B."""
    _select(client)
    client.post("/ai-settings", json={"operator_attested": True, "model": "m1"})
    assert client.get("/ai-settings").get_json()["operator_attested"] is True

    # Re-selecting the same gateway is a no-op for attestation.
    _select(client)
    assert client.get("/ai-settings").get_json()["operator_attested"] is True

    # Clearing the selection revokes it.
    body = client.post("/ai-settings", json={"gateway_id": None}).get_json()
    assert body["operator_attested"] is False
    assert body["selected_gateway_id"] is None


def test_a_key_cannot_be_stored_before_a_gateway_is_chosen(client: FlaskClient):
    """A credential must be bound to the endpoint it belongs to."""
    response = client.post("/ai-settings", json={"api_key": SECRET})
    assert response.status_code == 400
    assert response.get_json()["error"] == "no_gateway_selected"


def test_blank_api_key_clears_the_stored_credential(client: FlaskClient):
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET})
    assert client.get("/ai-settings").get_json()["credential_present"] is True

    body = client.post("/ai-settings", json={"api_key": ""}).get_json()
    assert body["credential_present"] is False


def test_partial_updates_leave_other_fields_alone(client: FlaskClient):
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET, "model": "qwen"})
    client.post("/ai-settings", json={"operator_attested": True})

    body = client.get("/ai-settings").get_json()
    assert body["selected_model"] == "qwen"
    assert body["credential_present"] is True
    assert body["operator_attested"] is True


def test_invalid_payloads_are_rejected(client: FlaskClient):
    assert client.post("/ai-settings", json=["not", "an", "object"]).status_code == 400

    _select(client)
    assert (
        client.post("/ai-settings", json={"operator_attested": "yes"}).status_code
        == 400
    )
    assert client.post("/ai-settings", json={"model": "   "}).status_code == 400
    assert client.post("/ai-settings", json={"api_key": 12345}).status_code == 400


def test_forget_drops_credentials_and_revokes_attestation(client: FlaskClient):
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET, "operator_attested": True})

    body = client.post("/ai-settings/forget").get_json()
    assert body["removed"] == 1
    assert body["credential_present"] is False
    assert body["operator_attested"] is False


# ---------------------------------------------------------------------------
# POST /ai-settings/test
# ---------------------------------------------------------------------------


def test_connection_test_runs_the_full_gate_before_any_request(
    client: FlaskClient, monkeypatch
):
    """A test path that skipped accreditation would be the one real hole.

    The refusal is now provoked by a classification the registry entry
    does not claim. It used to rely on the entry's UNVERIFIED paperwork
    refusing, which after the 2026-09-22 ruling it does not — left
    alone this test would have kept passing against a gate it no longer
    exercised. The guarantee is unchanged: nothing reaches the network
    until the gate has passed.
    """
    called = False

    def _tripwire(self):
        nonlocal called
        called = True
        return ()

    monkeypatch.setattr(
        "app.ai.gateway_client.GatewayClient.list_models", _tripwire
    )

    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET, "operator_attested": True})
    with client.session_transaction() as flask_session:
        flask_session["classification"] = "secret"

    response = client.post("/ai-settings/test")
    assert response.status_code == 409
    assert response.get_json()["error"] == "gate_refused"
    assert not called, "the gateway was contacted before the gate passed"


def test_connection_test_reaches_the_catalog_once_the_gate_passes(
    client: FlaskClient, monkeypatch
):
    """The other half, and the point of the 2026-09-22 ruling.

    Attestation plus a well-formed key is now sufficient for the
    shipped entry, whose accreditation paperwork is still UNVERIFIED.
    Without this test the change would be asserted only by the absence
    of a refusal, which is not the same as the model catalog actually
    being fetched.
    """
    called = False

    def _catalog(self):
        nonlocal called
        called = True
        return ("claude-opus-5-itar", "gpt-5.6-sol-itar")

    monkeypatch.setattr(
        "app.ai.gateway_client.GatewayClient.list_models", _catalog
    )

    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET, "operator_attested": True})

    response = client.post("/ai-settings/test")
    assert response.status_code == 200, response.get_json()
    assert called, "the gate passed but the catalog was never fetched"
    assert response.get_json()["models"] == [
        "claude-opus-5-itar",
        "gpt-5.6-sol-itar",
    ]


def test_connection_test_refuses_without_attestation(client: FlaskClient):
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET})
    assert client.post("/ai-settings/test").status_code == 409


def test_connection_test_refuses_with_no_gateway_selected(client: FlaskClient):
    response = client.post("/ai-settings/test")
    assert response.status_code == 409
    assert "No approved gateway was selected" in response.get_json()["message"]


def test_connection_test_reports_models_when_the_gate_passes(
    client: FlaskClient, monkeypatch
):
    from app.ai.gateway_registry import get_gateway

    accredited = get_gateway(REGISTERED)
    assert accredited is not None
    monkeypatch.setattr(
        "app.routes.ai_settings.resolve_gateway", lambda *a, **k: accredited
    )
    monkeypatch.setattr(
        "app.ai.gateway_client.GatewayClient.list_models",
        lambda self: ("gpt-4o", "llama-3.1-70b"),
    )

    _select(client)
    client.post(
        "/ai-settings",
        json={"api_key": SECRET, "operator_attested": True, "model": "gpt-4o"},
    )

    body = client.post("/ai-settings/test").get_json()
    assert body["ok"] is True
    assert body["models"] == ["gpt-4o", "llama-3.1-70b"]
    assert body["credential"] == "sk-… (34 characters)"
    assert SECRET not in str(body)


def test_unreachable_gateway_surfaces_the_reason_and_a_fingerprint(
    client: FlaskClient, monkeypatch
):
    """The 401 case: show the gateway's own words plus what we actually sent."""
    from app.ai.gateway_registry import get_gateway

    accredited = get_gateway(REGISTERED)
    monkeypatch.setattr(
        "app.routes.ai_settings.resolve_gateway", lambda *a, **k: accredited
    )

    def _boom(self):
        raise RuntimeError(
            'Gateway nasa-fast-luna returned HTTP 401 (gateway said: '
            '"LiteLLM Virtual Key expected").'
        )

    monkeypatch.setattr("app.ai.gateway_client.GatewayClient.list_models", _boom)

    _select(client)
    client.post(
        "/ai-settings",
        json={"api_key": PLACEHOLDER, "operator_attested": True, "model": "m"},
    )

    response = client.post("/ai-settings/test")
    assert response.status_code == 502
    body = response.get_json()
    assert body["ok"] is False
    assert "LiteLLM Virtual Key expected" in body["message"]
    assert body["credential"] == "you… (10 characters)"


def test_a_connectivity_test_refusal_records_the_real_attestation(
    client: FlaskClient,
):
    """The second `record_refusal` call site, missed when the first was fixed.

    PR #110 gave :func:`record_refusal` a real ``operator_attested``
    and wired it in :mod:`app.ai.router`. This call site kept taking
    the ``False`` default, so every connectivity-test refusal went on
    recording an un-attested operator whatever was in force.

    It is not a cosmetic field. This is the row an auditor reads beside
    "No API key supplied", and "attested: false" invites the conclusion
    that the attestation gate fired — when the operator had in fact
    attested and the refusal was a missing credential. It is exactly
    the misreading that cost an hour of the 2026-09-22 investigation.

    The unit test on ``record_refusal`` itself passed throughout. Only
    a test through the route could see this, which is the lesson:
    ``HANDOFF.md §8.1o``'s "assert the agreement between surfaces, not
    each verdict in isolation".
    """
    from app.ai.egress_log import Operation, Outcome, default_log

    _select(client)
    assert (
        client.post("/ai-settings", json={"operator_attested": True}).status_code == 200
    )

    before = len(default_log().records(outcome=Outcome.REFUSED))
    # No credential configured, so the connectivity test is refused.
    response = client.post("/ai-settings/test")
    assert response.status_code == 409

    refusals = default_log().records(outcome=Outcome.REFUSED)
    assert len(refusals) == before + 1
    row = refusals[-1]
    assert row.operation is Operation.LIST_MODELS
    assert "No API key supplied" in (row.refusal_reason or "")
    assert row.operator_attested is True, (
        "the refusal recorded an un-attested operator while attestation was "
        "in force — the audit trail lying about its own control"
    )


# ---------------------------------------------------------------------------
# the list of models
# ---------------------------------------------------------------------------


def _lists(monkeypatch: pytest.MonkeyPatch, *models: str) -> None:
    monkeypatch.setattr(
        "app.ai.gateway_client.GatewayClient.list_models", lambda self: models
    )


def test_the_list_is_kept_for_the_picker_without_what_is_not_for_chat(
    client: FlaskClient, monkeypatch
):
    everything = ("fam-2", "fam-1", "fam-1-flash-image", "text-embedding-9")
    _lists(monkeypatch, *everything)
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET, "operator_attested": True})
    assert client.get("/ai-settings").get_json()["models"] == []

    tested = client.post("/ai-settings/test").get_json()
    assert tested["models"] == list(everything)
    assert tested["chat_models"] == ["fam-2", "fam-1"]
    assert client.get("/ai-settings").get_json()["models"] == ["fam-2", "fam-1"]


@pytest.mark.parametrize("how", ["another key", "forget"])
def test_the_list_goes_with_the_key_it_was_got_with(
    client: FlaskClient, monkeypatch, how: str
):
    _lists(monkeypatch, "fam-1")
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET, "operator_attested": True})
    client.post("/ai-settings/test")
    if how == "forget":
        client.post("/ai-settings/forget")
    else:
        client.post("/ai-settings", json={"api_key": SECRET + "2"})
    assert client.get("/ai-settings").get_json()["models"] == []


def test_another_session_does_not_see_the_list(client: FlaskClient, app, monkeypatch):
    _lists(monkeypatch, "fam-1")
    _select(client)
    client.post("/ai-settings", json={"api_key": SECRET, "operator_attested": True})
    client.post("/ai-settings/test")
    with app.test_client() as other:
        _select(other)
        assert other.get("/ai-settings").get_json()["models"] == []
