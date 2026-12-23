"""Conversation transcripts and attachments for the analyst chat surface.

Everything here is CUI by default. A transcript about a schedule quotes
the schedule: task names, dates, float values, and the analyst's own
reasoning about a claim. That makes a conversation exactly as sensitive
as the ``.mpp`` it discusses (``cui-compliance-constraints §2a``), and
it is treated that way.

Three consequences shape the design:

* **Memory only, session-scoped.** Nothing is written to disk. A
  persisted transcript is a CUI file that outlives the analyst's
  session, lands in a backup, and may sync to OneDrive — the exact
  outcome §2c exists to prevent. Restarting the tool loses the
  conversation, which is the correct trade for material this sensitive.
* **Uploaded bytes are discarded after extraction.** The model consumes
  text, not the original file, so keeping the bytes afterwards widens
  the window in which a CUI file sits in process memory for no benefit.
  The digest is kept so the same upload can be recognized.
* **Nothing here is logged.** §2d permits counts, durations, and error
  classes; message text is none of those.

A context budget is enforced when a transcript is rendered for a model.
An IMS export can carry tens of thousands of rows, and a naive prompt
builder will happily push the entire thing at a gateway, displace the
conversation that gives it meaning, and bill for the privilege.
Attachments are budgeted first, oldest turns drop next, and both
truncations are announced in the prompt rather than performed silently.
"""

from __future__ import annotations

import hashlib
import itertools
import threading
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from app.documents.base import ExtractedDocument
from app.documents.driving_text import paths_asked_for

NO_RETRIEVAL_MATCH_DECLARATION = (
    "[This conversation has a project workspace selected, but retrieval "
    "matched no passage in it to this message, so no workspace material "
    "is shown. This does not mean the workspace is irrelevant — "
    "retrieval is lexical and an exhibit phrased differently from the "
    "question will not match. Answer only from what is shown, and say "
    "that the workspace was not consulted if it would have mattered.]"
)
"""Said when retrieval found nothing, wherever that is discovered.

**One definition, two call sites, on purpose.** The declaration fires
here when the workspace provider returns nothing at all, and inside
:func:`app.projects.retrieval.render_context` when retrieval matched
nothing but the workspace still has something to say — cost-element
coverage, or a document that yielded no text. Two copies of this
sentence would drift, and ``HANDOFF.md §8.1o`` records what that costs.

``§8.1v`` is why it exists at all: a workspace that matched nothing
used to be omitted in silence, and the model answered as though the
workspace had been consulted and found empty.
"""

DEFAULT_ATTACHMENT_BUDGET_CHARS: int | None = None
"""Characters of attached-document text sent to the model. ``None`` is
unlimited.

**Operator ruling 2026-09-22: uncapped, over a stated objection.** This
was 60,000, shared across every attachment, so nine attached files got
``60000 // 9`` — about 6,600 characters each, roughly eighty rows of a
wide pricing sheet. The analyst's real session had exactly nine files
attached and was losing almost all of them.

**What the objection was, recorded because it has not gone away:** a
model's context window is finite and this setting cannot change that.
Under the old value an oversized prompt was *declared* — the text said
what had been cut. Uncapped, an oversized prompt is instead **refused
by the endpoint**, and the analyst gets a transport error rather than a
short answer. The trade is a visible failure in place of a silent one,
which is the right way round for a forensic tool, but it is a trade and
not a free win. :func:`app.ai.gateway_client` was given an explicit
oversize message so that failure names its cause.

The durable answer to "analyse my whole workbook" is retrieval, not a
larger bucket: store everything, send what bears on the question. That
is ``app/projects`` and it already exists.
"""

DEFAULT_TRANSCRIPT_BUDGET_CHARS: int | None = None
"""Characters of conversation history sent to the model. ``None`` is
unlimited. Uncapped with the attachment budget, same ruling: dropping
the analyst's earlier turns is the same class of loss as dropping their
spreadsheet rows.
"""
MIN_PROJECT_CONTEXT_CHARS = 2_000
"""Smallest remainder worth offering a project workspace.

Below this a retrieval returns a sentence and a half of a single
passage, which reads to a model as though the workspace were nearly
empty rather than nearly starved. Under the floor the workspace is
declared omitted instead, which is a true statement; a two-hundred
character fragment is a misleading one."""
DEFAULT_MAX_CONVERSATIONS_PER_SESSION = 100
DEFAULT_TITLE = "New conversation"
_TITLE_MAX_CHARS = 60


