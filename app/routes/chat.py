"""Chat endpoints: conversations, attachments, and streamed completions.

Every completion goes through :func:`app.ai.router.select_client`. This
module never constructs a gateway client itself, so there is exactly one
place in the codebase where a classification is turned into a
destination, and this surface cannot become a second one.

The gate runs to completion **before** the response stream opens. A
refusal must arrive as an HTTP error the caller can act on, not as an
error frame inside a ``200 text/event-stream`` that a browser has
already started rendering as an answer.

Uploads are extracted and the bytes deleted in the same request. Per
``cui-compliance-constraints §2c`` a CUI file should not persist beyond
the moment it is needed, and the model consumes extracted text rather
than the original file, so nothing is served by keeping it.

Per §2d this module records no message content: errors name error
classes, counts, and filenames only.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request, session
from werkzeug.datastructures import FileStorage

from app.ai.base import CuiViolationError
from app.ai.egress_log import EgressContext, default_log
from app.ai.router import effective_classification, select_client
from app.chat.conversation import (
    Attachment,
    Conversation,
    ConversationStore,
    Ending,
    Message,
    Role,
    default_store,
    digest_bytes,
)
from app.chat.listening import listen
from app.documents.base import (
    DocumentError,
    ExtractedDocument,
    UnsupportedDocumentError,
)
from app.documents.driving_text import HEADING as DRIVING_PATH_HEADING
from app.documents.registry import default_registry
from app.documents.scratch import new_copy, read_and_discard
from app.export import (
    SUPPORTED_FORMATS,
    ConversationExport,
    ExportAttachment,
    ExportError,
    ExporterUnavailableError,
    ExportTurn,
    render_export,
)
from app.projects.retrieval import render_context
from app.projects.store import ProjectStore
from app.reconcile.engine import RECONCILIATION_LABEL
from app.routes.ai_settings import (
    GATEWAY_ATTESTED_KEY,
    GATEWAY_ID_KEY,
    GATEWAY_MODEL_KEY,
    _credential_store,
    _session_id,
)

chat_bp = Blueprint("chat", __name__)

SYSTEM_PROMPT = (
    "You are assisting an analyst. Ground every factual claim in the "
    "documents attached to this conversation or held in its project "
    "workspace, or in the analyst's own statements, and cite the section "
    "label you took it from. If a figure is not present in what you were "
    "given, say that it is not present rather than estimating it. "
    f'A section whose label begins "{RECONCILIATION_LABEL}" reports '
    "discrepancies this tool computed from the source figures: cite it "
    "rather than redoing that arithmetic, and do not present it as proof "
    "the source is correct, because it covers only the checks it lists. "
    "The absence of such a section means no rule fired, not that the "
    f'figures are correct. A section headed "{DRIVING_PATH_HEADING}" was '
    "calculated by this tool as well: answer a question about that path, how "
    "many tasks are on it, or which are not complete, from it. "
    "Every other figure is your reading of the text, "
    "not a computed result, so never describe it as computed or verified. "
    "Where a section says what produced its figures, attribute them to that. "
    "Do not recompute or override a value the analyst supplies."
)
"""Sent first on every conversation, whatever is attached.

**It used to open "You are assisting a forensic schedule analyst" and
told the model that float, critical path and variance were "computed by
the tool's engine".** Nothing on this path computes any of them: the
schedule engine serves the legacy dashboard pages, and a ``.xer`` attached
here reaches the model as rendered tables. The model was being told a
figure had been checked when nothing had checked it. What this path
*does* compute is the arithmetic reconciliation in :mod:`app.reconcile`
and, since 2026-12-23, the driving path to a task that a question names
(:mod:`app.documents.driving_text`). The prompt names both sections by the
constants they are headed with, so the two cannot drift apart.

