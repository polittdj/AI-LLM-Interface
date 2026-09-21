"""Conversation state for the analyst chat surface.

Transcripts and their attachments are CUI: a conversation about a
schedule quotes the schedule. Storage is memory-only and session-scoped
for that reason — see :mod:`app.chat.conversation` for the reasoning
behind each consequence.

This package holds state and renders prompts. It does not decide where a
request may be sent; that remains :mod:`app.ai.router` and
:mod:`app.ai.gateway_registry`.
"""

from __future__ import annotations

from app.chat.conversation import (
    DEFAULT_ATTACHMENT_BUDGET_CHARS,
    DEFAULT_MAX_CONVERSATIONS_PER_SESSION,
    DEFAULT_TITLE,
    DEFAULT_TRANSCRIPT_BUDGET_CHARS,
    Attachment,
    Conversation,
    ConversationStore,
    Message,
    Role,
    default_store,
    digest_bytes,
)

__all__ = [
    "DEFAULT_ATTACHMENT_BUDGET_CHARS",
    "DEFAULT_MAX_CONVERSATIONS_PER_SESSION",
    "DEFAULT_TITLE",
    "DEFAULT_TRANSCRIPT_BUDGET_CHARS",
    "Attachment",
    "Conversation",
    "ConversationStore",
    "Message",
    "Role",
    "default_store",
    "digest_bytes",
]
