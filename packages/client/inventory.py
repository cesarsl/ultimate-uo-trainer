"""Inventory queries, equipment checks and transfers for Stealth trainers."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from time import sleep
from typing import NamedTuple

from stealth import (
    Backpack,
    FindFullQuantity,
    FindItem,
    FindType,
    FindTypeEx,
    FindTypesArrayEx,
    GetFindedList,
    GetParent,
    GetQuantity,
    GetTooltipRec,
    GetType,
    LhandLayer,
    MoveItem,
    ObjAtLayer,
    RhandLayer,
)

from logger import log_event, logger
from packages.client import search_lock

ANY = 0xFFFF
# Back-to-back scans can share one bad read. Believe a loss only after this long.
SCAN_CONFIRM_SECONDS = 1.0
_WEIGHT_CLILOCS = (1072788, 1072789)  # Weight: ~1_WEIGHT~ stone(s)
_STALE_ITEM = (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError)

_moves = threading.local()  # Each training run owns one thread.


class Stack(NamedTuple):
    """Snapshot of a stack at search time, before any moves or merges."""

    serial: int
    graphic: int
    quantity: int


def find_type(graphic: int, *, container=None, hue=None) -> int:
    """Find one item, defaulting to the backpack; hue searches include sub-bags."""
    if container is None:
        container = Backpack()
    with search_lock:
        if hue is None:
            return FindType(graphic, container) or FindItem()
        return FindTypeEx(graphic, hue, container, True) or FindItem()


def find_first(graphics, *, container=None, exclude=(), fallback=False) -> int:
    """Find the first usable item from several graphics, skipping retired tools."""
    graphics = list(graphics)
    if not graphics:
        return 0
    if container is None:
        container = Backpack()
    with search_lock:
        first = FindTypesArrayEx(graphics, [ANY], [container], True)
        if not first and fallback:
            first = FindItem()
        if not first:
            return 0
        if first not in exclude:
            return first
        return next(
            (item for item in GetFindedList() or () if item and item not in exclude),
            0,
        )


def held() -> tuple[int, ...]:
    """Return the items in the right and left hands."""
    return tuple(
        serial
        for layer in (RhandLayer(), LhandLayer())
        if (serial := ObjAtLayer(layer))
    )


def exists(serial: int) -> bool:
    """Report whether Stealth still knows a consumed, sold or moved item."""
    try:
        return int(GetType(serial)) > 0
    except ConnectionError:
        raise
    except _STALE_ITEM:
        return False


def record_field(record, name: str, default=None):
    """Read a field from either a dict or a py_astealth struct record."""
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def tooltip_ids(serial: int) -> frozenset[int]:
    """Return the tooltip's cliloc IDs, or an empty set when it is unreadable."""
    try:
        records = GetTooltipRec(serial) or ()
        return frozenset(int(record_field(record, "Cliloc_ID")) for record in records)
    except ConnectionError:
        raise
    except _STALE_ITEM:
        return frozenset()


def weight(serial: int) -> float | None:
    """Return the tooltip weight in stones, or None when it is not shown."""
    try:
        for record in GetTooltipRec(serial) or ():
            if int(record_field(record, "Cliloc_ID")) in _WEIGHT_CLILOCS:
                return float(record_field(record, "Params")[0])
    except ConnectionError:
        raise
    except (IndexError, *_STALE_ITEM):
        pass
    return None


def equipped(graphics, *, exclude=()) -> int:
    """Return a matching item already held in either hand."""
    for serial in held():
        if serial not in exclude and matches(serial, graphics):
            return serial
    return 0


def matches(serial: int, graphics) -> bool:
    """Treat a depleted tool or stale serial as unavailable."""
    try:
        return int(GetType(serial)) in graphics
    except ConnectionError:
        raise
    except _STALE_ITEM:
        return False


def find_ids(container, graphics=None, *, include_first=False, hue=None):
    """Capture matching serials before another Stealth search replaces the list."""
    if graphics is not None:
        graphics = tuple(graphics)
        if not graphics:
            return ()
    with search_lock:
        if graphics is None:
            first = FindTypeEx(ANY, ANY, container, True)
        elif hue is not None and len(graphics) == 1:
            first = FindTypeEx(graphics[0], hue, container, True)
        else:
            hues = [ANY if hue is None else hue]
            first = FindTypesArrayEx(list(graphics), hues, [container], True)
        found = GetFindedList() or ()
        if include_first and first:
            found = (first, *found)
        ids = tuple(dict.fromkeys(int(item) for item in found if item))
    if logger.isEnabledFor(logging.DEBUG):
        log_event(
            "inventory.scan",
            "Container 0x%X: %d matches",
            container,
            len(ids),
            level=logging.DEBUG,
            container=hex(container),
            matches=len(ids),
            graphics=[hex(item) for item in graphics] if graphics else None,
            hue=hue,
        )
    return ids