It also says what a *missing* section means. A reconciliation section
exists only when a rule fired, so a model left to infer would read its
absence as a clean bill — the misreading ``app.reconcile.render``'s own
docstring warns against. Operator ruling 2026-09-22: the general
interface is not schedule-specific. HANDOFF.md 8.1ae.
"""


def _store() -> ConversationStore:
    """Indirection so tests can substitute a store."""
    return default_store()


def _classification() -> str:
    return session.get("classification", "cui")


def _conversation_or_404(conversation_id: str) -> Conversation | None:
    return _store().get(_session_id(), conversation_id)


def _project_store() -> ProjectStore:
    """Resolved per request so ``PROJECT_ROOT`` is honoured if it moves."""
    return ProjectStore()


def _project_summary(conversation: Conversation) -> dict[str, object] | None:
    """The selected workspace's metadata, or None.

    Returns None for a workspace that no longer exists rather than
    raising: an analyst whose project was deleted underneath them
    should find the selector empty, not the conversation unreadable.
    """
    if not conversation.project_id:
        return None
    try:
        project = _project_store().get(conversation.project_id)
    except ValueError:
        return None
    return project.summary() if project is not None else None


def _effective_classification(conversation: Conversation) -> str:
    """The classification governing what this conversation may send.

    **This is the gate input, and it is not the session's answer.** A
    conversation drawing on a workspace transmits that workspace's
    text, so the workspace's own marking is as binding as the
    session's and the more restrictive of the two wins. Resolving it
    anywhere but here — in the browser, say, or at each call site —
    would put the gate's input under the control of the thing being
    gated.

    A workspace that cannot be read contributes nothing, which is
    correct: nothing of it will be transmitted either.
    """
    project = _project_summary(conversation)
    return effective_classification(
        _classification(),
        project["classification"] if project else None,
    )


def _message_payload(message: Message) -> dict[str, object]:
    """One turn as the page gets it, when it ends and when it is read back."""
    return {
        "role": str(message.role),
        "content": message.content,
        "timestamp": message.timestamp,
        "attachment_ids": list(message.attachment_ids),
        "question_id": message.question_id,
        "answered_by": message.answered_by,
        "seconds": message.seconds,
        "note": message.note,
    }


def _not_found() -> tuple[Response, int]:
    """Uniform 404 for absent *and* other-session conversations.

    Distinguishing "does not exist" from "belongs to somebody else"
    would confirm the existence of another session's conversation to a
    caller holding a guessed id.
    """
    return (
        jsonify(
            {
                "error": "not_found",
                "message": "No such conversation in this session.",
            }
        ),
        404,
    )


@chat_bp.post("/chat/conversations")
def create_conversation() -> tuple[Response, int]:
    body = request.get_json(silent=True) or {}
    title = body.get("title") if isinstance(body, dict) else None
    conversation = _store().create(
        _session_id(),
        classification=_classification(),
        title=title if isinstance(title, str) and title.strip() else None,
    )
    return jsonify(conversation.summary()), 201


@chat_bp.get("/chat/conversations")
def list_conversations() -> tuple[Response, int]:
    conversations = _store().list(_session_id())
    return jsonify({"conversations": [c.summary() for c in conversations]}), 200


@chat_bp.get("/chat/conversations/<conversation_id>")
def read_conversation(conversation_id: str) -> tuple[Response, int]:
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()
    return (
        jsonify(
            {
                **conversation.summary(),
                "messages": [_message_payload(m) for m in conversation.messages],
                # Before the attachments: a file that arrives in between is
                # then in both lists. The other way round it is in neither,
                # and the page takes it for one that did not arrive.
                "reading": [
                    {"attachment_id": attachment_id, "filename": name}
                    for attachment_id, name in list(conversation.reading.items())
                ],
                "attachments": [a.summary() for a in conversation.attached()],
                "project": _project_summary(conversation),
                "effective_classification": _effective_classification(
                    conversation
                ),
            }
        ),
        200,
    )


@chat_bp.put("/chat/conversations/<conversation_id>/project")
def set_conversation_project(conversation_id: str) -> tuple[Response, int]:
    """Attach a project workspace to this conversation, or clear it.

    ``{"project_id": null}`` clears. A ``project_id`` that names no
    workspace is a 404 rather than a silent clear: an analyst who
    believes a workspace is selected and is answered without it has
    been told something false about what the model saw.

    The response carries ``effective_classification`` so the surface
    can show what the gate will actually apply *before* a message is
    sent. That value is advisory to the client and authoritative
    nowhere — the gate recomputes it server-side on every send, and a
    client that ignores this field changes nothing about what is
    permitted.
    """
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()

    body = request.get_json(silent=True)
    if not isinstance(body, dict) or "project_id" not in body:
        return (
            jsonify(
                {
                    "error": "bad_request",
                    "message": 'Expected {"project_id": ... or null}.',
                }
            ),
            400,
        )

    project_id = body["project_id"]
    if project_id is None:
        conversation.project_id = None
    else:
        if not isinstance(project_id, str):
            return (
                jsonify(
                    {
                        "error": "bad_request",
                        "message": "project_id must be a string or null.",
                    }
                ),
                400,
            )
        try:
            project = _project_store().get(project_id)
        except ValueError:
            project = None
        if project is None:
            return (
                jsonify(
                    {"error": "not_found", "message": "No such project."}
                ),
                404,
            )
        conversation.project_id = project_id

    return (
        jsonify(
            {
                **conversation.summary(),
                "project": _project_summary(conversation),
                "effective_classification": _effective_classification(
                    conversation
                ),
            }
        ),
        200,
    )


@chat_bp.delete("/chat/conversations/<conversation_id>")
def delete_conversation(conversation_id: str) -> tuple[Response, int]:
    if not _store().delete(_session_id(), conversation_id):
        return _not_found()
    return jsonify({"deleted": conversation_id}), 200


@chat_bp.post("/chat/conversations/clear")
def clear_conversations() -> tuple[Response, int]:
    """Drop every conversation for this session (§2c)."""
    return jsonify({"removed": _store().clear_session(_session_id())}), 200


def _display_name(upload: FileStorage) -> str:
    """What the analyst calls the file, for every message about it."""
    # ``or "upload"`` twice: a part named "." or "/" is truthy but has an
    # empty basename, and an empty display name would leave the scratch
    # name in every message about the file (review, 2026-09-23).
    return Path(upload.filename or "upload").name or "upload"


def _extract_upload(upload: FileStorage, uploads: Path) -> tuple[Attachment, None]:
    """Write, extract, then delete. Returns the attachment.

    The temporary file is removed whether or not extraction works, so a
    failed one cannot quietly leave a CUI file behind on disk.
    """
    payload = upload.read()
    filename = _display_name(upload)
    scratch = new_copy(Path(filename).suffix, uploads)

    def read() -> ExtractedDocument:
        scratch.write_bytes(payload)
        return default_registry().extract(scratch, display_name=filename)

    document = read_and_discard(scratch, filename, read)

    return (
        Attachment(
            attachment_id=uuid.uuid4().hex,
            filename=filename,
            kind=document.kind,
            byte_size=len(payload),
            sha256=digest_bytes(payload),
            document=document,
        ),
        None,
    )


@chat_bp.post("/chat/conversations/<conversation_id>/attachments")
def add_attachment(conversation_id: str) -> tuple[Response, int]:
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return (
            jsonify({"error": "no_file", "message": "A 'file' part is required."}),
            400,
        )

    ceiling = current_app.config.get("MAX_UPLOAD_BYTES", 100 * 1024 * 1024)
    length = request.content_length or 0
    if length > ceiling:
        return (
            jsonify(
                {
                    "error": "too_large",
                    "message": f"Upload exceeds the {ceiling}-byte per-file ceiling.",
                }
            ),
            413,
        )

    uploads = Path(current_app.config["UPLOAD_ROOT"])

    try:
        # Read and attached in one block: see Conversation.reading_file.
        with conversation.reading_file(_display_name(upload)) as attachment_id:
            attachment, _ = _extract_upload(upload, uploads)
            attachment = replace(attachment, attachment_id=attachment_id)
            conversation.attach(attachment)
    except UnsupportedDocumentError as exc:
        return jsonify({"error": "unsupported_format", "message": str(exc)}), 415
    except DocumentError as exc:
        return jsonify({"error": "extraction_failed", "message": str(exc)}), 422

    return jsonify(attachment.summary()), 201


@chat_bp.delete("/chat/conversations/<conversation_id>/attachments/<attachment_id>")
def remove_attachment(conversation_id: str, attachment_id: str) -> tuple[Response, int]:
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()
    if not conversation.detach(attachment_id):
        return jsonify({"error": "not_found", "message": "No such attachment."}), 404
    return jsonify({"deleted": attachment_id}), 200


_SILENCE = ": \n\n"
"""A frame that says nothing. A page skips it."""


def _sse(event: str, payload: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"



GATEWAY_CONTEXT_TOKENS = int(os.environ.get("GATEWAY_CONTEXT_TOKENS", 1_000_000))
"""Tokens the accredited gateway is stated to accept. **Operator-supplied.**

