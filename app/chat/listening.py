"""Hear a model out, and notice when nobody is waiting for it any more.

A model can say nothing for a minute. The thread that waits for its next
word can do nothing else in that time: it does not see that the analyst has
pressed Stop, or that the page is gone. So the waiting is done on a thread of
its own, and whoever listens gets a turn several times a second, whether
anything was said or not.

**What giving up does, and what it does not.** The listener is free at once,
and the client is told (:meth:`AIClient.give_up`), so that the audit trail has
the question without delay. The request itself is closed when the model's next
word arrives, because until then its thread is waiting inside the network
library.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Iterator, Sequence
from contextlib import closing

from app.ai.base import AIClient

TURN_SECONDS = 0.25
"""How long a listener can go without a turn."""

_END = object()


def listen(
    client: AIClient,
    messages: Sequence[dict[str, str]],
    turn_seconds: float = TURN_SECONDS,
) -> Iterator[tuple[str, str] | None]:
    """Yield what ``client.chat_events`` yields, and ``None`` in its silences.

    What the client raises is raised here. Close this to give up.
    """
    said: queue.SimpleQueue = queue.SimpleQueue()
    given_up = threading.Event()

    def hear_out() -> None:
        try:
            with closing(client.chat_events(messages)) as events:
                for event in events:
                    if given_up.is_set():
                        return
                    said.put(event)
        except BaseException as exc:  # noqa: BLE001 - raised again below
            said.put(exc)
        else:
            said.put(_END)

    threading.Thread(target=hear_out, name="model-answer", daemon=True).start()
    try:
        while True:
            try:
                event = said.get(timeout=turn_seconds)
            except queue.Empty:
                yield None
                continue
            if event is _END:
                return
            if isinstance(event, BaseException):
                raise event
            yield event
    finally:
        given_up.set()
        client.give_up()


__all__ = ["TURN_SECONDS", "listen"]
