"""Shared Stealth client operations."""

from threading import Lock

# Search results are read through a separate call to FindItem/GetFindedList.
# Keep both calls together even when a background helper searches the backpack.
search_lock = Lock()