Confirmed by the operator on 2026-09-22 as "1 million per session".
**Whether that is a context window per request or a usage quota across
the whole session is unresolved**, and this tool cannot resolve it from
here: it has no key, no endpoint reachable from the build container,
and no documented limits API. The conservative reading is taken —
treated as a per-request ceiling *and* assumed to be spendable — so
nothing here relies on the generous one being true.

Overridable so an operator who learns the real figure can set it
without a code change.
"""

CHARS_PER_TOKEN_ESTIMATE = 4
"""Characters per token. **An estimate, and an optimistic one.**

Four characters per token is the common rule of thumb for English
prose. The material this tool carries is not English prose: cost
workbooks, schedule exports and tabular PDFs are dense in digits,
identifiers and punctuation, all of which tokenize *worse* than four
characters each — frequently two or three. So a prompt sitting just
under the derived bound may still exceed the model's real window.

**This number is never presented to the analyst as a measurement.**
Every message deriving from it says it is an estimate. No primary
source is cited because none was verified; the endpoint's own
tokenizer is the only authority and it is not reachable from here.
"""


def _sanity_limit_default() -> int:
    """Characters the derived backstop allows, before any override."""
    return GATEWAY_CONTEXT_TOKENS * CHARS_PER_TOKEN_ESTIMATE


REQUEST_SANITY_LIMIT_CHARS = int(
    os.environ.get(
        "REQUEST_SANITY_LIMIT_CHARS",
        # Deprecated spelling, honoured so an operator's existing
        # configuration keeps working. It was never bytes.
        os.environ.get("REQUEST_SANITY_LIMIT_BYTES", _sanity_limit_default()),
    )
)
"""Largest prompt this tool will attempt to transmit. 0 disables the check.

