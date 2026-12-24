"""Shared Stealth client operations."""

from threading import Lock

# Search results are read through a separate call to FindItem/GetFindedList.
# Keep both calls together even when a background helper searches the backpack.
search_lock = Lock()


def poll_until(check, *, polls: int, interval: float, stop_event, can_act):
    """Poll ``check()`` up to ``polls`` times until it returns a truthy result."""
    for _ in range(polls):
        if stop_event.wait(interval) or not can_act():
            return None
        result = check()
        if result:
            return result
    return None
