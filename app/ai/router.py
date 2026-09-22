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

More than one thing can be classified
-------------------------------------
``select_client`` takes *one* classification, and for most of this
tool's life there was only one to take: the browser session's. Project
workspaces broke that. A workspace carries its own classification, and
a conversation that draws on one is sending that workspace's text — so
a gate told only the session's answer authorizes the wrong material.
The concrete failure: session ``unclassified`` plus a gateway
accredited for ``unclassified`` plus a workspace marked ``cui`` equals
CUI transmitted under an unclassified authorization, which is the
§2a export this codebase exists to prevent.

:func:`effective_classification` is the fix, and it belongs here rather
than at a call site because a rule applied in one route and forgotten
in the next is not a gate. It resolves every classification bearing on
a request to the most restrictive of them. Callers pass everything they
are about to send and gate on the result.
"""

from __future__ import annotations

from app.ai.base import AIClient, CuiViolationError
from app.ai.claude_client import ClaudeClient
from app.ai.egress_log import EgressContext, record_refusal
from app.ai.gateway_client import (
    DEFAULT_GENERATE_TIMEOUT_SECONDS,
    DEFAULT_MAX_TOKENS,
    GatewayClient,
)
from app.ai.gateway_registry import resolve_gateway
from app.ai.ollama_client import OllamaClient
from app.config import Config

CLASSIFICATION_ORDER: tuple[str, ...] = ("unclassified", "cui", "itar")
"""Classifications from least to most restrictive.

Mirrors ``app.projects.store.VALID_CLASSIFICATIONS`` deliberately: a
workspace may carry any of these, and a ranking that omitted one would
resolve it by the unknown-value rule below rather than by its actual
place in the order.
"""


def effective_classification(*classifications: str | None) -> str:
    """Resolve several classifications to the most restrictive of them.

    ``None`` and empty values are ignored — an absent workspace does
    not vote. With nothing to resolve the answer is ``"cui"``, matching
    the default everywhere else in this tool: the safe direction to be
    wrong is the restrictive one.

    **An unrecognized value ranks above everything known.** A typo, a
    new marking this build has not been taught, or a string from a
    client that has drifted ahead of the server must not be treated as
    permissive. Ranking an unknown low would mean a single
    mis-spelled classification silently downgrades the gate, and the
    failure would be invisible: the request succeeds, and it succeeds
    by transmitting controlled material. Ranking it high costs an
    analyst a refusal they must resolve, which is a cost that announces
    itself.
    """
    unknown_rank = len(CLASSIFICATION_ORDER)
    best_rank = -1
    best = ""

    for value in classifications:
        if not value:
            continue
        normalized = value.strip().lower()
        if not normalized:
            continue
        try:
            rank = CLASSIFICATION_ORDER.index(normalized)
        except ValueError:
            rank = unknown_rank
        if rank > best_rank:
            best_rank, best = rank, normalized

    return best or "cui"


def select_client(
    classification: str,
    *,
    gateway_id: str | None = None,
    operator_attested: bool = False,
    api_key: str | None = None,
    model: str | None = None,
    timeout_seconds: float = DEFAULT_GENERATE_TIMEOUT_SECONDS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    egress: EgressContext | None = None,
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
    def _refuse(reason: str) -> CuiViolationError:
        """Record the refusal, then return the error for the caller to raise.

        **Recorded here rather than at the call sites.** This function
        is the single gate; a refusal logged by whichever route
        remembered to would have gaps exactly where somebody was in a
        hurry, and a blocked transmission is the most useful line in
        the trail — it is positive evidence the gate fired. A log
        holding only successes cannot distinguish a control that worked
        from one that was never exercised.
        """
        if egress is not None:
            record_refusal(
                egress.log,
                gateway_id=gateway_id or "",
                classification=classification,
                session_id=egress.session_id,
                reason=reason,
                operator_attested=operator_attested,
            )
        return CuiViolationError(reason)

    if gateway_id is not None:
        try:
            gateway = resolve_gateway(
                classification,
                gateway_id,
                operator_attested=operator_attested,
                api_key=api_key,
            )
        except CuiViolationError as exc:
            raise _refuse(str(exc)) from exc

        if not model:
            raise _refuse(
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
            egress=egress,
        )

    if classification == "unclassified":
        if Config.is_cui_safe_mode():
            raise _refuse(
                "select_client refused to construct a cloud-bound "
                "client: classification was 'unclassified' but "
                "Config.is_cui_safe_mode() is True. The Config flag "
                "must be flipped before cloud routing is permitted. "
                "Per cui-compliance-constraints §2b and §2f."
            )
        return ClaudeClient()
    return OllamaClient()