**This is a refusal, not a truncation, and the difference is the whole
reason it is allowed to exist.** The operator ruling of 2026-09-22
uncapped the attachment and transcript budgets so that no document is
ever silently trimmed, and nothing here trims anything: an over-large
prompt is sent in full or not at all, and when it is not, the analyst
is told the exact size and what to do.

**Measured, from the operator's own egress log, 2026-09-22:** twenty-nine
attached workbooks and PDFs produced a **348,119,854-byte** prompt. The
gateway answered ``413`` after nine seconds of uploading a third of a
gigabyte, twice. A 635-byte question on the same session, the same key
and the same model answered ``200`` with a 72 KB reply, so nothing was
wrong but the size.

Nine seconds and 348 MB of CUI crossing the wire to learn something
this process could have said instantly is the defect.

**Two things about this bound were wrong until 2026-09-22, and both
were wrong in the direction that let CUI leave the machine.**

*It sat above the ceiling it was meant to sit beneath.* The former
default of 8 MiB is roughly **2.1 million tokens** at the estimate
above — about **twice** what the operator has since confirmed the
gateway accepts. A backstop calibrated to catch "no model could
possibly take this" was calibrated to twice what this model takes, so
a prompt between one and two million tokens passed the local check and
was refused on the wire, which is the exact nine-second failure the
paragraph above exists to prevent. It is now *derived* from the stated
ceiling rather than guessed, so correcting the ceiling corrects the
bound.

*It measured characters and called them bytes.* ``len()`` on a Python
``str`` counts code points; the old constant's name, and the ``MB``
figure its refusal printed, both claimed bytes. For ASCII the two
coincide and the error is invisible. For a document carrying accented
names, ``€``, or any CJK text, one character is two to four UTF-8
bytes, so the analyst was shown a size that was wrong by up to 4× —
in an application whose entire claim is that its figures are
auditable. The constant is now named for what it measures. The
``REQUEST_SANITY_LIMIT_BYTES`` environment variable is still read, so
an operator's existing configuration is not silently ignored.

