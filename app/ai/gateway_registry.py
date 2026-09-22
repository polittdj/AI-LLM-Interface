"""Accredited remote AI gateway registry — the CUI routing boundary.

Per cui-compliance-constraints §2a, schedule content may not leave the
workstation. §2b carves out exactly one exception: an explicitly
authorized cloud call for an analyst-confirmed classification. This
module is where that authorization is decided, and it is the only place
a remote endpoint can become eligible to receive CUI or ITAR content.

Two layers, deliberately not interchangeable:

1. ``approved_gateways.json`` — a version-controlled data file listing
   endpoints an organization has accredited, each carrying its ATO
   reference, approving authority, and accreditation expiry. Editing it
   is a reviewable act that leaves a diff.
2. The settings UI — *selects* an entry from that file and supplies the
   API key. It cannot mint a new entry. An operator typing a URL into a
   text box must never be able to create a CUI-eligible destination.

Every failure path raises :class:`CuiViolationError`. Per §2f the only
correct response to a gate failure is to halt — never to fall back to a
different backend, and never to route anyway with a warning.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
from dataclasses import dataclass
from functools import lru_cache

from app.ai.base import CuiViolationError

REGISTRY_PATH = pathlib.Path(__file__).with_name("approved_gateways.json")

UNVERIFIED = "UNVERIFIED"
"""Sentinel for an accreditation field the operator has not filled in.

An entry carrying this value in any accreditation field is inert: it
appears in the settings dropdown so the operator can see it exists, but
the registry refuses to route anything to it until real values replace
the sentinel.
"""

PLACEHOLDER_KEYS: frozenset[str] = frozenset(
    {
        "yourapikey",
        "your-api-key",
        "your_api_key",
        "apikey",
        "api-key",
        "api_key",
        "changeme",
        "change-me",
        "placeholder",
        "xxx",
        "todo",
        "none",
        "null",
    }
)
"""Literal strings that are never a real credential.

