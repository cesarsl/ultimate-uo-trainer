"""Queue trainer updates for delivery on the Tk event loop."""

from __future__ import annotations

from collections.abc import Callable
from queue import Empty, SimpleQueue
from typing import Any


class UpdateQueue:
    """Accept worker messages and apply a bounded batch per Tk timer tick."""

    _INTERVAL_MS = 25
    _BATCH_SIZE = 100

    def __init__(self, root, apply: Callable) -> None:
        self._root = root
        self._apply = apply
        self._pending = SimpleQueue()
        self.closed = False

    def post(self, key: str, value: Any = None, **kwargs: Any) -> None:
        """Enqueue a widget change from any thread without calling Tk."""
        if not self.closed:
            self._pending.put((key, value, kwargs))

    def drain(self) -> None:
        """Deliver queued changes in order, yielding to Tk between batches."""
        if self.closed:
            return
        self._root.after(self._INTERVAL_MS, self.drain)
        for _ in range(self._BATCH_SIZE):
            if self.closed:
                break
            try:
                update = self._pending.get_nowait()
            except Empty:
                break
            self._apply(*update)

    def flush(self) -> None:
        """Deliver all currently queued changes on the Tk thread immediately."""
        while not self.closed:
            try:
                update = self._pending.get_nowait()
            except Empty:
                break
            self._apply(*update)

    def close(self) -> None:
        """Stop processing updates when the window closes."""
        self.closed = True


class ElementProxy:
    """Preserve the Element(key).Update(...) interface used by trainer threads."""

    def __init__(self, updates: UpdateQueue, key: str) -> None:
        self._updates = updates
        self._key = key

    def Update(self, value: Any = None, **kwargs: Any) -> None:
        """Queue a thread-safe update for this UI element."""
        self._updates.post(self._key, value, **kwargs)

    update = Update