**What this bound is not:** it is not a promise. A request under it may
still be refused by the endpoint, because the character-to-token ratio
is an estimate and the endpoint's tokenizer is the authority. The
bound catches the impossible; it does not certify the possible, and no
message derived from it says otherwise.
"""


def _refuse_if_impossible(
    wire: list[dict[str, str]],
) -> tuple[Response, int] | None:
    """Refuse a prompt too large to have any chance, before sending it.

    Returns ``None`` when the request should proceed. The refusal is a
    413 of our own, named as local, so it is never confused with the
    gateway's — an analyst reading "413" needs to know whether their
    material left the machine, and here it did not.

    **Everything this refusal says about tokens is hedged, and that is
    deliberate.** The size is measured and stated exactly. The token
    figure derived from it is an estimate and is labelled one every
    time it appears. A refusal that states an estimate as a measurement
    teaches the analyst to distrust the measurements too.
    """
    if REQUEST_SANITY_LIMIT_CHARS <= 0:
        return None

    size = sum(len(message.get("content", "")) for message in wire)
    if size <= REQUEST_SANITY_LIMIT_CHARS:
        return None

    estimated_tokens = size // CHARS_PER_TOKEN_ESTIMATE
    return (
        jsonify(
            {
                "error": "request_too_large",
                "message": (
                    f"This request assembles to {size:,} characters. "
                    f"At an estimated {CHARS_PER_TOKEN_ESTIMATE} characters "
                    f"per token that is roughly {estimated_tokens:,} tokens, "
                    f"against a stated gateway capacity of "
                    f"{GATEWAY_CONTEXT_TOKENS:,}. The token figure is an "
                    f"estimate, not a measurement — tables and cost data "
                    f"tokenize worse than prose, so the real count is "
                    f"likely higher. Nothing was transmitted — your "
                    f"material did not leave this machine. Detach some "
                    f"documents, or put them in a project workspace, which "
                    f"searches the documents and sends only the passages "
                    f"bearing on your question instead of all of them."
                ),
                "assembled_chars": size,
                "limit_chars": REQUEST_SANITY_LIMIT_CHARS,
                "estimated_tokens": estimated_tokens,
                "estimated_tokens_is_an_estimate": True,
                "gateway_context_tokens": GATEWAY_CONTEXT_TOKENS,
                # Deprecated spellings. They were never bytes; kept so a
                # reader of an older log or an older client is not told
                # the field vanished.
                "assembled_bytes": size,
                "limit_bytes": REQUEST_SANITY_LIMIT_CHARS,
            }
        ),
        413,
    )


def _refuse_while_reading(
    conversation: Conversation,
) -> tuple[Response, int] | None:
    """Refuse a question whose file is still being read, or return ``None``.

    Answered now, it would be answered without the file, and nothing in the
    answer would say so. The page says the same sentence itself, for the
    files of a drop this server has not been sent yet: ``stillReading`` in
    ``chat.js``.
    """
    names = list(conversation.reading.values())
    if not names:
        return None

    if len(names) == 1:
        listed, verb, them, files = names[0], "is", "it", "file is"
    else:
        # Three and a count: a long drop would fill the screen each time.
        named, more = names[:3], len(names) - 3
        if more > 0:
            named.append(f"{more} more file{'' if more == 1 else 's'}")
        listed = f"{', '.join(named[:-1])} and {named[-1]}"
        verb, them, files = "are", "them", "files are"
    return (
        jsonify(
            {
                "error": "still_reading",
                "files": names,
                "message": (
                    f"Not sent: {listed} {verb} still being read, and the "
                    f"answer would have been given without {them}. Send the "
                    f"question again when the {files} listed under Attached, "
                    f"or ask in a new chat."
                ),
            }
        ),
        409,
    )


def _export_payload(conversation: Conversation, backend: str) -> ConversationExport:
    """Assemble what the export is entitled to state. Nothing more.

    Built here rather than inside a renderer so the three formats
    cannot reach past the contract into application state, and so they
    cannot disagree with each other about the same conversation —
    ``HANDOFF.md §8.1o``'s drift, which is what two surfaces answering
    one question from two methods always becomes.

    **Every attachment is listed, including the ones that yielded
    nothing.** An export that silently omitted an empty extraction
    would let a reader conclude a document informed an answer when the
    model never saw a word of it.
    """
    attachments = tuple(
        ExportAttachment(
            filename=item.filename,
            kind=item.kind,
            byte_size=item.byte_size,
            sha256=item.sha256,
            section_count=item.document.section_count,
            is_empty=item.document.is_empty,
            warnings=tuple(item.document.warnings),
        )
        for item in conversation.attached()
    )

    notes: list[str] = []
    for item in attachments:
        for warning in item.warnings:
            notes.append(f"{item.filename}: {warning}")

    project = _project_summary(conversation)
    return ConversationExport(
        title=conversation.title,
        conversation_id=conversation.conversation_id,
        exported_at=datetime.now(UTC).isoformat(timespec="seconds"),
        classification=_effective_classification(conversation),
        backend=backend,
        turns=tuple(
            ExportTurn(
                role=str(message.role),
                content=message.with_note,
                timestamp=message.timestamp,
                answered_by=message.answered_by,
            )
            for message in conversation.messages
        ),
        attachments=attachments,
        project=(
            f"{project['name']} ({str(project['classification']).upper()})"
            if project
            else None
        ),
        notes=tuple(notes),
    )


def _export_filename(conversation: Conversation, fmt: str) -> str:
    """A safe, recognisable download name.

    The title is analyst-authored and may be CUI, but it is also the
    only thing that makes a downloaded file findable later. Reduced to
    filesystem-safe characters rather than replaced with an opaque id.
    """
    stem = "".join(
        character if character.isalnum() or character in " -_" else "-"
        for character in conversation.title
    ).strip() or "conversation"
    return f"{stem[:80]}.{fmt}"


@chat_bp.get("/chat/conversations/<conversation_id>/export/<fmt>")
def export_conversation(conversation_id: str, fmt: str):
    """Stream the conversation as DOCX, XLSX or PDF.

    **Streamed, never stored.** Per ``cui-compliance-constraints §2c``
    an exported document is CUI and must not reach the git index; the
    section's own enforcement assumes an output directory to ignore.
    Writing no file at all is the stronger form of the same control —
    the only copy is the one the analyst saves.
    """
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()

    if fmt.lower() not in SUPPORTED_FORMATS:
        return (
            jsonify(
                {
                    "error": "unsupported_format",
                    "message": (
                        f"No exporter for {fmt!r}. Supported: "
                        f"{', '.join(SUPPORTED_FORMATS)}."
                    ),
                }
            ),
            400,
        )

    if not conversation.messages:
        return (
            jsonify(
                {
                    "error": "empty_conversation",
                    "message": (
                        "This conversation has no messages yet, so there is "
                        "nothing to export."
                    ),
                }
            ),
            409,
        )

    gateway_id = session.get(GATEWAY_ID_KEY)
    model = session.get(GATEWAY_MODEL_KEY)
    selected = f"{gateway_id} / {model}" if gateway_id and model else "local backend"
    # Whoever did answer, and not whoever is selected now: the model can have
    # been changed since.
    answered = dict.fromkeys(
        m.answered_by for m in conversation.messages if m.answered_by
    )
    backend = ", ".join(answered) or selected

    try:
        payload, media_type = render_export(
            fmt.lower(), _export_payload(conversation, backend)
        )
    except ExporterUnavailableError as exc:
        return jsonify({"error": "exporter_unavailable", "message": str(exc)}), 503
    except ExportError as exc:
        return jsonify({"error": "export_failed", "message": str(exc)}), 400

    return Response(
        payload,
        mimetype=media_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{_export_filename(conversation, fmt.lower())}"'
            ),
            "Content-Length": str(len(payload)),
            "Cache-Control": "no-store",
        },
    )


def _backend_label(client: object) -> str:
    """Name the backend that answered, for a message the analyst reads.

    **Written because its absence cost an investigation.** Only
    :class:`~app.ai.gateway_client.GatewayClient` writes to the egress
    log; the local path is localhost traffic and correctly logs nothing.
    So an empty audit trail means "no *remote* request", not "no
    request" — and on 2026-09-22 that difference was read the wrong way
    round for an hour. A turn that fails now names its own destination
    rather than leaving it to be inferred from a log that was never
    going to mention it.

    Metadata only: a class name, a gateway id, a model id. §2d.
    """
    name = type(client).__name__
    gateway = getattr(client, "gateway", None)
    model = getattr(client, "model", None)
    if gateway is not None and model:
        return f"{getattr(gateway, 'id', name)} / {model}"
    if model:
        return f"{name} / {model}"
    return name


CUT_SHORT = frozenset({"length", "max_tokens"})
"""The words a backend uses for an answer that reached its length limit."""

WHOLE = frozenset({None, "stop", "stop_sequence", "end_turn", "eos", "eos_token"})
"""Those for one that the model ended itself. Any other word means that
something else ended it, such as a filter."""


@chat_bp.post("/chat/conversations/<conversation_id>/stop")
def stop_answer(conversation_id: str) -> tuple[Response, int]:
    """End one answer. What has arrived of it is kept.

    Said to the server, and not by hanging up. A question sent right after
    would otherwise overtake the answer it follows, which is stored only once
    the server has noticed. This way that answer's stream ends as every other
    does, with ``done``, after it has been stored.
    """
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()
    body = request.get_json(silent=True)
    question_id = body.get("question_id") if isinstance(body, dict) else None
    if not isinstance(question_id, str) or not question_id:
        return (
            jsonify({"error": "bad_request", "message": "question_id is required."}),
            400,
        )
    conversation.stopped.add(question_id)
    return jsonify({"stopping": question_id}), 202


@chat_bp.post("/chat/conversations/<conversation_id>/messages")
def send_message(conversation_id: str):
    """Append a user turn and stream the assistant's reply as SSE.

    The gate is resolved before the stream opens so a refusal is an HTTP
    409 rather than an error frame inside a 200 the browser is already
    rendering.
    """
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return (
            jsonify({"error": "invalid_body", "message": "JSON object required."}),
            400,
        )

    content = body.get("content")
    if not isinstance(content, str) or not content.strip():
        return (
            jsonify(
                {"error": "empty_message", "message": "content must be non-empty."}
            ),
            400,
        )

    # The one the page shows beside the box. What it saved in the session can
    # still be on its way when the question is sent.
    model = body.get("model") or session.get(GATEWAY_MODEL_KEY)
    question_id = body.get("question_id") or uuid.uuid4().hex
    if not isinstance(model, str | None) or not isinstance(question_id, str):
        return (
            jsonify(
                {
                    "error": "invalid_body",
                    "message": "model and question_id must be strings.",
                }
            ),
            400,
        )

    # Before the gate, so that a question about to be sent again leaves
    # nothing behind: no turn, no client, no line in the audit trail.
    too_early = _refuse_while_reading(conversation)
    if too_early is not None:
        return too_early

    # The gate is given every classification bearing on this request,
    # not just the session's. See _effective_classification: a
    # workspace's text is about to be transmitted, so its marking
    # binds the destination exactly as the session's does.
    classification = _effective_classification(conversation)
    gateway_id = session.get(GATEWAY_ID_KEY)
    api_key = (
        _credential_store().get(_session_id(), gateway_id) if gateway_id else None
    )

    attested = bool(session.get(GATEWAY_ATTESTED_KEY, False))
    try:
        client = select_client(
            classification,
            gateway_id=gateway_id,
            operator_attested=attested,
            api_key=api_key,
            model=model,
            # The audit trail is not optional on this path. Since the
            # 2026-09-22 ruling downgraded the registry's ATO fields
            # from a halt to an advisory, this log is the control that
            # replaced them: it records every transmission and every
            # refusal. Removing it does not merely lose visibility, it
            # leaves the loosened gate guarding nothing.
            egress=EgressContext(
                log=default_log(),
                session_id=_session_id(),
                classification=classification,
                operator_attested=attested,
            ),
        )
    except CuiViolationError as exc:
        return jsonify({"error": "gate_refused", "message": str(exc)}), 409

    project_id = conversation.project_id
    provider = None
    if project_id:
        # Bound here, not inside the stream: the store is resolved from
        # the request context and the retrieval must happen before the
        # response opens, alongside the gate.
        store = _project_store()
        message_text = content.strip()

        def provider(budget: int) -> str:
            return render_context(store, project_id, message_text, budget)

    # In the conversation before the request is put together: it is the last
    # turn in it, and a page opened during a long search has to show it.
    question = conversation.append(
        Message(
            role=Role.USER,
            content=content.strip(),
            attachment_ids=tuple(conversation.attachments),
            question_id=question_id,
        )
    )
    asked_at = time.monotonic()
    going_out = False
    try:
        wire = conversation.build_wire_messages(
            system_prompt=SYSTEM_PROMPT, project_context_provider=provider
        )
        oversize = _refuse_if_impossible(wire)
        if oversize is not None:
            return oversize
        going_out = True
    finally:
        # Left in, it would go a second time with the next question.
        if not going_out:
            conversation.withdraw(question)

    def stream() -> Iterator[str]:
        collected: list[str] = []
        reasoning_chars = 0
        failed = False
        # Until it is known better: whatever ends this without a word, the
        # answer is not whole.
        ending = Ending.CUT_OFF
        try:
            # Unconditional. This used to probe hasattr(client, "chat")
            # and fall back to generate(user_message.content), which
            # discarded the system prompt, the attachments, the project
            # workspace and the transcript on every backend except the
            # remote gateway — silently, and only on the paths CUI work
            # actually uses. chat() is now part of AIClient with a
            # flattening default, so there is nothing to probe.
            #
            # chat_events (inside listen), not chat: a reasoning model
            # deliberates for minutes before its first answer token, and a
            # surface that cannot see those frames renders "thinking hard"
            # and "dead" identically. Reasoning is shown, never collected —
            # it is not the answer and must not enter the transcript.
            #
            # An empty frame in every silence. Writing it is the only way to
            # learn that the page is gone, and the first one tells the page
            # that its question has arrived.
            yield _SILENCE
            if question_id in conversation.stopped:
                ending = Ending.STOPPED
            else:
                with closing(listen(client, wire)) as events:
                    for event in events:
                        if question_id in conversation.stopped:
                            ending = Ending.STOPPED
                            break
                        if event is None:
                            yield _SILENCE
                            continue
                        kind, text = event
                        if kind == "content":
                            collected.append(text)
                            yield _sse("delta", {"content": text})
                        else:
                            reasoning_chars += len(text)
                            yield _sse("thinking", {"characters": reasoning_chars})
                    else:
                        if client.finish_reason in CUT_SHORT:
                            ending = Ending.TOO_LONG
                        elif client.finish_reason not in WHOLE:
                            ending = Ending.ENDED_EARLY
                        else:
                            ending = Ending.COMPLETE if collected else Ending.FAILED
        except RuntimeError as exc:
            # Surfaced inside the stream because headers are already
            # sent. The partial reply is still recorded below: a
            # transcript that silently drops a failed turn hides what
            # was asked.
            ending, failed = Ending.FAILED, True
            yield _sse("error", {"message": str(exc)})
        except Exception as exc:  # noqa: BLE001
            # **Everything else, and the class name only.** Until
            # 2026-09-22 this clause did not exist: a client raising
            # anything but RuntimeError escaped the generator, Flask
            # closed the socket mid-stream, and the analyst got a blank
            # bubble with no error — measured, reproducible, and one of
            # five ways this route could answer with silence.
            #
            # str(exc) is deliberately NOT sent. A RuntimeError from a
            # client is a message that client wrote for an operator to
            # read; an arbitrary exception is not, and per §2d its text
            # may carry a fragment of the material being analysed.
            ending, failed = Ending.FAILED, True
            yield _sse(
                "error",
                {
                    "message": (
                        f"{_backend_label(client)} failed with an "
                        f"unexpected {type(exc).__name__}. Nothing further was "
                        f"received. This is a defect in the tool, not in "
                        f"your question — the error class is recorded in "
                        f"the server log."
                    )
                },
            )
        finally:
            # Recording the answer belongs here so it happens even when the
            # browser disconnects mid-stream. Yielding here would not work:
            # during GeneratorExit a yield from a finally block raises
            # "generator ignored GeneratorExit", so the terminal frame is
            # emitted after the try instead, on the paths that can still
            # write to the socket.
            #
            # With nothing collected as well. The question is in the
            # conversation, and would stand there without a word about it.
            conversation.stopped.discard(question_id)
            answer = conversation.append(
                Message(
                    role=Role.ASSISTANT,
                    content="".join(collected),
                    question_id=question_id,
                    answered_by=_backend_label(client),
                    seconds=round(time.monotonic() - asked_at, 1),
                    ending=ending,
                )
            )

        if not collected and ending is not Ending.STOPPED and not failed:
            # **A completed stream that produced no answer.** Measured
            # 2026-09-22: a gateway answering 200 with frames this tool
            # cannot read emits `done` alone, and the browser renders an
            # empty assistant bubble — no text, no error, nothing to
            # report and nothing to act on. An empty answer is always a
            # defect somewhere; saying so is the minimum.
            yield _sse(
                "error",
                {
                    "message": (
                        f"{_backend_label(client)} completed without returning any "
                        "answer text"
                        + (
                            f", after {reasoning_chars:,} characters of "
                            f"reasoning. The model deliberated and never "
                            f"concluded — a shorter question, or fewer "
                            f"documents, is the usual fix."
                            if reasoning_chars
                            else ". Nothing was received to display. "
                            "Check the egress log for the status code "
                            "and byte count of this request."
                        )
                    )
                },
            )

        yield _sse(
            "done",
            {
                "conversation_id": conversation.conversation_id,
                "title": conversation.title,
                "message_count": len(conversation.messages),
                "answer": _message_payload(answer),
            },
        )

    return Response(
        stream(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
