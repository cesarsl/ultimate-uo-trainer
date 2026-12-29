"""Bulk Unravel for Imbuing: one skill check per dagger in a dedicated bag.

ServUO checks 0-45 skill for low-weight items. Success destroys the dagger and
yields Magical Residue; failure keeps it for another try.
"""

import logging
from time import monotonic

from stealth import Backpack, CancelTarget, GetTooltipRec, IsContainer, UseObject

from logger import log_event
from packages.client import gumps, inventory

BAG_TYPE = 0x0E76
UNRAVEL_BATCH = 20
UNRAVEL_MIN_BATCH = 5
UNRAVEL_MISS_LIMIT = 8
UNRAVEL_EMPTY_LIMIT = 20
# ServUO checks low-weight items from 0 to 45, so they cannot raise skill above.
UNRAVEL_GAIN_LIMIT = 45.0
BAG_RETRY_SECONDS = 60
UNRAVEL_CONTAINER_BUTTON = 10011
_CONFIRM_TITLE = ((1112402, "UNRAVEL MAGIC ITEM CONFIRMATION"),)
DAGGER_TYPES = (0x0F52, 0x0F51)
_IMBUED = 1080418
_EXCEPTIONAL = 1060636
_CRAFTED_BY = 1050043
_DAMAGE_INCREASE = 1060401
_CONTENTS = (1073841, 1072241, 1050044)
_READ_ERRORS = (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError)
# A plain dagger shows only these lines. Anything else marks an item that is
# used up or that the player may want to keep.
PLAIN_DAGGER_CLILOCS = frozenset(
    (
        1023921,  # dagger
        1023922,  # dagger, flipped graphic
        1060403,  # physical damage
        1060639,  # durability
        1061167,  # weapon speed
        1061168,  # weapon damage
        1061169,  # range
        1061170,  # strength requirement
        1061171,  # two-handed weapon
        1061172,  # skill required: swordsmanship
        1061173,  # skill required: mace fighting
        1061174,  # skill required: fencing
        1061824,  # one-handed weapon
        1072788,  # weight, singular
        1072789,  # weight, plural
    )
)
_UNRAVEL_CLILOCS = PLAIN_DAGGER_CLILOCS | {
    _IMBUED,
    _EXCEPTIONAL,
    _CRAFTED_BY,
    _DAMAGE_INCREASE,
}


def tooltip(serial: int) -> dict:
    """Map each tooltip line's cliloc to its parameters; empty if unreadable."""
    try:
        return {
            int(_field(record, "Cliloc_ID")): tuple(_field(record, "Params") or ())
            for record in GetTooltipRec(serial) or ()
        }
    except ConnectionError:
        raise
    except _READ_ERRORS:
        return {}


def _field(record, name):
    if isinstance(record, dict):
        return record.get(name)
    return getattr(record, name, None)


def is_plain_dagger(serial: int) -> bool:
    """Accept only a dagger whose loaded tooltip shows no special property."""
    lines = tooltip(serial)
    return bool(lines) and lines.keys() <= PLAIN_DAGGER_CLILOCS


def is_used_dagger(serial: int) -> bool:
    """Recognize leftovers from any session: imbued with only 1% damage."""
    lines = tooltip(serial)
    damage = lines.get(_DAMAGE_INCREASE) or ("",)
    return (
        _IMBUED in lines
        and _EXCEPTIONAL not in lines
        and str(damage[0]).strip() == "1"
        and lines.keys() <= _UNRAVEL_CLILOCS
    )


def is_unravel_supply(serial: int) -> bool:
    """Accept an imbued or exceptional dagger whose only magic is damage."""
    lines = tooltip(serial)
    return (
        (_IMBUED in lines or _EXCEPTIONAL in lines)
        and _DAMAGE_INCREASE in lines
        and lines.keys() <= _UNRAVEL_CLILOCS
    )