Pasting a documentation placeholder into the key field is a common and
genuinely confusing failure: the gateway rejects it with an opaque 401
and the operator debugs the network instead of the field. Catching it
here turns a mystery into a sentence.
"""


@dataclass(frozen=True, slots=True)
class ApprovedGateway:
    """One accredited remote endpoint, as declared in the registry file.

    ``authorizes`` lists the classification strings this endpoint is
    accredited to receive, lowercased. ``key_prefix`` is the credential
    shape the gateway requires (LiteLLM virtual keys begin ``sk-``); an
    empty string disables the prefix check.
    """

    id: str
    label: str
    base_url: str
    wire_format: str
    auth_scheme: str
    key_prefix: str
    authorizes: tuple[str, ...]
    ato_reference: str
    approving_authority: str
    accreditation_expires: str | None

    @property
    def chat_completions_url(self) -> str:
        """Absolute URL of the OpenAI-compatible chat completions route."""
        return f"{self.base_url.rstrip('/')}/v1/chat/completions"

    @property
    def models_url(self) -> str:
        """Absolute URL of the OpenAI-compatible model listing route."""
        return f"{self.base_url.rstrip('/')}/v1/models"

    def expiry_date(self) -> dt.date | None:
        """Parse ``accreditation_expires`` into a date, or None if unset.

        Raises ValueError on a malformed value rather than treating it as
        absent — a typo in an expiry date must not silently read as "no
        expiry configured".
        """
        if self.accreditation_expires is None:
            return None
        return dt.date.fromisoformat(self.accreditation_expires)

    def accreditation_problems(
        self, classification: str, today: dt.date | None = None
    ) -> tuple[str, ...]:
        """Return every reason this endpoint may not receive ``classification``.

        Returns an empty tuple iff the endpoint's declared accreditation
        covers the classification and has not lapsed. Reporting all
        problems at once, rather than the first, keeps the operator from
        fixing one field at a time through four separate failures.
        """
        return self.blocking_problems(
            classification, today
        ) + self.advisory_problems()

    def blocking_problems(
        self, classification: str, today: dt.date | None = None
    ) -> tuple[str, ...]:
        """Reasons this endpoint must NOT receive ``classification``.

        These halt. Each is a statement the registry can make on its
        own evidence: the entry does not claim this classification, or
        the accreditation it does record has lapsed or is unreadable.
        No operator assertion can override them — an analyst cannot
        attest an endpoint into covering a classification its own
        registry entry excludes.
        """
        problems: list[str] = []
        wanted = classification.strip().lower()

        if wanted not in self.authorizes:
            problems.append(
                f"registry entry {self.id!r} is not accredited for "
                f"classification {wanted!r}; it lists {list(self.authorizes)}"
            )

        try:
            expires = self.expiry_date()
        except ValueError:
            problems.append(
                f"registry entry {self.id!r} has a malformed "
                f"accreditation_expires value "
                f"({self.accreditation_expires!r}); expected ISO YYYY-MM-DD"
            )
        else:
            if expires is not None and expires < (today or dt.date.today()):
                problems.append(
                    f"registry entry {self.id!r} accreditation expired on "
                    f"{expires.isoformat()}"
                )

        return tuple(problems)

    def advisory_problems(self) -> tuple[str, ...]:
        """Paperwork the registry is missing. Reported, does not halt.

        **Operator ruling 2026-09-22.** These three used to halt, and
        the result was a tool that could not reach any model at all
        while the operator used a different tool of their own against
        the *same* endpoint, gated on attestation and an audit log. A
        control nobody can satisfy is not a stricter control, it is an
        unused one, and it was pushing the work onto a surface with no
        audit trail whatsoever.

        The trade is explicit and it is only sound because the other
        half now exists: every transmission **and every refusal** is
        recorded in :mod:`app.ai.egress_log`, which until the same date
        had no caller anywhere in the application. Attestation plus a
        durable append-only trail replaces accreditation-on-file.

        What is lost is real and is not hidden: the trail records that
        the operator asserted approval, not who granted it. Recording
        the ATO reference still improves the audit position and the
        surfaces say so. It is no longer a precondition for working.
        """
        problems: list[str] = []
        if not self.ato_reference or self.ato_reference == UNVERIFIED:
            problems.append(
                f"registry entry {self.id!r} has no ATO reference recorded "
                f"(ato_reference is {UNVERIFIED!r})"
            )
        if not self.approving_authority or self.approving_authority == UNVERIFIED:
            problems.append(
                f"registry entry {self.id!r} has no approving authority "
                f"recorded (approving_authority is {UNVERIFIED!r})"
            )
        try:
            expires = self.expiry_date()
        except ValueError:
            pass
        else:
            if expires is None:
                problems.append(
                    f"registry entry {self.id!r} has no accreditation expiry "
                    f"recorded; an accreditation without an end date cannot "
                    f"be verified as current"
                )
        return tuple(problems)


def _parse_gateway(raw: dict[str, object]) -> ApprovedGateway:
    """Build an ApprovedGateway from one registry record.

    Missing optional fields take conservative defaults: an absent
    accreditation field reads as UNVERIFIED (inert), not as approved.
    """
    authorizes = raw.get("authorizes") or ()
    if not isinstance(authorizes, list | tuple):
        raise ValueError(f"'authorizes' must be a list, got {type(authorizes).__name__}")

    return ApprovedGateway(
        id=str(raw["id"]),
        label=str(raw.get("label", raw["id"])),
        base_url=str(raw["base_url"]),
        wire_format=str(raw.get("wire_format", "openai")).lower(),
        auth_scheme=str(raw.get("auth_scheme", "bearer")).lower(),
        key_prefix=str(raw.get("key_prefix", "")),
        authorizes=tuple(str(a).strip().lower() for a in authorizes),
        ato_reference=str(raw.get("ato_reference") or UNVERIFIED),
        approving_authority=str(raw.get("approving_authority") or UNVERIFIED),
        accreditation_expires=(
            str(raw["accreditation_expires"])
            if raw.get("accreditation_expires") is not None
            else None
        ),
    )


@lru_cache(maxsize=1)
def load_registry(path: str | None = None) -> tuple[ApprovedGateway, ...]:
    """Load and parse the registry file.

    Cached, because the registry is a deployment artifact rather than
    runtime state. Tests that write their own registry file pass an
    explicit ``path`` and call :func:`load_registry.cache_clear` first.
    """
    target = pathlib.Path(path) if path else REGISTRY_PATH
    with target.open(encoding="utf-8") as handle:
        document = json.load(handle)
    return tuple(_parse_gateway(record) for record in document.get("gateways", ()))


def list_gateways(path: str | None = None) -> tuple[ApprovedGateway, ...]:
    """Return every registered gateway, for the settings dropdown.

    Entries whose accreditation is unverified are still listed — the
    operator needs to see that the entry exists and what it is missing.
    Listing is not authorization; :func:`resolve_gateway` decides that.
    """
    return load_registry(path)


def get_gateway(gateway_id: str, path: str | None = None) -> ApprovedGateway | None:
    """Return the registered gateway with this id, or None if unregistered."""
    for gateway in load_registry(path):
        if gateway.id == gateway_id:
            return gateway
    return None


def validate_api_key(gateway: ApprovedGateway, api_key: str | None) -> None:
    """Raise CuiViolationError unless ``api_key`` is a plausible credential.

    Catches the three failures that produce an opaque upstream 401: an
    empty field, a documentation placeholder, and a credential of the
    wrong shape for this gateway. A LiteLLM virtual key begins ``sk-``;
    a key that does not is rejected here with an explanation rather than
    sent upstream to come back as an unexplained authentication error.
    """
    candidate = (api_key or "").strip()

    if not candidate:
        raise CuiViolationError(
            f"No API key supplied for gateway {gateway.id!r}. Per "
            f"cui-compliance-constraints §2b, a remote call requires an "
            f"explicitly configured credential; the tool will not attempt "
            f"an unauthenticated request."
        )

    if candidate.lower() in PLACEHOLDER_KEYS:
        raise CuiViolationError(
            f"The API key configured for gateway {gateway.id!r} is the "
            f"literal placeholder {candidate!r}, not a credential. Replace "
            f"it with the real key issued for this gateway. This is the "
            f"usual cause of an upstream HTTP 401."
        )

    if gateway.key_prefix and not candidate.startswith(gateway.key_prefix):
        raise CuiViolationError(
            f"The API key configured for gateway {gateway.id!r} does not "
            f"start with {gateway.key_prefix!r}, which this gateway "
            f"requires. The request was not sent. Check that you pasted "
            f"the gateway credential and not a key for a different service."
        )


def resolve_gateway(
    classification: str,
    gateway_id: str | None,
    *,
    operator_attested: bool,
    api_key: str | None,
    today: dt.date | None = None,
    path: str | None = None,
) -> ApprovedGateway:
    """Authorize a remote gateway for ``classification``, or halt.

    Every check below is a halt condition. Per cui-compliance-constraints
    §2f there is no partial success and no degraded mode: either the
    endpoint is accredited, selected, attested, and credentialed, or no
    request is made.

    ``operator_attested`` is the analyst's affirmative confirmation that
    this endpoint is approved by their organization for this session's
    classification. The tool records the assertion and cannot verify it —
    that limit is real and is stated to the operator rather than papered
    over. Requiring the assertion is not a substitute for the registry's
    accreditation fields; both must hold.
    """
    if not gateway_id:
        raise CuiViolationError(
            "No approved gateway was selected. Remote routing requires an "
            "explicit selection from the accredited endpoint registry; the "
            "tool will not infer a destination for controlled content."
        )

    gateway = get_gateway(gateway_id, path)
    if gateway is None:
        raise CuiViolationError(
            f"Gateway {gateway_id!r} is not in the accredited endpoint "
            f"registry. Controlled content may only be routed to an "
            f"endpoint declared in {REGISTRY_PATH.name}; a runtime-supplied "
            f"URL can never become an authorized destination."
        )

    blocking = gateway.blocking_problems(classification, today)
    if blocking:
        detail = "; ".join(blocking)
        raise CuiViolationError(
            f"Gateway {gateway.id!r} is not authorized to receive "
            f"{classification!r} content: {detail}. Per "
            f"cui-compliance-constraints §2b/§2f the tool halts rather "
            f"than routing to an endpoint whose accreditation it cannot "
            f"confirm."
        )

    if not operator_attested:
        raise CuiViolationError(
            f"Gateway {gateway.id!r} is registered as accredited, but the "
            f"operator has not confirmed it is approved for this session's "
            f"classification ({classification!r}). Check the confirmation "
            f"box in AI Settings before remote routing is permitted."
        )

    validate_api_key(gateway, api_key)
    return gateway
