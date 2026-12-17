"""Mobile searches using the same Stealth result buffer as inventory queries."""

from stealth import FindItem, FindNotoriety, GetFindedList

from packages.client import search_lock


def first_mobile(notoriety: int) -> int:
    """Find the first nearby mobile with the requested notoriety."""
    with search_lock:
        return FindNotoriety(0xFFFF, notoriety) or FindItem()


def mobile_ids(notoriety: int) -> tuple:
    """Snapshot all matching serials before another search starts."""
    with search_lock:
        if FindNotoriety(0xFFFF, notoriety) > 0:
            return tuple(GetFindedList() or ())
        return ()
