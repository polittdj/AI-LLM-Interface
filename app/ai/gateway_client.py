"""OpenAI-compatible client for an accredited remote AI gateway.

Per cui-compliance-constraints §2b this is the only client permitted to
carry CUI off the workstation, and only to an endpoint that
:mod:`app.ai.gateway_registry` has authorized. The constructor accepts an
:class:`~app.ai.gateway_registry.ApprovedGateway` instance rather than a
URL string: a caller holding only a hostname cannot build one of these,
so the accreditation boundary is enforced by the type system rather than
by a convention someone can forget.

Wire format is the OpenAI chat-completions API (``POST
/v1/chat/completions``, SSE streaming, ``Authorization: Bearer``), which
is what LiteLLM, vLLM, TGI, LM Studio, and Azure OpenAI all speak.

Per §2d this module records metadata only — counts, durations, error
classes, and outcomes — and never content. The API key is never written
to the audit trail, never included in an exception message, and never
returned by any accessor; the closest anything comes is
:meth:`key_fingerprint`, which reports length and prefix only, for
diagnosing a credential mismatch without disclosing the credential.

When an :class:`~app.ai.egress_log.EgressContext` is supplied, every
transmission is recorded by the client itself rather than by its
callers. An audit trail that depends on each call site opting in has
gaps exactly where somebody was in a hurry.
"""

from __future__ import annotations

import http.client
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Sequence

from app.ai.base import AIClient
from app.ai.egress_log import EgressContext, EgressRecord, Operation, Outcome
from app.ai.gateway_registry import ApprovedGateway

AVAILABILITY_TIMEOUT_SECONDS = 10.0
DEFAULT_GENERATE_TIMEOUT_SECONDS = 3600.0
DEFAULT_MAX_TOKENS = 131072

_SSE_DATA_PREFIX = "data:"
_SSE_TERMINATOR = "[DONE]"

_REASONING_KEYS = ("reasoning_content", "reasoning", "thinking")
"""Delta fields carrying a thinking model's deliberation.

Three names because three shims use three names and none of them is in
the OpenAI specification. Ordered most to least common; the first
present wins, so a payload carrying two does not emit the same text
twice.
"""


class _ByteCounter:
    """Pass-through line iterator that tallies raw bytes read.

    Wraps the HTTP response so the audit trail can report how much came
    back without the decoded text ever being retained. The counter holds
    a running integer and nothing else — there is no buffer here that
    could end up carrying response content. ``ended`` says whether the
    stream announced its own end.
    """

    __slots__ = ("_source", "ended", "total")

    def __init__(self, source: Iterator[bytes]) -> None:
        self._source = source
        self.total = 0
        self.ended = False

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._source:
            self.total += len(chunk)
            if chunk.strip().endswith(_SSE_TERMINATOR.encode()):
                self.ended = True
            yield chunk


