"""Classification-gated AI client construction.

Per cui-compliance-constraints §2b, the Anthropic Claude API may only
be instantiated when classification is explicitly 'unclassified'. Per
§2f, when Ollama is unavailable and classification is CUI, the tool
must halt — never silently fall back to Claude.

This module is the single canonical place where the classification
gate lives. Routes call ``select_client`` to obtain the appropriate
client; they never instantiate clients themselves.

Accredited remote gateways
--------------------------
The original gate was binary: cloud meant Claude, and Claude meant
unclassified-only. That encoded a true premise — *unaccredited* cloud
cannot receive CUI — as a narrower one: that no remote endpoint ever
can. An organization-accredited gateway (one carrying its own ATO for
CUI or ITAR content) is a third case the binary could not express.

The gate therefore now reads: CUI may be routed remotely only to an
endpoint declared in ``approved_gateways.json`` with a recorded,
unexpired ATO, and only when the operator has affirmatively confirmed
that endpoint is approved for the session's classification, and only
when a credential of the correct shape is configured. Those checks live
in :mod:`app.ai.gateway_registry` and every one of them is a halt.

Two properties are deliberately preserved from the original design:

* **The default is unchanged.** A caller that does not name a gateway
  gets the same client it got before — Ollama for CUI, Claude only for
  unclassified with CUI-safe mode off. Remote routing of controlled
  content is never reached by omission, only by explicit selection.
* **There is no fallback.** A gateway that fails any check raises
  rather than degrading to a local client, so a misconfiguration
  surfaces as an error the operator must resolve instead of as silently
  different behavior.

``Config.is_cui_safe_mode()`` continues to gate the Claude path
specifically. It does not gate the accredited-gateway path, which is
governed by the stronger registry-plus-attestation checks above. This is
an intentional widening of §2b and should be re-reviewed if the registry
checks are ever weakened.
"""

from __future__ import annotations

from app.ai.base import AIClient, CuiViolationError
from app.ai.claude_client import ClaudeClient
from app.ai.gateway_client import (
    DEFAULT_GENERATE_TIMEOUT_SECONDS,
    DEFAULT_MAX_TOKENS,
    GatewayClient,
)
from app.ai.gateway_registry import resolve_gateway
from app.ai.ollama_client import OllamaClient
from app.config import Config


def select_client(
    classification: str,
    *,
    gateway_id: str | None = None,
    operator_attested: bool = False,
    api_key: str | None = None,
    model: str | None = None,
    timeout_seconds: float = DEFAULT_GENERATE_TIMEOUT_SECONDS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> AIClient:
    """Return the appropriate AIClient for the given classification.

    ``classification`` is the per-session classification string. The
    only value that opens the Anthropic path is the literal string
    ``"unclassified"`` (case-sensitive). Anything else — including
    ``"cui"``, ``"sbu"``, ``""``, or any unrecognized value — yields
    the local Ollama client, unless an accredited gateway is explicitly
    selected via ``gateway_id``.

    Raises CuiViolationError per §2b/§2f if the caller passes
    ``"unclassified"`` while ``Config.is_cui_safe_mode()`` returns
    True. This double-gate (classification arg AND config flag) is
    intentional: a buggy caller that hard-codes ``"unclassified"``
    must still be blocked when the operator has not toggled CUI-safe
    mode off.

    When ``gateway_id`` names an entry in the accredited endpoint
    registry, every check in :func:`~app.ai.gateway_registry.resolve_gateway`
    must pass — accreditation covering this classification, an unexpired
    ATO, operator attestation, and a well-formed credential — or the call
    raises. ``model`` is required on that path: the tool will not guess a
    model id for a remote request carrying controlled content.
    """
    if gateway_id is not None:
        gateway = resolve_gateway(
            classification,
            gateway_id,
            operator_attested=operator_attested,
            api_key=api_key,
        )
        if not model:
            raise CuiViolationError(
                f"No model selected for gateway {gateway.id!r}. A remote "
                f"request carrying {classification!r} content must name the "
                f"model explicitly; the tool will not substitute a default."
            )
        return GatewayClient(
            gateway,
            api_key or "",
            model,
            timeout_seconds=timeout_seconds,
            max_tokens=max_tokens,
        )

    if classification == "unclassified":
        if Config.is_cui_safe_mode():
            raise CuiViolationError(
                "select_client refused to construct a cloud-bound "
                "client: classification was 'unclassified' but "
                "Config.is_cui_safe_mode() is True. The Config flag "
                "must be flipped before cloud routing is permitted. "
                "Per cui-compliance-constraints §2b and §2f."
            )
        return ClaudeClient()
    return OllamaClient()
