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
import uuid
from collections.abc import Iterator
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request, session
from werkzeug.datastructures import FileStorage

from app.ai.base import CuiViolationError
from app.ai.router import select_client
from app.chat.conversation import (
    Attachment,
    Conversation,
    ConversationStore,
    Message,
    Role,
    default_store,
    digest_bytes,
)
from app.documents.base import DocumentError, UnsupportedDocumentError
from app.documents.registry import default_registry
from app.routes.ai_settings import (
    GATEWAY_ATTESTED_KEY,
    GATEWAY_ID_KEY,
    GATEWAY_MODEL_KEY,
    _credential_store,
    _session_id,
)

chat_bp = Blueprint("chat", __name__)

SYSTEM_PROMPT = (
    "You are assisting a forensic schedule analyst. Ground every factual "
    "claim in the attached documents or the analyst's own statements, and "
    "cite the section label you took it from. If a figure is not present "
    "in what you were given, say that it is not present rather than "
    "estimating it. Schedule arithmetic — float, critical path, variance — "
    "is computed by the tool's engine, not by you; do not recompute or "
    "override a value the analyst supplies."
)


def _store() -> ConversationStore:
    """Indirection so tests can substitute a store."""
    return default_store()


def _classification() -> str:
    return session.get("classification", "cui")


def _conversation_or_404(conversation_id: str) -> Conversation | None:
    return _store().get(_session_id(), conversation_id)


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
                "messages": [
                    {
                        "role": str(m.role),
                        "content": m.content,
                        "timestamp": m.timestamp,
                        "attachment_ids": list(m.attachment_ids),
                    }
                    for m in conversation.messages
                ],
                "attachments": [
                    a.summary() for a in conversation.attachments.values()
                ],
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


def _extract_upload(upload: FileStorage, scratch_dir: Path) -> tuple[Attachment, None]:
    """Write, extract, then delete. Returns the attachment.

    The temporary file is removed in a ``finally`` so a failed
    extraction cannot leave a CUI file behind on disk.
    """
    payload = upload.read()
    filename = Path(upload.filename or "upload").name
    scratch_dir.mkdir(parents=True, exist_ok=True)
    scratch = scratch_dir / f"{uuid.uuid4().hex}{Path(filename).suffix.lower()}"

    try:
        scratch.write_bytes(payload)
        document = default_registry().extract(scratch)
    finally:
        scratch.unlink(missing_ok=True)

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

    scratch_dir = Path(current_app.config["UPLOAD_ROOT"]) / _session_id()

    try:
        attachment, _ = _extract_upload(upload, scratch_dir)
    except UnsupportedDocumentError as exc:
        return jsonify({"error": "unsupported_format", "message": str(exc)}), 415
    except DocumentError as exc:
        return jsonify({"error": "extraction_failed", "message": str(exc)}), 422

    conversation.attach(attachment)
    return jsonify(attachment.summary()), 201


@chat_bp.delete("/chat/conversations/<conversation_id>/attachments/<attachment_id>")
def remove_attachment(conversation_id: str, attachment_id: str) -> tuple[Response, int]:
    conversation = _conversation_or_404(conversation_id)
    if conversation is None:
        return _not_found()
    if not conversation.detach(attachment_id):
        return jsonify({"error": "not_found", "message": "No such attachment."}), 404
    return jsonify({"deleted": attachment_id}), 200


def _sse(event: str, payload: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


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

    classification = _classification()
    gateway_id = session.get(GATEWAY_ID_KEY)
    api_key = (
        _credential_store().get(_session_id(), gateway_id) if gateway_id else None
    )

    try:
        client = select_client(
            classification,
            gateway_id=gateway_id,
            operator_attested=bool(session.get(GATEWAY_ATTESTED_KEY, False)),
            api_key=api_key,
            model=session.get(GATEWAY_MODEL_KEY),
        )
    except CuiViolationError as exc:
        return jsonify({"error": "gate_refused", "message": str(exc)}), 409

    user_message = conversation.append(
        Message(
            role=Role.USER,
            content=content.strip(),
            attachment_ids=tuple(conversation.attachments),
        )
    )
    wire = conversation.build_wire_messages(system_prompt=SYSTEM_PROMPT)

    def stream() -> Iterator[str]:
        collected: list[str] = []
        try:
            chunks = (
                client.chat(wire)
                if hasattr(client, "chat")
                else client.generate(user_message.content)
            )
            for chunk in chunks:
                collected.append(chunk)
                yield _sse("delta", {"content": chunk})
        except RuntimeError as exc:
            # Surfaced inside the stream because headers are already
            # sent. The partial reply is still recorded below: a
            # transcript that silently drops a failed turn hides what
            # was asked.
            yield _sse("error", {"message": str(exc)})
        finally:
            # Persisting the partial reply belongs here so it happens
            # even when the browser disconnects mid-stream. Yielding
            # here would not: during GeneratorExit a yield from a
            # finally block raises "generator ignored GeneratorExit",
            # so the terminal frame is emitted after the try instead,
            # on the paths that can still write to the socket.
            if collected:
                conversation.append(
                    Message(role=Role.ASSISTANT, content="".join(collected))
                )

        yield _sse(
            "done",
            {
                "conversation_id": conversation.conversation_id,
                "title": conversation.title,
                "message_count": len(conversation.messages),
            },
        )

    return Response(
        stream(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
