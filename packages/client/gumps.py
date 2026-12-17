"""Stealth dialog access shared by crafting and tracking."""

from __future__ import annotations

from stealth import (
    GetClilocByID,
    GetGumpFullLines,
    GetGumpsCount,
    GetGumpTextLines,
    NumGumpButton,
)

from logger import logger

_READ_ERRORS = (AttributeError, OSError, RuntimeError, TypeError, ValueError)


def count() -> int:
    """Return the current number of open dialogs."""
    return int(GetGumpsCount())


def wait_for_last(stop_event, delay: float, *, minimum: int = 1) -> int | None:
    """Wait interruptibly and reject a missing or unexpectedly closed dialog."""
    if stop_event.wait(delay):
        return None
    total = count()
    return total - 1 if total >= max(1, minimum) else None


def click(index: int, button: int, stop_event) -> bool:
    """Send a button only while running; some clients return no result."""
    if index < 0 or stop_event.is_set():
        return False
    result = NumGumpButton(index, button)
    if result is not None and not result:
        logger.warning("Stealth rejected button %d on gump %d", button, index)
        return False
    return True


def text(index: int) -> str:
    """Read both sources, retaining usable text if one client API fails."""
    lines = []
    for read in (GetGumpFullLines, GetGumpTextLines):
        try:
            lines.extend(read(index) or ())
        except _READ_ERRORS as exc:
            logger.debug("Could not read gump %d: %s", index, exc)
    return " ".join(str(line) for line in lines)


def localized_text(cliloc_id: int) -> str:
    """Return localized dialog text or an empty string for unavailable entries."""
    try:
        value = GetClilocByID(cliloc_id, [])
    except _READ_ERRORS as exc:
        logger.debug("Could not load cliloc %d: %s", cliloc_id, exc)
        return ""
    return value if isinstance(value, str) else ""
