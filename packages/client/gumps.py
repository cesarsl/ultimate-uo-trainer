"""Stealth dialog access shared by crafting and tracking."""

from __future__ import annotations

import html
import re

from stealth import (
    GetClilocByID,
    GetGumpButtonsDescription,
    GetGumpFullLines,
    GetGumpsCount,
    GetGumpSerial,
    GetGumpTextLines,
    NumGumpButton,
)

from logger import logger

_READ_ERRORS = (AttributeError, OSError, RuntimeError, TypeError, ValueError)
_TEXT_ROW = re.compile(r"^\s*\d+:\s*(\d+)\s+(\d+)\s+(?:\d+\s+){8}(.*)$")
_BUTTON_ROW = re.compile(
    r"^\s*\d+:\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+"
    r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)"
)
POLL_SECONDS = 0.1
OPEN_TIMEOUT = 3.0
# Without readable serials, a replaced dialog is accepted after this many polls.
_UNIDENTIFIED_POLLS = 4


def count() -> int:
    """Return the current number of open dialogs."""
    return int(GetGumpsCount())


def serial(index: int) -> int:
    """Return the server's identity for one dialog, or 0 when unreadable."""
    try:
        return int(GetGumpSerial(index))
    except ConnectionError:
        raise
    except _READ_ERRORS as exc:
        logger.debug("Could not read gump %d serial: %s", index, exc)
        return 0


def snapshot(total: int | None = None) -> tuple[int, frozenset[int] | None]:
    """Record the open dialogs; serials are None if any cannot be read."""
    total = count() if total is None else total
    found = frozenset(serial(index) for index in range(total))
    return total, None if 0 in found else found


def new_since(before) -> list[int] | None:
    """Return dialogs opened after a snapshot, or None if they cannot be told."""
    seen = before[1]
    if seen is None:
        return None
    current = [serial(index) for index in range(count())]
    if 0 in current:
        return None
    return [index for index, value in enumerate(current) if value not in seen]


def wait_for_last(
    stop_event, timeout: float, *, minimum: int = 1, before=None
) -> int | None:
    """Poll interruptibly for the last dialog, which must be new after ``before``."""
    for poll in range(1, max(1, round(timeout / POLL_SECONDS)) + 1):
        if stop_event.wait(POLL_SECONDS):
            return None
        total = count()
        if total < max(1, minimum):
            continue
        if before is None:
            return total - 1
        previous, seen = before
        current = serial(total - 1) if seen is not None else 0
        if current:
            if current not in seen:
                return total - 1
            continue
        # The count cannot show a replacement, so give it a moment to happen.
        settle = (_UNIDENTIFIED_POLLS - poll) * POLL_SECONDS
        if total <= previous and settle > 0 and stop_event.wait(settle):
            return None
        return total - 1
    return None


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
        except ConnectionError:
            raise
        except _READ_ERRORS as exc:
            logger.debug("Could not read gump %d: %s", index, exc)
    return " ".join(str(line) for line in lines)


def text_lines(index: int) -> tuple[str, ...]:
    """Return the gump's raw text pool for indexed field parsing."""
    try:
        return tuple(str(line) for line in (GetGumpTextLines(index) or ()))
    except ConnectionError:
        raise
    except _READ_ERRORS as exc:
        logger.debug("Could not read gump text lines %d: %s", index, exc)
        return ()


def button_for_label(index: int, label: str) -> int | None:
    """Find a button aligned with a visible XMF text label in the gump."""
    try:
        lines = GetGumpFullLines(index) or ()
        button_lines = GetGumpButtonsDescription(index) or ()
    except ConnectionError:
        raise
    except _READ_ERRORS as exc:
        logger.debug("Could not map gump button label %r: %s", label, exc)
        return None

    wanted = label.casefold()
    text_rows = []
    in_text_rows = False
    for line in lines:
        line = str(line)
        if line.startswith("XmfHTMLGumpColor:"):
            in_text_rows = True
            continue
        if in_text_rows and line.startswith("GumpButtons:"):
            in_text_rows = False
        if not in_text_rows:
            continue
        match = _TEXT_ROW.match(line)
        if not match:
            continue
        text = re.sub(r"<[^>]*>", " ", html.unescape(match.group(3)))
        if wanted in " ".join(text.casefold().split()):
            text_rows.append(int(match.group(2)))

    if not text_rows:
        return None
    buttons = []
    for line in button_lines:
        match = _BUTTON_ROW.match(str(line))
        if match and int(match.group(2)) in text_rows:
            buttons.append(int(match.group(7)))
    return buttons[0] if len(buttons) == 1 else None


def localized_text(cliloc_id: int) -> str:
    """Return localized dialog text or an empty string for unavailable entries."""
    try:
        value = GetClilocByID(cliloc_id, [])
    except ConnectionError:
        raise
    except _READ_ERRORS as exc:
        logger.debug("Could not load cliloc %d: %s", cliloc_id, exc)
        return ""
    return value if isinstance(value, str) else ""