class Role(StrEnum):
    """Who produced a turn."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class Ending(StrEnum):
    """How an answer ended. Anything but ``COMPLETE`` is said wherever the
    answer is shown: an answer that was cut off reads like a whole one."""

    COMPLETE = "complete"
    STOPPED = "stopped"
    CUT_OFF = "cut_off"
    FAILED = "failed"
    TOO_LONG = "too_long"
    ENDED_EARLY = "ended_early"


_WHY_NOT_COMPLETE = {
    Ending.STOPPED: "it was stopped before the end.",
    Ending.CUT_OFF: "the page was closed, or lost its connection.",
    Ending.FAILED: "an error ended it.",
    Ending.TOO_LONG: "it was cut off at the length limit for one answer.",
    Ending.ENDED_EARLY: "the gateway ended it before the model had finished.",
}


_TOUCH_SEQUENCE = itertools.count(1)
"""Monotonic counter used to order conversations.

``updated_at`` is a wall-clock string for display. Ordering must not
depend on it: two conversations touched inside the same clock tick
compare equal, so the rail would reshuffle between requests, and a clock
that steps backwards would reorder history. A process-monotonic counter
orders correctly at any timestamp resolution. ``itertools.count`` is
advanced under the store's lock, and its ``__next__`` is atomic under
CPython in any case.
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _next_touch() -> int:
    return next(_TOUCH_SEQUENCE)


@dataclass(frozen=True, slots=True)
class Message:
    """One turn. ``content`` is CUI and never leaves this process except
    through an accredited gateway."""

    role: Role
    content: str
    timestamp: str = field(default_factory=_now)
    attachment_ids: tuple[str, ...] = ()
    question_id: str = ""
    """The page's own name for a question, on its answer as well. Its words do not identify it: the
    same ones can be asked twice."""
    answered_by: str = ""
    """The backend and model of an answer. Per answer, because the model can
    be changed between two of them."""
    seconds: float | None = None
    """How long the answer took."""
    ending: Ending = Ending.COMPLETE

    @property
    def note(self) -> str:
        """What is missing from this answer, or ``""``."""
        if self.ending is Ending.COMPLETE:
            return ""
        what = "Not complete" if self.content.strip() else "No answer"
        return f"{what}: {_WHY_NOT_COMPLETE[self.ending]}"

    @property
    def with_note(self) -> str:
        """The content, and what is missing from it."""
        if not self.note:
            return self.content
        return f"{self.content}\n\n[{self.note}]".strip()

    def to_wire(self) -> dict[str, str]:
        """Render for the gateway's chat-completions payload."""
        return {"role": str(self.role), "content": self.with_note}


@dataclass(frozen=True, slots=True)
class Attachment:
    """An extracted document bound to a conversation.

    Holds the extraction, not the upload: ``ExtractedDocument`` carries
    labelled text and provenance, and the original bytes are dropped
    once it exists.
    """

    attachment_id: str
    filename: str
    kind: str
    byte_size: int
    sha256: str
    document: ExtractedDocument
    uploaded_at: str = field(default_factory=_now)

    @property
    def section_count(self) -> int:
        return self.document.section_count

    @property
    def warnings(self) -> tuple[str, ...]:
        return self.document.warnings

    @property
    def is_empty(self) -> bool:
        """True when extraction yielded no text — a scanned PDF, say.

        Surfaced so the analyst is told the file contributed nothing,
        rather than discovering it when an answer omits what they
        uploaded it for.
        """
        return self.document.is_empty

    def summary(self) -> dict[str, object]:
        """Metadata for the UI. Carries no extracted content."""
        return {
            "attachment_id": self.attachment_id,
            "filename": self.filename,
            "kind": self.kind,
            "byte_size": self.byte_size,
            "sha256": self.sha256,
            "sections": self.section_count,
            "is_empty": self.is_empty,
            "warnings": list(self.warnings),
            "uploaded_at": self.uploaded_at,
        }