def stacks(container, graphics, *, hue=None):
    """Yield live stacks; a split or merge can invalidate a previously seen ID."""
    graphics = tuple(graphics)
    for serial in find_ids(container, graphics, hue=hue):
        try:
            graphic = int(GetType(serial))
            if graphic not in graphics:
                continue
            quantity = int(GetQuantity(serial))
        except ConnectionError:
            raise
        except _STALE_ITEM:
            logger.debug("Skipping stale inventory serial 0x%X", serial)
            continue
        if quantity > 0:
            yield Stack(serial, graphic, quantity)


def count_units(container: int, graphic: int, *, hue=None) -> int:
    """Count units across matching stacks, including those in subcontainers.

    None counts every hue; zero counts only uncoloured stacks.
    """
    with search_lock:
        if not FindTypeEx(graphic, ANY if hue is None else hue, container, True):
            return 0
        return int(FindFullQuantity())


def unconfirmed_moves() -> frozenset:
    """Return the serials this thread moved without seeing the result."""
    return frozenset(getattr(_moves, "unconfirmed", ()))


def settle_move(serial: int) -> None:
    """Record that the caller saw where an unconfirmed move ended up."""
    _moves.unconfirmed = set(unconfirmed_moves()) - {serial}


def forget_unconfirmed_moves() -> None:
    """Start tracking afresh for a new trainer on this thread."""
    _moves.unconfirmed = set()


def move_stack(
    serial: int,
    quantity: int,
    destination: int,
    *,
    stop_event,
    graphic=None,
    can_act: Callable[[], bool] | None = None,
    allow_after_stop: bool = False,
) -> bool:
    """Send one move and wait for its backpack effect, never retrying the move.

    Stack serials may change or disappear on merge. Track the quantity delta on
    the backpack side, even for deposits into a trash barrel. A new craft can
    replace a single deposited item before the next count. Tools without a
    graphic must arrive under their original serial.
    """
    if (
        quantity <= 0
        or not serial
        or not destination
        or (stop_event.is_set() and not allow_after_stop)
    ):
        return False
    backpack = Backpack()
    if not backpack:
        return False
    original_ids = set()
    if graphic is None:
        before = GetParent(serial)
        expected = destination
        check = "parent"
    else:
        before = count_units(backpack, graphic)
        expected = before + (quantity if destination == backpack else -quantity)
        check = "backpack_quantity"
        if expected < 0:
            logger.warning(
                "Only %d units of 0x%X visible before deposit", before, graphic
            )
            return False
        if destination != backpack and quantity == 1 and GetQuantity(serial) == 1:
            original_ids = set(find_ids(backpack, (graphic,)))
    # Inventory scans and drag delays can span a character switch.
    if can_act is not None and not can_act():
        return False
    if stop_event.is_set() and not allow_after_stop:
        return False
    # Until its effect is seen, a sent move is in doubt, even if the call fails.
    earlier = unconfirmed_moves()
    _moves.unconfirmed = {*earlier, serial}
    accepted = bool(MoveItem(serial, quantity, destination, 0, 0, 0))
    log_event(
        "inventory.move",
        "Stealth %s move of %d from stack 0x%X to 0x%X",
        "accepted" if accepted else "rejected",
        quantity,
        serial,
        destination,
        level=logging.INFO if accepted else logging.WARNING,
        serial=hex(serial),
        graphic=hex(graphic) if graphic is not None else None,
        quantity=quantity,
        destination=hex(destination),
        accepted=accepted,
    )
    if not accepted:
        _moves.unconfirmed = set(earlier)
        return False

    # Keep the original drag delay and allow delayed client updates to settle.
    for attempt in range(7):
        delay = 0.3 if attempt == 0 else 0.2
        if allow_after_stop:
            sleep(delay)
        elif stop_event.wait(delay):
            return False
        if can_act is not None and not can_act():
            return False
        observed = (
            GetParent(serial) if graphic is None else count_units(backpack, graphic)
        )
        if observed == expected:
            break
        if observed == before and serial in original_ids:
            # A delayed nonstackable product can mask a successful deposit.
            # Require the exact serial to leave and a replacement to appear.
            current_ids = set(find_ids(backpack, (graphic,)))
            if original_ids - current_ids == {serial} and current_ids - original_ids:
                check = "backpack_serial"
                before = serial in original_ids
                expected = False
                observed = serial in current_ids
                break
    verified = observed == expected
    if verified:
        _moves.unconfirmed = set(earlier)
    log_event(
        "inventory.verified" if verified else "inventory.unconfirmed",
        "Stack 0x%X: %s expected %s, observed %s",
        serial,
        check,
        expected,
        observed,
        level=logging.INFO if verified else logging.WARNING,
        serial=hex(serial),
        destination=hex(destination),
        quantity=quantity,
        graphic=hex(graphic) if graphic is not None else None,
        check=check,
        before=before,
        expected=expected,
        observed=observed,
    )
    return verified
