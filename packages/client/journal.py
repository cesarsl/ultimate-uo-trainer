"""Read new lines from Stealth's journal without clearing user history."""

from stealth import HighJournal, Journal

from logger import logger

_READ_ERRORS = (AttributeError, OSError, RuntimeError, TypeError, ValueError)
_MAX_LINES = 32


def high_index():
    """Return the newest journal index, or None when Stealth cannot read it."""
    try:
        return int(HighJournal())
    except _READ_ERRORS as exc:
        logger.debug("Could not read the journal index: %s", exc)
        return None


def lines_since(index):
    """Return journal text added after an earlier index."""
    if index is None:
        return ()
    try:
        high = int(HighJournal())
        first = max(index + 1, high - _MAX_LINES + 1)
        return tuple(
            text
            for line_index in range(first, high + 1)
            if (text := Journal(line_index))
        )
    except _READ_ERRORS as exc:
        logger.debug("Could not read new journal lines: %s", exc)
        return ()
