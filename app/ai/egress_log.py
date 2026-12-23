"""Append-only audit trail of every outbound transmission.

An accredited gateway is the one code path permitted to carry CUI off
the workstation (``cui-compliance-constraints §2b``). The first question
an auditor asks about such a path is not whether it is authorized but
what actually went through it, and a control nobody can evidence is a
control nobody will credit.

What a record holds, and why that is the whole design
-----------------------------------------------------
``§2d`` permits logging file paths, UUIDs, counts, durations, error
classes, and timing metrics. It forbids task names, resource names, WBS
labels, note text, and any value extracted from a schedule file.

:class:`EgressRecord` therefore has **no field capable of holding
content**. Not a redacted field, not a truncated one — none. Prompt
text, response text, and the API key have nowhere to go, so a future
caller cannot leak them through here by passing the wrong argument, and
a reviewer does not have to check whether some sanitizer ran. The
constraint is enforced by the shape of the type rather than by a rule
someone has to remember.

Byte counts stand in for bodies. "How much left, to where, when, under
what classification, and did it succeed" is the audit question; "what
did it say" is the one that would itself be a disclosure.

Refusals are recorded too
-------------------------
A blocked transmission is the most interesting line in the file: it is
positive evidence the gate fired. A log that contains only successes
cannot distinguish a control that worked from one that was never
exercised.

Append-only
-----------
There is no update and no delete. An audit trail that can be edited is
not one.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

DEFAULT_RETENTION = 5000
"""In-memory records retained before the oldest are dropped.