class GatewayClient(AIClient):
    """AIClient backed by an accredited OpenAI-compatible remote gateway.

    Construction makes no network calls, matching
    :class:`~app.ai.ollama_client.OllamaClient`. The first traffic occurs
    in :meth:`is_available` or :meth:`generate`.
    """

    def __init__(
        self,
        gateway: ApprovedGateway,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float = DEFAULT_GENERATE_TIMEOUT_SECONDS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        egress: EgressContext | None = None,
    ) -> None:
        self._gateway = gateway
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_tokens = max_tokens
        self._egress = egress
        self._abandon: Callable[[], None] | None = None
        self.content_deltas = 0
        """Answer-text deltas seen on the most recent stream."""
        self.reasoning_deltas = 0
        """Thinking deltas seen on the most recent stream.

        Non-zero with :attr:`content_deltas` at zero is the signature of
        a model that deliberated and never answered — which the analyst
        must be told, because on screen it is indistinguishable from a
        gateway that said nothing at all.
        """

    def _record(
        self,
        operation: Operation,
        outcome: Outcome,
        *,
        request_bytes: int = 0,
        response_bytes: int = 0,
        duration_ms: int = 0,
        status_code: int | None = None,
        error_class: str | None = None,
    ) -> None:
        """Append one audit record, when an egress context is configured.

        Metadata only. There is no parameter here through which prompt
        or response text could be passed, by design — see
        :mod:`app.ai.egress_log`.
        """
        if self._egress is None:
            return
        self._egress.log.record(
            EgressRecord.now(
                operation=operation,
                outcome=outcome,
                gateway_id=self._gateway.id,
                base_url=self._gateway.base_url,
                classification=self._egress.classification,
                model=self._model,
                session_id=self._egress.session_id,
                operator_attested=self._egress.operator_attested,
                ato_reference=self._egress.ato_reference
                or self._gateway.ato_reference,
                request_bytes=request_bytes,
                response_bytes=response_bytes,
                duration_ms=duration_ms,
                status_code=status_code,
                error_class=error_class,
            )
        )

    @property
    def gateway(self) -> ApprovedGateway:
        return self._gateway

    @property
    def model(self) -> str:
        return self._model

    @property
    def endpoint(self) -> str:
        """Base URL of the accredited gateway. Never includes credentials."""
        return self._gateway.base_url

    def key_fingerprint(self) -> str:
        """Non-disclosing description of the configured credential.

        Reports the prefix and length only, so an operator can tell a
        gateway credential from a pasted placeholder without the key
        appearing in a screenshot, a log, or a support ticket.
        """
        prefix = self._api_key[:3]
        return f"{prefix}… ({len(self._api_key)} characters)"

    def _headers(self) -> dict[str, str]:
        """Request headers. The key travels only in Authorization."""
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

    def is_available(self) -> bool:
        """Probe ``GET /v1/models``. True iff the gateway answers 2xx.

        Never raises; any transport error, timeout, or non-2xx status
        returns False. Per §2f the caller decides policy on False — this
        method only reports reachability.
        """
        request = urllib.request.Request(
            self._gateway.models_url,
            headers={"Authorization": f"Bearer {self._api_key}"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(
                request, timeout=AVAILABILITY_TIMEOUT_SECONDS
            ) as response:
                return 200 <= response.status < 300
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
            return False

    def list_models(self) -> tuple[str, ...]:
        """Return the model ids this credential is entitled to use.

        Backs the settings UI's model picker. Populating that picker from
        the gateway, rather than from a hardcoded list, is what keeps a
        local Ollama model name from appearing as a remote-gateway option.
        Raises RuntimeError on transport failure so the caller can render
        the reason instead of an empty dropdown.
        """
        request = urllib.request.Request(
            self._gateway.models_url,
            headers={"Authorization": f"Bearer {self._api_key}"},
            method="GET",
        )
        started = time.monotonic()

        def elapsed_ms() -> int:
            return int((time.monotonic() - started) * 1000)

        try:
            with urllib.request.urlopen(
                request, timeout=AVAILABILITY_TIMEOUT_SECONDS
            ) as response:
                raw = response.read()
                document = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            self._record(
                Operation.LIST_MODELS,
                Outcome.HTTP_ERROR,
                duration_ms=elapsed_ms(),
                status_code=exc.code,
                error_class=type(exc).__name__,
            )
            raise RuntimeError(self._describe_http_error(exc)) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self._record(
                Operation.LIST_MODELS,
                Outcome.TRANSPORT_ERROR,
                duration_ms=elapsed_ms(),
                error_class=type(exc).__name__,
            )
            raise RuntimeError(
                f"Gateway transport error contacting {self._gateway.id}: "
                f"{type(exc).__name__}"
            ) from exc

        self._record(
            Operation.LIST_MODELS,
            Outcome.OK,
            response_bytes=len(raw),
            duration_ms=elapsed_ms(),
            status_code=200,
        )

        entries = document.get("data") or ()
        return tuple(str(entry["id"]) for entry in entries if "id" in entry)

    def _describe_http_error(
        self, exc: urllib.error.HTTPError, request_bytes: int | None = None
    ) -> str:
        """Render an upstream HTTP error with the gateway's own reason.

        A bare "HTTP 401" sends the operator to debug their network. The
        gateway's response body usually says precisely what is wrong with
        the credential, so it is surfaced verbatim alongside a
        non-disclosing fingerprint of the key actually sent.

        **Oversize is called out by name.** Since the 2026-09-22 ruling
        uncapped the attachment and transcript budgets
        (:data:`app.chat.conversation.DEFAULT_ATTACHMENT_BUDGET_CHARS`),
        the prompt is no longer trimmed to fit, so a large workspace or
        a handful of big workbooks can exceed what the endpoint accepts.
        That arrives as a plain 4xx, and an analyst mid-analysis has no
        way to connect "HTTP 400" to "your spreadsheets were too big".
        Naming it, with the actual request size, is the whole mitigation
        for the trade that ruling accepted.
        """
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()
        except Exception:  # noqa: BLE001 - diagnostics must never mask the error
            body = ""

        reason = f' (gateway said: "{body[:400]}")' if body else ""
        message = (
            f"Gateway {self._gateway.id} returned HTTP {exc.code}{reason}. "
            f"Key sent: {self.key_fingerprint()}."
        )

        if self._looks_oversized(exc.code, body):
            size = (
                f"{request_bytes:,} bytes "
                f"(~{request_bytes // 1024:,} KB) were sent. "
                if request_bytes
                else ""
            )
            message += (
                f" THIS LOOKS LIKE AN OVERSIZED REQUEST. {size}"
                f"Attachment and transcript budgets are uncapped on this "
                f"build, so the whole of every attached document and the "
                f"whole workspace are sent rather than a trimmed excerpt. "
                f"Detach some files, select a smaller workspace, or set "
                f"DEFAULT_ATTACHMENT_BUDGET_CHARS in "
                f"app/chat/conversation.py back to a number."
            )

        return message

    @staticmethod
    def _looks_oversized(status: int, body: str) -> bool:
        """Is this 4xx the endpoint refusing an over-long prompt?

        413 is unambiguous. The OpenAI wire format instead answers 400
        or 422 with the reason in the body, so the phrasing is matched
        too — deliberately several phrasings, because the wording is the
        endpoint's and not a standard. A false positive costs one extra
        sentence of advice; a false negative costs the analyst the only
        clue they had.
        """
        if status == 413:
            return True
        if status not in (400, 422):
            return False
        lowered = body.lower()
        return any(
            marker in lowered
            for marker in (
                "context_length",
                "context length",
                "maximum context",
                "too many tokens",
                "token limit",
                "too large",
                "too long",
                "reduce the length",
                "request entity too large",
            )
        )

    def generate(self, prompt: str) -> Iterator[str]:
        """Stream assistant tokens for a single-turn prompt.

        The prompt MUST already be sanitized per §2a where the session's
        classification requires it; this client does not sanitize.
        """
        yield from self.chat([{"role": "user", "content": prompt}])

    def chat(self, messages: Sequence[dict[str, str]]) -> Iterator[str]:
        """Stream assistant answer text for a multi-turn message list.

        Answer text only. A reasoning model's deliberation is dropped
        here on purpose: it is not the answer, and a caller that
        appended it to one would be recording the model's scratch work
        as a finding. Callers that want to *show* that the model is
        thinking use :meth:`chat_events`.
        """
        for kind, text in self.chat_events(messages):
            if kind == "content":
                yield text

    def chat_events(
        self, messages: Sequence[dict[str, str]]
    ) -> Iterator[tuple[str, str]]:
        """Stream ``(kind, text)`` pairs; see :meth:`app.ai.base.AIClient.chat_events`.

        Raises RuntimeError on any transport or protocol failure so the
        caller can map it to an explicit halt per §2f — the client never
        degrades to a non-streaming call or to a different backend.

        :attr:`content_deltas` and :attr:`reasoning_deltas` are updated
        as the stream runs, so a caller that received no answer can say
        *why* it received none — a gateway that deliberated and never
        concluded reads identically to a dead socket without them.
        """
        payload = json.dumps(
            {
                "model": self._model,
                "messages": list(messages),
                "stream": True,
                "max_tokens": self._max_tokens,
            }
        ).encode("utf-8")

        request = urllib.request.Request(
            self._gateway.chat_completions_url,
            data=payload,
            headers=self._headers(),
            method="POST",
        )

        started = time.monotonic()
        counter = _ByteCounter(iter(()))
        # Per stream, not cumulative: a caller asking "did this turn
        # produce an answer" must not be told yes because the previous
        # one did.
        self.content_deltas = 0
        self.reasoning_deltas = 0
        self.finish_reason = None
        outcome = Outcome.TRANSPORT_ERROR
        status: int | None = None
        error_class: str | None = None
        once = threading.Lock()

        def record(
            outcome: Outcome, status: int | None, error_class: str | None
        ) -> None:
            if not once.acquire(blocking=False):
                return
            self._record(
                Operation.CHAT,
                outcome,
                request_bytes=len(payload),
                response_bytes=counter.total,
                duration_ms=int((time.monotonic() - started) * 1000),
                status_code=status,
                error_class=error_class,
            )

        # The request was sent, whatever comes of it, so this is a completed
        # transmission for audit purposes, annotated so the short response
        # count is not read as a truncated reply.
        self._abandon = lambda: record(Outcome.OK, None, "ConsumerAbandoned")

        try:
            with urllib.request.urlopen(request, timeout=self._timeout_seconds) as response:
                counter = _ByteCounter(response)
                for kind, text in self._iter_sse_events(counter):
                    if kind == "finish":
                        self.finish_reason = text
                        continue
                    if kind == "content":
                        self.content_deltas += 1
                    else:
                        self.reasoning_deltas += 1
                    yield (kind, text)
            if not (counter.ended or self.finish_reason):
                # It simply stopped, and what has arrived reads like a whole
                # answer.
                error_class = "EndedEarly"
                raise RuntimeError(
                    f"The connection to gateway {self._gateway.id} ended before the "
                    f"answer did. What has arrived of it is kept."
                )
            outcome, status = Outcome.OK, 200
        except urllib.error.HTTPError as exc:
            outcome, status, error_class = (
                Outcome.HTTP_ERROR,
                exc.code,
                type(exc).__name__,
            )
            raise RuntimeError(
                self._describe_http_error(exc, request_bytes=len(payload))
            ) from exc
        except (http.client.HTTPException, TimeoutError, OSError) as exc:
            outcome, error_class = Outcome.TRANSPORT_ERROR, type(exc).__name__
            raise RuntimeError(
                f"Gateway transport error contacting {self._gateway.id}: "
                f"{type(exc).__name__}"
            ) from exc
        except GeneratorExit:
            # The consumer stopped reading part-way. See ``_abandon``.
            outcome, error_class = Outcome.OK, "ConsumerAbandoned"
            raise
        finally:
            record(outcome, status, error_class)

    def give_up(self) -> None:
        """Make the audit record now.

        The thread that streams the answer can be waiting for the next word
        for as long as the timeout, and if the tool were closed in that time
        a question that was sent would be missing from the trail.
        """
        if self._abandon is not None:
            self._abandon()

    @staticmethod
    def _iter_sse_events(response: Iterator[bytes]) -> Iterator[tuple[str, str]]:
        """Yield ``(kind, text)`` from an SSE token stream.

        Tolerates the shape variations real gateways emit: blank
        keep-alive lines, a ``data:`` prefix with or without a following
        space, chunks carrying a role but no content, and a terminal
        ``[DONE]`` sentinel. A malformed chunk is skipped rather than
        aborting a stream that is otherwise delivering tokens.
        """
        for raw in response:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line or not line.startswith(_SSE_DATA_PREFIX):
                continue

            data = line[len(_SSE_DATA_PREFIX) :].strip()
            if data == _SSE_TERMINATOR:
                break
            if not data:
                continue

            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue

            problem = chunk.get("error")
            if problem:
                said = problem.get("message") if isinstance(problem, dict) else problem
                raise RuntimeError(
                    f'The gateway broke off the answer (it said: "{str(said)[:400]}").'
                )

            choices = chunk.get("choices") or ()
            if not choices:
                continue

            delta = choices[0].get("delta") or {}

            content = delta.get("content")
            if content:
                yield ("content", str(content))

            # A reasoning model's deliberation arrives under a field
            # name nobody standardised. Every one of these is in use by
            # an OpenAI-compatible shim in the wild, so all of them are
            # read: the cost of an extra key lookup is nothing, and the
            # cost of missing the only frames a thinking model emits
            # for the first several minutes is a blank screen.
            for key in _REASONING_KEYS:
                reasoning = delta.get(key)
                if reasoning:
                    yield ("reasoning", str(reasoning))
                    break

            finish = choices[0].get("finish_reason")
            if finish:
                yield ("finish", str(finish))
