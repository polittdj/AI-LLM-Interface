"""Abstract AI client interface and CUI gate for the M12 dual-mode AI backend.

Per cui-compliance-constraints §2a, §2b, §2f, §2g. Concrete clients live in
app/ai/ollama_client.py (default, CUI-safe) and app/ai/claude_client.py
(unclassified opt-in). Construction of ClaudeClient when CUI-safe mode is
active raises CuiViolationError before any HTTP call is made.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterator, Mapping, Sequence


class CuiViolationError(RuntimeError):
    """Raised when a code path attempts to construct or call a cloud-bound
    AI client while CUI-safe mode is active. Per §2b/§2f, the only correct
    response is to halt — never to fall back silently to a different
    backend."""


ROLE_LABELS: dict[str, str] = {
    "system": "System",
    "user": "Analyst",
    "assistant": "Assistant",
}
"""Speaker labels used when flattening a conversation for a
prompt-only backend. ``user`` renders as *Analyst* rather than *User*
because that is what the rest of this tool calls the person operating
it, and a model told who is speaking answers them rather than about
them."""


def flatten_messages(messages: Sequence[Mapping[str, str]]) -> str:
    """Render role-tagged messages as one labelled prompt.

    Used by :meth:`AIClient.chat`'s default implementation so a backend
    exposing only ``generate`` still receives the whole conversation.
    An unrecognised role is labelled with its own name rather than
    dropped: losing a turn is worse than labelling it oddly.
    """
    blocks: list[str] = []
    for message in messages:
        role = str(message.get("role", "")).strip().lower()
        content = str(message.get("content", ""))
        if not content:
            continue
        label = ROLE_LABELS.get(role) or (role.capitalize() if role else "Message")
        blocks.append(f"{label}: {content}")
    return "\n\n".join(blocks)


class AIClient(ABC):
    """Abstract interface for AI narrative-generation clients.

    Concrete implementations (OllamaClient, ClaudeClient) consume only
    pre-computed AnalysisResult payloads (§2a) — never raw ScheduleData.
    """

    finish_reason: str | None = None
    """Why the last answer ended, in the backend's own word, or ``None`` where
    it did not say. ``"length"`` is an answer that was cut off."""

    def give_up(self) -> None:  # noqa: B027 - most backends have nothing to do
        """Nobody waits for the answer any more. Called from another thread,
        which may still be waiting for the next word. After the end of an
        answer it does nothing."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True iff the backend endpoint is reachable and ready.

        Honest availability check; concrete clients do not inspect
        classification themselves — that gating is the router's job.
        """

    @abstractmethod
    def generate(self, prompt: str) -> Iterator[str]:
        """Stream narrative tokens for the given (already-sanitized) prompt.

        The prompt MUST have been processed by app.ai.sanitizer.DataSanitizer
        before reaching this method. Raw task names, WBS labels, and resource
        names must not appear in the prompt string.
        """

    def chat(self, messages: Sequence[Mapping[str, str]]) -> Iterator[str]:
        """Stream a reply to a role-tagged conversation.

        **Part of the contract, with a working default, because the
        alternative was a silent data loss.** The chat route used to
        dispatch on ``hasattr(client, "chat")`` and fall back to
        ``generate(user_message.content)`` — the single latest message,
        with the system prompt, the attached documents, the project
        workspace and the entire transcript computed and then thrown
        away. Only :class:`~app.ai.gateway_client.GatewayClient` defined
        ``chat``, so **every local backend answered from the last
        message alone** and looked like it was working. An analyst asked
        a question about an attached exhibit and got an answer from a
        model that had never seen it.

        A capability probe that silently degrades is the wrong shape for
        that decision. Overriding this is an optimisation — a backend
        with a native role-aware endpoint should use it — but a backend
        that does not override it still receives everything, flattened,
        rather than quietly receiving a fraction.

        The flattening is deliberately legible: each turn is labelled
        with its role, because a model handed concatenated text with no
        speaker boundaries will attribute the analyst's question to
        itself.
        """
        return self.generate(flatten_messages(messages))

    def chat_events(
        self, messages: Sequence[Mapping[str, str]]
    ) -> Iterator[tuple[str, str]]:
        """Stream ``(kind, text)`` pairs for a role-tagged conversation.

        ``kind`` is ``"content"`` for answer text and ``"reasoning"``
        for a thinking model's visible deliberation. A backend that
        does not distinguish the two emits only ``"content"``, which is
        what this default does.

        **Why this exists, and why it is a default rather than a
        probe.** A reasoning model can deliberate for minutes before
        the first answer token. :meth:`chat` yields answer text only —
        correct, because reasoning is not the answer and must never be
        recorded as one — but a surface driven by ``chat`` alone has no
        way to tell "thinking hard" from "dead", and renders both as an
        empty box. That is the failure this pair of methods separates.

        Overriding this is the optimisation; the default keeps every
        existing backend working unchanged. It is deliberately *not* a
        ``hasattr`` probe: see :meth:`chat` for what the last capability
        probe on this class cost.
        """
        for chunk in self.chat(messages):
            yield ("content", chunk)