Memory is a convenience view for the current session. A durable trail
requires a sink; see :meth:`EgressLog.attach_sink`.
"""


class Operation(StrEnum):
    """What the transmission was for."""

    CHAT = "chat"
    LIST_MODELS = "list_models"
    PROBE = "probe"


class Outcome(StrEnum):
    """How it ended."""

    OK = "ok"
    REFUSED = "refused"
    """The gate blocked it. Nothing was transmitted."""

    HTTP_ERROR = "http_error"
    TRANSPORT_ERROR = "transport_error"


@dataclass(frozen=True, slots=True)
class EgressRecord:
    """One outbound transmission, or one refusal to make it.

    Every field is metadata. There is deliberately no field for prompt
    text, response text, or a credential — see the module docstring.
    """

    timestamp: str
    operation: Operation
    outcome: Outcome
    gateway_id: str
    base_url: str
    classification: str
    model: str
    session_id: str
    operator_attested: bool
    ato_reference: str
    request_bytes: int = 0
    response_bytes: int = 0
    duration_ms: int = 0
    status_code: int | None = None
    error_class: str | None = None
    refusal_reason: str | None = None
    """Why the gate refused. Written by the gate, which composes its own
    message from registry metadata and never from schedule content."""

    @classmethod
    def now(cls, **fields: object) -> EgressRecord:
        stamp = datetime.now(UTC).isoformat(timespec="milliseconds")
        return cls(timestamp=stamp, **fields)  # type: ignore[arg-type]

    def to_json(self) -> str:
        payload = asdict(self)
        payload["operation"] = str(self.operation)
        payload["outcome"] = str(self.outcome)
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)

    @property
    def transmitted(self) -> bool:
        """True iff bytes actually left the workstation."""
        return self.outcome is not Outcome.REFUSED


class EgressLog:
    """Append-only, thread-safe record of outbound transmissions.

    Thread-safe because a WSGI server serves concurrently and an audit
    trail with interleaved partial writes is not evidence of anything.
    """

    def __init__(self, retention: int = DEFAULT_RETENTION) -> None:
        self._records: list[EgressRecord] = []
        self._sinks: list[Path] = []
        self._retention = retention
        self._lock = threading.Lock()
        self._dropped = 0

    def sink_paths(self) -> tuple[Path, ...]:
        """Sinks currently attached. Empty means memory only.

        Exposed so a surface can tell the analyst whether the trail
        survives the process, rather than implying it does.
        """
        with self._lock:
            return tuple(self._sinks)

    def attach_sink(self, path: Path) -> None:
        """Append future records to ``path`` as JSON Lines.

        The caller chooses the location, and it matters: per
        ``CLAUDE.md §1`` the CUI working directory is held outside
        OneDrive, and a synced audit trail would replicate a record of
        CUI activity to cloud storage. The path is never inside the
        repository tree by default, so the trail cannot be committed.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._sinks.append(path)

    def record(self, entry: EgressRecord) -> EgressRecord:
        """Append one record. Returns it, for convenient chaining."""
        with self._lock:
            self._records.append(entry)
            if len(self._records) > self._retention:
                overflow = len(self._records) - self._retention
                del self._records[:overflow]
                self._dropped += overflow
            sinks = list(self._sinks)

        line = entry.to_json()
        for sink in sinks:
            try:
                with sink.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError:
                # A sink that cannot be written must not abort the
                # transmission it is describing, nor mask the outcome
                # the caller is waiting on. The in-memory record stands.
                continue

        return entry

    def __len__(self) -> int:
        with self._lock:
            return len(self._records)

    def __iter__(self) -> Iterator[EgressRecord]:
        with self._lock:
            return iter(list(self._records))

    @property
    def dropped_count(self) -> int:
        """Records evicted by retention. Non-zero means the memory view
        is incomplete and the sink is the authoritative trail."""
        with self._lock:
            return self._dropped

    def records(
        self,
        *,
        session_id: str | None = None,
        gateway_id: str | None = None,
        outcome: Outcome | None = None,
        limit: int | None = None,
    ) -> list[EgressRecord]:
        """Return matching records, newest last."""
        with self._lock:
            found = list(self._records)

        if session_id is not None:
            found = [r for r in found if r.session_id == session_id]
        if gateway_id is not None:
            found = [r for r in found if r.gateway_id == gateway_id]
        if outcome is not None:
            found = [r for r in found if r.outcome is outcome]

        return found[-limit:] if limit else found

    def summary(self) -> dict[str, object]:
        """Aggregate counts for an at-a-glance compliance view."""
        with self._lock:
            found = list(self._records)

        transmitted = [r for r in found if r.transmitted]
        by_outcome: dict[str, int] = {}
        for record in found:
            key = str(record.outcome)
            by_outcome[key] = by_outcome.get(key, 0) + 1

        return {
            "total_records": len(found),
            "dropped_records": self._dropped,
            "transmissions": len(transmitted),
            "refusals": by_outcome.get(str(Outcome.REFUSED), 0),
            "by_outcome": by_outcome,
            "bytes_sent": sum(r.request_bytes for r in transmitted),
            "bytes_received": sum(r.response_bytes for r in transmitted),
            "gateways": sorted({r.gateway_id for r in found}),
            "classifications": sorted({r.classification for r in found}),
        }


@dataclass
class EgressContext:
    """The metadata a client needs to describe its own transmissions.

    Passed to :class:`~app.ai.gateway_client.GatewayClient` so recording
    happens inside the client rather than depending on each caller to
    remember. An audit trail that relies on call sites opting in has
    gaps exactly where someone was in a hurry.
    """

    log: EgressLog
    session_id: str = ""
    classification: str = ""
    operator_attested: bool = False
    ato_reference: str = ""
    extra: dict[str, str] = field(default_factory=dict)


def _default_directory() -> Path:
    """A folder of this user's that is still there tomorrow.

    On Windows ``%LOCALAPPDATA%``: it stays on this computer (it is not
    part of a roaming profile, and OneDrive's folder backup takes the
    Desktop, Documents and Pictures). Elsewhere the XDG state folder. A
    value that is no absolute path is passed over, or the trail would land
    in whatever folder the tool was started from, which is the repository.
    """
    if sys.platform == "win32":
        variable, fallback = "LOCALAPPDATA", ("AppData", "Local")
    else:
        variable, fallback = "XDG_STATE_HOME", (".local", "state")
    configured = Path(os.environ.get(variable, ""))
    base = configured if configured.is_absolute() else Path.home().joinpath(*fallback)
    return base / "AnalystAI-Log"


