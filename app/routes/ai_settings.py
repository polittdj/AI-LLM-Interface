"""Accredited-gateway settings endpoints.

Backs the AI Settings surface: choose an endpoint from the accredited
registry, name a model, record the operator's approval assertion, and
supply a credential. It is the *selection* half of the two-layer design
in :mod:`app.ai.gateway_registry` — it can never mint a new destination,
only choose among those the registry already declares.

Three behaviours are load-bearing:

* **The key is never returned.** Every read reports a fingerprint
  (prefix and length) instead. That is enough to tell ``sk-…`` from a
  pasted ``you…`` placeholder, and useless to anyone who intercepts the
  response.
* **Attestation resets when the selection changes.** An operator who
  confirmed gateway A is approved for CUI has confirmed nothing about
  gateway B, and nothing about a different classification. Carrying the
  flag across either change would convert a deliberate assertion into
  an inherited one.
* **Accreditation problems are reported, not hidden.** A registry entry
  missing its ATO still appears, annotated with exactly which field is
  missing, because an operator needs to see that the endpoint exists and
  what it is waiting on.

Per ``cui-compliance-constraints §2d`` this module logs nothing.
"""

from __future__ import annotations

import uuid

from flask import Blueprint, jsonify, request, session
from flask.wrappers import Response

from app.ai.base import CuiViolationError
from app.ai.credential_store import CredentialStore, default_store
from app.ai.egress_log import (
    EgressContext,
    Operation,
    default_log,
    record_refusal,
)
from app.ai.gateway_client import GatewayClient
from app.ai.gateway_registry import (
    ApprovedGateway,
    get_gateway,
    list_gateways,
    resolve_gateway,
)

ai_settings_bp = Blueprint("ai_settings", __name__)

SESSION_ID_KEY = "gateway_session_id"
GATEWAY_ID_KEY = "gateway_id"
GATEWAY_MODEL_KEY = "gateway_model"
GATEWAY_ATTESTED_KEY = "gateway_attested"


NOT_FOR_CHAT = ("embed", "image")
"""Words in the names of models that do not answer questions. A gateway lists
all it has, and says of none what it is for."""

_models: dict[tuple[str, str], tuple[str, ...]] = {}
"""What each gateway listed, by session and gateway, for as long as this
process runs. The names are the organization's: they are not written down."""


def _chat_models(models: tuple[str, ...]) -> list[str]:
    return [m for m in models if not any(word in m.lower() for word in NOT_FOR_CHAT)]


def _credential_store() -> CredentialStore:
    """Indirection so tests can substitute a store without patching Flask."""
    return default_store()


def _session_id() -> str:
    """Stable per-session id used to scope credentials.

    Generated server-side and kept in the Flask session. The session
    cookie is signed but readable, so this id is deliberately an opaque
    lookup handle and never the credential itself.
    """
    existing = session.get(SESSION_ID_KEY)
    if not existing:
        existing = uuid.uuid4().hex
        session[SESSION_ID_KEY] = existing
    return existing


def _classification() -> str:
    return session.get("classification", "cui")


def _describe(gateway: ApprovedGateway, classification: str) -> dict[str, object]:
    """Render one registry entry for the settings UI.

    ``problems`` carries only the *blocking* reasons an entry cannot
    receive this classification — the registry's own evidence, which no
    operator assertion can override. An empty list means the declared
    accreditation covers this classification and has not lapsed; it does
    not mean the tool has verified that accreditation, which it cannot
    do.

    ``advisories`` carries the missing paperwork. Recording it improves
    the audit position and does **not** gate the endpoint.

    **Why these are two fields and not one — corrected 2026-09-22.**
    This function used to compute both ``problems`` and
    ``usable_for_classification`` from
    :meth:`~app.ai.gateway_registry.ApprovedGateway.accreditation_problems`,
    which is blocking *plus* advisory. The operator ruling of the same
    day made the paperwork advisory in
    :func:`~app.ai.gateway_registry.resolve_gateway`, but this surface
    was left behind. The result was a settings panel that labelled the
    only shipped gateway "not usable for cui" and printed "this endpoint
    cannot receive cui content", about an endpoint the router would
    resolve without complaint the moment the operator ticked the
    attestation box.

    A refusal the engine does not actually make is worse than no
    warning, because it is the operator-facing surface that teaches an
    analyst which warnings to believe. This field now mirrors what
    :func:`resolve_gateway` decides on registry evidence alone.
    Attestation and credential state are the operator's own actions and
    are already reported separately as ``operator_attested`` and
    ``credential_present``.
    """
    blocking = gateway.blocking_problems(classification)
    advisories = gateway.advisory_problems()
    return {
        "id": gateway.id,
        "label": gateway.label,
        "base_url": gateway.base_url,
        "wire_format": gateway.wire_format,
        "key_prefix": gateway.key_prefix,
        "authorizes": list(gateway.authorizes),
        "ato_reference": gateway.ato_reference,
        "approving_authority": gateway.approving_authority,
        "accreditation_expires": gateway.accreditation_expires,
        "usable_for_classification": not blocking,
        "problems": list(blocking),
        "advisories": list(advisories),
    }