@dataclass
class Conversation:
    """One transcript plus its attachments, owned by one session."""

    conversation_id: str
    session_id: str
    title: str = DEFAULT_TITLE
    classification: str = "cui"
    project_id: str | None = None
    """Workspace this conversation draws on, or None.

    An opaque identifier, never content — the workspace itself lives on
    disk under ``app/projects`` and nothing about it is copied here.
    Held per conversation rather than per browser session because one
    conversation is one line of enquiry about one claim, and an analyst
    working two claims in two tabs of the same session must not have
    the second silently answered from the first one's evidence.
    """
    messages: list[Message] = field(default_factory=list)
    attachments: dict[str, Attachment] = field(default_factory=dict)
    reading: dict[str, str] = field(default_factory=dict)
    """Files on their way in and not attached yet: the id each will have as
    an attachment, and its name. While there is one, a question is refused,
    because it would be answered without that file. See
    :meth:`reading_file`. Whatever else needs to know what is being read
    should look here, so that there is one answer to it.
    """
    stopped: set[str] = field(default_factory=set)
    """The questions whose answers the analyst has stopped, by
    ``question_id``. An id can be here before its question is: the two
    requests come in on two connections."""
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    touch_seq: int = field(default_factory=_next_touch)
    """Monotonic ordering key. See :data:`_TOUCH_SEQUENCE`."""

    def _touch(self) -> None:
        self.updated_at = _now()
        self.touch_seq = _next_touch()

    def append(self, message: Message) -> Message:
        """Add a turn, retitling from the first user message.

        The title is derived from the analyst's own words rather than
        generated: naming a conversation would mean sending its content
        somewhere to be named, which is a transmission this tool will
        not make for a cosmetic feature.
        """
        self.messages.append(message)
        self._touch()
        if self.title == DEFAULT_TITLE and message.role is Role.USER:
            self.title = _derive_title(message.content)
        return message

    def withdraw(self, message: Message) -> None:
        """Take out a turn that did not go out, and the title if it gave it.

        That turn alone: another tab can have added one since.
        """
        self.messages.remove(message)
        if self.title == _derive_title(message.content):
            asked = (m.content for m in self.messages if m.role is Role.USER)
            self.title = _derive_title(next(asked, ""))

    @contextmanager
    def reading_file(self, name: str) -> Iterator[str]:
        """Mark ``name`` as being read for as long as the block runs.

        Attach the file inside the block. Attached after it, there is a
        moment when the file is neither being read nor attached, and a
        question asked then goes without it. Give it the id this yields:
        whoever saw the mark can then tell whether that file arrived. Its
        name would not say so, because two files can share one.
        """
        attachment_id = uuid.uuid4().hex
        self.reading[attachment_id] = name
        try:
            yield attachment_id
        finally:
            del self.reading[attachment_id]

    def attach(self, attachment: Attachment) -> Attachment:
        self.attachments[attachment.attachment_id] = attachment
        self._touch()
        return attachment

    def attached(self) -> list[Attachment]:
        """The attachments, for going through them one by one.

        A list of its own: another request can attach a file meanwhile, and
        a dict that grows stops the loop with an error.
        """
        return list(self.attachments.values())

    def detach(self, attachment_id: str) -> bool:
        removed = self.attachments.pop(attachment_id, None) is not None
        if removed:
            self._touch()
        return removed

    def summary(self) -> dict[str, object]:
        """Metadata for the conversation rail.

        Carries no message bodies, but it is **not** CUI-free: ``title``
        is derived from the analyst's first message, so a conversation
        about a controlled schedule produces a controlled title. Any
        surface that renders a summary — the rail, an export, a
        screenshot — inherits the conversation's classification. The
        alternative, a model-generated title, would require transmitting
        the content to have it named, which is a worse trade for a
        cosmetic feature.
        """
        return {
            "conversation_id": self.conversation_id,
            "title": self.title,
            "classification": self.classification,
            "project_id": self.project_id,
            "message_count": len(self.messages),
            "attachment_count": len(self.attachments),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def build_wire_messages(
        self,
        system_prompt: str = "",
        attachment_budget: int | None = DEFAULT_ATTACHMENT_BUDGET_CHARS,
        transcript_budget: int | None = DEFAULT_TRANSCRIPT_BUDGET_CHARS,
        project_context_provider: Callable[[int | None], str] | None = None,
    ) -> list[dict[str, str]]:
        """Render the payload sent to the gateway, within budget.

        Order matters. The system prompt is first, then project
        workspace context, then this conversation's own attachments,
        then as much of the recent transcript as fits. Older turns drop
        before newer ones, because the question just asked is worth more
        than the one asked twenty turns ago.

        **Claim order is not emit order, and the difference is
        deliberate.** Attachments are costed *first* — the file the
        analyst attached to this conversation is the thing they are
        asking about, and a standing workspace must not displace it —
        but they are emitted *second*, nearer the question, because a
        model weights what sits closest to the turn it is answering.
        The workspace is background; the attachment is the subject.

        ``project_context_provider`` is called with whatever character
        budget survives the attachments and returns rendered context, or
        ``""``. It is passed in rather than resolved here so this module
        keeps no dependency on :mod:`app.projects`: a conversation is a
        transcript, and it should not need to know that workspaces, a
        retrieval index or a filesystem exist in order to be tested.

        **A workspace joins this budget; it does not bypass it.** The
        total is unchanged by the presence of a project. When the
        attachments leave less than :data:`MIN_PROJECT_CONTEXT_CHARS`,
        the workspace is omitted and *said* to be omitted. Every
        truncation here is stated in the text, because a model handed a
        silently trimmed prompt answers as though it saw everything.

        **An empty retrieval is declared too — added 2026-09-22.** The
        budget-starvation branch below was declared from the start; a
        provider that returned ``""`` was not, and fell through to
        nothing at all. That is the same defect wearing different
        clothes, and it is the likelier one: retrieval is lexical and
        unstemmed, so a workspace whose exhibit says "delayed" returns
        nothing for a question asking what "delay" occurred. The analyst
        selected a workspace, saw it selected, and was answered without
        it — with no line anywhere saying so. A forensic tool may
        legitimately fail to find a passage. It may not fail to mention
        that it found none.
        """
        wire: list[dict[str, str]] = []
        # As they stand now. Searching a workspace takes a while, and a
        # question from another tab would come after the one asked here.
        turns = list(self.messages)

        if system_prompt:
            wire.append({"role": str(Role.SYSTEM), "content": system_prompt})

        context = self.render_attachment_context(attachment_budget)
        # ``None`` propagates as "no bound" rather than collapsing to a
        # number: the workspace must not inherit a budget the
        # attachments were never held to.
        remaining = (
            None
            if attachment_budget is None
            else max(attachment_budget - len(context), 0)
        )

        if project_context_provider is not None:
            if remaining is None or remaining >= MIN_PROJECT_CONTEXT_CHARS:
                project_context = project_context_provider(remaining)
                if project_context:
                    wire.append(
                        {"role": str(Role.SYSTEM), "content": project_context}
                    )
                else:
                    wire.append(
                        {
                            "role": str(Role.SYSTEM),
                            "content": NO_RETRIEVAL_MATCH_DECLARATION,
                        }
                    )
            else:
                wire.append(
                    {
                        "role": str(Role.SYSTEM),
                        "content": (
                            "[This conversation has a project workspace "
                            "selected, but the documents attached to this "
                            "conversation consumed the whole context budget, "
                            "so no workspace material is shown. Answer only "
                            "from what is shown; say so if the workspace "
                            "would have mattered.]"
                        ),
                    }
                )

        if context:
            wire.append({"role": str(Role.SYSTEM), "content": context})
        calculated = paths_asked_for(
            [each for one in self.attached() for each in one.document.schedules],
            [turn.content for turn in turns if turn.role is Role.USER],
        )
        if calculated:
            wire.append({"role": str(Role.SYSTEM), "content": calculated})

        kept, dropped = _fit_recent(turns, transcript_budget)
        if dropped:
            wire.append(
                {
                    "role": str(Role.SYSTEM),
                    "content": (
                        f"[{dropped} earlier turn(s) of this conversation were "
                        f"omitted to fit the context budget. Answer only from "
                        f"what is shown; say so if the omitted turns matter.]"
                    ),
                }
            )
        wire.extend(message.to_wire() for message in kept)
        return wire

    def render_attachment_context(
        self, budget: int | None = DEFAULT_ATTACHMENT_BUDGET_CHARS
    ) -> str:
        """Render attached documents as cited context, within ``budget``.

        The budget is shared across attachments so one large export
        cannot consume the whole window and silently exclude the others.
        """
        attachments = self.attached()
        if not attachments:
            return ""

        share = None if budget is None else max(budget // len(attachments), 1000)
        blocks: list[str] = []

        for attachment in attachments:
            if attachment.is_empty:
                blocks.append(
                    f"=== {attachment.filename} ({attachment.kind}) ===\n"
                    f"[No text could be extracted from this file. Any "
                    f"question about its contents cannot be answered from it.]"
                )
                continue
            body = attachment.document.to_prompt_text(max_chars=share)
            blocks.append(
                f"=== {attachment.filename} ({attachment.kind}) ===\n{body}"
            )

        return (
            "Attached documents follow. Cite the section label when you "
            "quote one, and do not infer values that are not shown.\n\n"
            + "\n\n".join(blocks)
        )


def _derive_title(text: str) -> str:
    """First line of the analyst's message, trimmed to a rail-sized label."""
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if not first:
        return DEFAULT_TITLE
    if len(first) <= _TITLE_MAX_CHARS:
        return first
    return first[: _TITLE_MAX_CHARS - 1].rstrip() + "…"


def _fit_recent(
    messages: Sequence[Message], budget: int | None
) -> tuple[list[Message], int]:
    """Keep the newest messages that fit. Returns (kept, dropped_count).

    ``budget`` of ``None`` keeps every message.
    """
    kept: list[Message] = []
    used = 0
    for message in reversed(messages):
        cost = len(message.content)
        if budget is not None and kept and used + cost > budget:
            break
        kept.append(message)
        used += cost
    kept.reverse()
    return kept, len(messages) - len(kept)


class ConversationStore:
    """Session-scoped conversation storage. Memory only, thread-safe.

    Bounded per session: an unbounded store is a memory leak that holds
    CUI, which is worse than a memory leak that holds anything else.
    When the bound is reached the least recently updated conversation is
    evicted.
    """

    def __init__(
        self, max_per_session: int = DEFAULT_MAX_CONVERSATIONS_PER_SESSION
    ) -> None:
        self._by_id: dict[str, Conversation] = {}
        self._max_per_session = max_per_session
        self._lock = threading.Lock()

    def create(
        self, session_id: str, classification: str = "cui", title: str | None = None
    ) -> Conversation:
        conversation = Conversation(
            conversation_id=uuid.uuid4().hex,
            session_id=session_id,
            classification=classification,
            title=title or DEFAULT_TITLE,
        )
        with self._lock:
            self._by_id[conversation.conversation_id] = conversation
            self._evict_over_bound(session_id)
        return conversation

    def _evict_over_bound(self, session_id: str) -> None:
        """Caller holds the lock."""
        owned = [c for c in self._by_id.values() if c.session_id == session_id]
        if len(owned) <= self._max_per_session:
            return
        owned.sort(key=lambda c: c.touch_seq)
        for doomed in owned[: len(owned) - self._max_per_session]:
            self._by_id.pop(doomed.conversation_id, None)

    def get(self, session_id: str, conversation_id: str) -> Conversation | None:
        """Return the conversation, or None if absent **or another session's**.

        Ownership is checked here rather than by callers. A conversation
        id is guessable-adjacent, and a lookup that ignores the owning
        session is a cross-session CUI disclosure one URL away.
        """
        with self._lock:
            found = self._by_id.get(conversation_id)
        if found is None or found.session_id != session_id:
            return None
        return found

    def list(self, session_id: str) -> list[Conversation]:
        """Conversations for this session, most recently updated first."""
        with self._lock:
            owned = [c for c in self._by_id.values() if c.session_id == session_id]
        owned.sort(key=lambda c: c.touch_seq, reverse=True)
        return owned

    def delete(self, session_id: str, conversation_id: str) -> bool:
        with self._lock:
            found = self._by_id.get(conversation_id)
            if found is None or found.session_id != session_id:
                return False
            del self._by_id[conversation_id]
            return True

    def clear_session(self, session_id: str) -> int:
        """Drop every conversation for a session. Returns the count.

        The explicit control for §2c's zero-persistence posture, separate
        from process restart.
        """
        with self._lock:
            doomed = [
                cid
                for cid, conv in self._by_id.items()
                if conv.session_id == session_id
            ]
            for cid in doomed:
                del self._by_id[cid]
            return len(doomed)

    def clear_all(self) -> None:
        with self._lock:
            self._by_id.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._by_id)

    def __iter__(self) -> Iterator[Conversation]:
        with self._lock:
            return iter(list(self._by_id.values()))


def digest_bytes(payload: bytes) -> str:
    """Lowercase hex SHA-256, matching the UploadedFile contract's form."""
    return hashlib.sha256(payload).hexdigest()


_DEFAULT_STORE: ConversationStore | None = None


def default_store() -> ConversationStore:
    """Process-wide conversation store."""
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = ConversationStore()
    return _DEFAULT_STORE


__all__ = [
    "DEFAULT_ATTACHMENT_BUDGET_CHARS",
    "DEFAULT_MAX_CONVERSATIONS_PER_SESSION",
    "DEFAULT_TITLE",
    "DEFAULT_TRANSCRIPT_BUDGET_CHARS",
    "MIN_PROJECT_CONTEXT_CHARS",
    "Attachment",
    "Conversation",
    "ConversationStore",
    "Ending",
    "Message",
    "Role",
    "default_store",
    "digest_bytes",
]