def egress_log_path() -> Path:
    """Where the JSON Lines audit trail is written.

    Read at call time rather than import time so an operator who sets
    the variable after launch is not defeated by a value frozen during
    import — the same reasoning as
    :func:`app.projects.store.project_root`.

    ``EGRESS_LOG_PATH`` names the file. Unset, the trail goes to
    ``AnalystAI-Log`` in a folder of this user's (``_default_directory``).
    Until 2026-12-23 it went to the temporary directory, which on a remote
    desktop is one folder per session (``Temp\\3``) and can go with it.
    ``PROJECT_ROOT`` still does that on purpose, because it holds content.
    This holds none, and it is the control that replaced the ATO halt, so
    it has to survive a sign-out.

    Per ``CLAUDE.md §1`` a location the operator chooses must be outside
    OneDrive — a synced trail replicates evidence of CUI activity to cloud
    storage — and outside the repository, so it cannot be committed.
    """
    configured = os.environ.get("EGRESS_LOG_PATH")
    if configured:
        return Path(configured)
    return _default_directory() / "ai-transactions.jsonl"


_DEFAULT_LOG: EgressLog | None = None


def default_log() -> EgressLog:
    """Process-wide egress log, with its sink attached on first use.

    **The sink is attached here rather than left to a caller.** Until
    2026-09-22 nothing in the application called ``attach_sink`` and
    nothing called :func:`record_refusal`, so this module — append-only,
    content-free, thoroughly tested — was never reached by any code
    path. The audit trail existed as a design and not as a fact.

    That mattered the moment the registry's ATO requirement was
    downgraded from a halt to a warning: the control being traded away
    was traded for a log that did not run.
    """
    global _DEFAULT_LOG
    if _DEFAULT_LOG is None:
        log = EgressLog()
        try:
            log.attach_sink(egress_log_path())
        except (OSError, RuntimeError):
            # RuntimeError is Path.home() for a user without one.
            # An unwritable location must not prevent the tool from
            # starting, and must not silently look like a working
            # trail either: the in-memory log still records, and
            # sink_paths() reports empty so a surface can say so.
            pass
        _DEFAULT_LOG = log
    return _DEFAULT_LOG


def record_refusal(
    log: EgressLog,
    *,
    gateway_id: str,
    classification: str,
    session_id: str,
    reason: str,
    operation: Operation = Operation.CHAT,
    operator_attested: bool = False,
) -> EgressRecord:
    """Record a transmission the gate blocked.

    ``base_url`` is empty and byte counts are zero: nothing was sent,
    and a refusal record must not imply otherwise.

    ``operator_attested`` is the attestation state that was actually in
    force. It used to be hardcoded ``False`` here, so every refusal in
    the trail reported an un-attested operator whether or not one had
    attested — and an auditor reading "attested: false" beside a
    refusal would conclude the attestation gate had fired when the
    refusal was in fact a missing credential. In a tool whose CUI
    defence is the audit trail, a field that is always false is worse
    than one that is absent.
    """
    return log.record(
        EgressRecord.now(
            operation=operation,
            outcome=Outcome.REFUSED,
            gateway_id=gateway_id or "(none selected)",
            base_url="",
            classification=classification,
            model="",
            session_id=session_id,
            operator_attested=operator_attested,
            ato_reference="",
            refusal_reason=reason,
        )
    )


def verify_no_content(records: Sequence[EgressRecord], forbidden: str) -> bool:
    """True iff ``forbidden`` appears nowhere in the serialized records.

    A test helper, and a deliberate one: the claim "content never enters
    the audit trail" is worth asserting mechanically rather than
    trusting to review.
    """
    return not any(forbidden in record.to_json() for record in records)


__all__ = [
    "DEFAULT_RETENTION",
    "EgressContext",
    "EgressLog",
    "EgressRecord",
    "Operation",
    "Outcome",
    "default_log",
    "record_refusal",
    "verify_no_content",
]