def _state() -> dict[str, object]:
    """Current settings, with no secret in it anywhere."""
    classification = _classification()
    gateway_id = session.get(GATEWAY_ID_KEY)
    fingerprint = None
    models: list[str] = []

    if gateway_id:
        stored = _credential_store().fingerprint(_session_id(), gateway_id)
        fingerprint = str(stored) if stored else None
        models = _chat_models(_models.get((_session_id(), gateway_id), ()))

    return {
        "classification": classification,
        "selected_gateway_id": gateway_id,
        "selected_model": session.get(GATEWAY_MODEL_KEY),
        "models": models,
        "operator_attested": bool(session.get(GATEWAY_ATTESTED_KEY, False)),
        "credential": fingerprint,
        "credential_present": fingerprint is not None,
        "gateways": [_describe(g, classification) for g in list_gateways()],
    }


@ai_settings_bp.get("/ai-settings")
def read_settings() -> tuple[Response, int]:
    return jsonify(_state()), 200


@ai_settings_bp.post("/ai-settings")
def write_settings() -> tuple[Response, int]:
    """Update the selection, model, attestation, or credential.

    Accepts a partial object: absent fields are left unchanged, so the
    UI can save one field without resubmitting a credential it does not
    have (and must never have) in hand.
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return (
            jsonify({"error": "invalid_body", "message": "JSON object required."}),
            400,
        )

    store = _credential_store()
    session_id = _session_id()
    previous_gateway = session.get(GATEWAY_ID_KEY)

    if "gateway_id" in body:
        gateway_id = body["gateway_id"]
        if gateway_id is None:
            session.pop(GATEWAY_ID_KEY, None)
            session[GATEWAY_ATTESTED_KEY] = False
        else:
            if not isinstance(gateway_id, str) or get_gateway(gateway_id) is None:
                return (
                    jsonify(
                        {
                            "error": "unregistered_gateway",
                            "message": (
                                f"{gateway_id!r} is not in the accredited "
                                f"endpoint registry. Only registry entries "
                                f"may be selected; a URL cannot be supplied "
                                f"here."
                            ),
                        }
                    ),
                    400,
                )
            session[GATEWAY_ID_KEY] = gateway_id
            if gateway_id != previous_gateway:
                # A confirmation given for one endpoint says nothing
                # about another. Make the operator assert it again.
                session[GATEWAY_ATTESTED_KEY] = False
                session.pop(GATEWAY_MODEL_KEY, None)

    if "model" in body:
        model = body["model"]
        if model is None:
            session.pop(GATEWAY_MODEL_KEY, None)
        elif isinstance(model, str) and model.strip():
            session[GATEWAY_MODEL_KEY] = model.strip()
        else:
            return (
                jsonify(
                    {
                        "error": "invalid_model",
                        "message": "model must be a non-empty string or null.",
                    }
                ),
                400,
            )

    if "operator_attested" in body:
        attested = body["operator_attested"]
        if not isinstance(attested, bool):
            return (
                jsonify(
                    {
                        "error": "invalid_attestation",
                        "message": "operator_attested must be a boolean.",
                    }
                ),
                400,
            )
        if attested and not session.get(GATEWAY_ID_KEY):
            return (
                jsonify(
                    {
                        "error": "no_gateway_selected",
                        "message": (
                            "Select a gateway before confirming it is "
                            "approved. An assertion with no subject records "
                            "nothing."
                        ),
                    }
                ),
                400,
            )
        session[GATEWAY_ATTESTED_KEY] = attested

    if "api_key" in body:
        api_key = body["api_key"]
        target = session.get(GATEWAY_ID_KEY)
        if not target:
            return (
                jsonify(
                    {
                        "error": "no_gateway_selected",
                        "message": (
                            "Select a gateway before supplying a key, so the "
                            "credential is bound to the endpoint it belongs "
                            "to."
                        ),
                    }
                ),
                400,
            )
        # Another key can be entitled to other models.
        _models.pop((session_id, target), None)
        if api_key is None or api_key == "":
            store.delete(session_id, target)
        elif isinstance(api_key, str):
            store.put(session_id, target, api_key.strip())
        else:
            return (
                jsonify(
                    {
                        "error": "invalid_api_key",
                        "message": "api_key must be a string or null.",
                    }
                ),
                400,
            )

    return jsonify(_state()), 200


@ai_settings_bp.post("/ai-settings/test")
def test_connection() -> tuple[Response, int]:
    """Run the full gate, then probe the gateway and list its models.

    The gate runs first and in full. A connectivity test that bypassed
    accreditation would be the one code path where an unaccredited
    endpoint receives a request carrying a real credential, which is
    exactly the hole the registry exists to close.
    """
    classification = _classification()
    gateway_id = session.get(GATEWAY_ID_KEY)
    api_key = (
        _credential_store().get(_session_id(), gateway_id) if gateway_id else None
    )

    try:
        gateway = resolve_gateway(
            classification,
            gateway_id,
            operator_attested=bool(session.get(GATEWAY_ATTESTED_KEY, False)),
            api_key=api_key,
        )
    except CuiViolationError as exc:
        # A connectivity test is a refusal worth recording like any
        # other: it is an attempt to reach the endpoint, and the trail
        # that replaced the registry's ATO halt has to show attempts
        # that were stopped as well as those that went through.
        record_refusal(
            default_log(),
            gateway_id=gateway_id or "",
            classification=classification,
            session_id=_session_id(),
            reason=str(exc),
            operation=Operation.LIST_MODELS,
            # **The second call site, missed when the first was fixed.**
            # PR #110 gave record_refusal a real operator_attested and
            # wired it in app.ai.router, then left this one taking the
            # False default — so every connectivity-test refusal went on
            # recording an un-attested operator whatever was in force.
            # It is the row an auditor reads beside "No API key
            # supplied", and reading it as "the attestation gate fired"
            # is the wrong conclusion twice over.
            operator_attested=bool(session.get(GATEWAY_ATTESTED_KEY, False)),
        )
        return jsonify({"ok": False, "error": "gate_refused", "message": str(exc)}), 409

    client = GatewayClient(
        gateway,
        api_key or "",
        session.get(GATEWAY_MODEL_KEY) or "",
        egress=EgressContext(
            log=default_log(),
            session_id=_session_id(),
            classification=classification,
            operator_attested=bool(session.get(GATEWAY_ATTESTED_KEY, False)),
        ),
    )

    try:
        models = client.list_models()
    except RuntimeError as exc:
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "gateway_unreachable",
                    "message": str(exc),
                    "credential": client.key_fingerprint(),
                }
            ),
            502,
        )

    _models[(_session_id(), gateway.id)] = tuple(models)
    return (
        jsonify(
            {
                "ok": True,
                "gateway_id": gateway.id,
                "base_url": gateway.base_url,
                "models": list(models),
                "chat_models": _chat_models(models),
                "credential": client.key_fingerprint(),
            }
        ),
        200,
    )


@ai_settings_bp.post("/ai-settings/forget")
def forget_credentials() -> tuple[Response, int]:
    """Drop every credential held for this session.

    Per ``cui-compliance-constraints §2c`` a credential should not
    outlive the work it was entered for. This is the explicit control
    for that, separate from process restart.
    """
    store = _credential_store()
    removed = (
        store.clear_session(_session_id())
        if hasattr(store, "clear_session")
        else 0
    )
    for known in [key for key in list(_models) if key[0] == _session_id()]:
        _models.pop(known, None)
    session[GATEWAY_ATTESTED_KEY] = False
    return jsonify({"removed": removed, **_state()}), 200