class BulkUnravel:
    """Fill a dedicated backpack bag with spent daggers and unravel it."""

    def __init__(self, window) -> None:
        super().__init__(window)
        self._unravel_bag = 0
        self._unravel_misses = 0
        self._unravel_empty = 0
        self._bag_hint_shown = False
        self._next_bag_check = 0.0
        self._leftovers_checked = False
        self._stored_plain = set()
        self._used_items = set()

    def _bag_is_safe(self, bag: int) -> bool:
        """Unravel destroys contents, so every item must be visible and plain."""
        contents = inventory.find_ids(bag)
        lines = tooltip(bag)
        counts = [lines[code] for code in _CONTENTS if lines.get(code)]
        if not counts or str(counts[0][0]).strip() != str(len(contents)):
            return False
        return all(
            inventory.matches(item, DAGGER_TYPES) and is_unravel_supply(item)
            for item in contents
        )

    def _find_unravel_bag(self) -> int:
        """Return an opened backpack bag whose reported contents are all visible."""
        if (
            self._unravel_bag
            and self._unravel_bag in inventory.find_ids(Backpack(), (BAG_TYPE,))
        ):
            return self._unravel_bag if self._bag_is_safe(self._unravel_bag) else 0
        self._unravel_bag = 0
        for bag in inventory.find_ids(Backpack(), (BAG_TYPE,)):
            if bag == self._resource_container_id or bag == self._output_container_id:
                continue
            # An unopened bag looks empty to Stealth.
            UseObject(bag)
            if self._stop_event.wait(0.5) or not self._can_act():
                return 0
            if self._bag_is_safe(bag):
                self._unravel_bag = bag
                return bag
        return 0

    def _unravel_supplies(self, bag: int, current_item: int) -> list:
        """List loose used daggers, then supplies in the resource container."""
        inside = set(inventory.find_ids(bag, DAGGER_TYPES)) if bag else set()
        skip = {*inside, current_item}
        found = [
            serial
            for serial in inventory.find_ids(Backpack(), DAGGER_TYPES)
            if serial not in skip
            and (
                is_used_dagger(serial)
                or (serial in self._used_items and is_unravel_supply(serial))
            )
        ]
        source = self._resource_container_id
        if source and source != Backpack() and IsContainer(source):
            # Plain daggers stay plain while stored; read their tooltips once.
            skip.update(found, self._stored_plain)
            for serial in inventory.find_ids(source, DAGGER_TYPES):
                if len(found) >= UNRAVEL_BATCH:
                    break
                if serial in skip:
                    continue
                if is_unravel_supply(serial):
                    found.append(serial)
                elif is_plain_dagger(serial):
                    self._stored_plain.add(serial)
        return found

    def _try_unravel(self, current_item: int, minimum: int) -> bool:
        """Unravel the bag once; return whether this tick was spent doing so.

        Each pass destroys only the daggers whose check succeeds, so a started
        bag is unraveled every tick until it is empty or can no longer raise skill.
        """
        if (
            self._effective >= UNRAVEL_GAIN_LIMIT
            or self._unravel_misses >= UNRAVEL_MISS_LIMIT
            or self._unravel_empty >= UNRAVEL_EMPTY_LIMIT
            or monotonic() < self._next_bag_check
        ):
            return False
        if not self._leftovers_checked:
            # An earlier session may have stopped with daggers still in the bag.
            self._leftovers_checked = True
            self._find_unravel_bag()
            if self._stop_event.is_set():
                return False
        bag = self._unravel_bag
        held = len(inventory.find_ids(bag, DAGGER_TYPES)) if bag else 0
        supplies = self._unravel_supplies(bag, current_item)
        if not held and len(supplies) < minimum:
            return False
        bag = self._find_unravel_bag()
        if self._stop_event.is_set():
            return False
        if not bag:
            self._next_bag_check = monotonic() + BAG_RETRY_SECONDS
            if not self._bag_hint_shown:
                self._bag_hint_shown = True
                self._set_running_status(
                    f"{self._skill}: put an empty bag in your backpack to unravel "
                    f"used daggers; it can raise skill below {UNRAVEL_GAIN_LIMIT:g}"
                )
            return False
        held = len(inventory.find_ids(bag, DAGGER_TYPES))
        for serial in supplies[: max(0, UNRAVEL_BATCH - held)]:
            if not inventory.move_stack(
                serial, 1, bag, stop_event=self._stop_event, can_act=self._can_act
            ):
                break
        if self._stop_event.is_set() or not self._can_act():
            return False
        # Look again: the player may have added something while daggers moved.
        before = len(inventory.find_ids(bag))
        if not before or not self._bag_is_safe(bag):
            return False
        self._set_running_status(
            f"{self._skill}: unraveling {before} dagger(s) for skill gains "
            f"(possible below {UNRAVEL_GAIN_LIMIT:g} skill)"
        )
        self._unravel_misses += 1
        if self._send_unravel(bag):
            removed = before - len(inventory.find_ids(bag))
            # Every check can fail in an accepted pass, so that is not a miss.
            self._unravel_misses = 0
            self._unravel_empty = 0 if removed else self._unravel_empty + 1
            log_event(
                "imbuing.unravel",
                "%s: unraveled %d of %d daggers",
                self._skill,
                removed,
                before,
                removed=removed,
                checked=before,
            )
            if self._unravel_empty >= UNRAVEL_EMPTY_LIMIT:
                log_event(
                    "imbuing.unravel_disabled",
                    "%s: Unravel removed no daggers in %d passes; continuing",
                    self._skill,
                    self._unravel_empty,
                    level=logging.WARNING,
                )
        if self._unravel_misses >= UNRAVEL_MISS_LIMIT:
            log_event(
                "imbuing.unravel_disabled",
                "%s: Unravel menu failed %d times; continuing without it",
                self._skill,
                self._unravel_misses,
                level=logging.WARNING,
            )
        return True

    def _send_unravel(self, bag: int) -> bool:
        """Choose Unravel Container, target the bag, then accept the warning."""
        previous = gumps.snapshot()
        if not self._open_craft_gump():
            return False
        index = gumps.wait_for_last(
            self._stop_event, gumps.OPEN_TIMEOUT, minimum=previous[0], before=previous
        )
        if index is None or not self._can_act():
            return False
        CancelTarget()
        if not gumps.click(index, UNRAVEL_CONTAINER_BUTTON, self._stop_event):
            return False
        if not self._target_object(bag):
            CancelTarget()
            return False
        for _ in range(8):
            if self._stop_event.wait(0.25) or not self._can_act():
                return False
            index = gumps.count() - 1
            if index >= 0 and self._gump._matches(
                self._gump.craft_gump_text(index), _CONFIRM_TITLE
            ):
                break
        else:
            return False
        # Re-check right before confirming: ServUO copied the bag on target.
        if not self._bag_is_safe(bag):
            gumps.click(index, 0, self._stop_event)
            return False
        if not gumps.click(index, 1, self._stop_event):
            return False
        return not self._stop_event.wait(0.8)
