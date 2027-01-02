"""Sort loose backpack items by category and move them into chosen containers.

Nothing moves unless its category has a destination. Every move is checked
where the item should arrive, and an item that vanishes ends the run at once.
"""

from __future__ import annotations

import logging
import threading
from time import sleep
from typing import NamedTuple

from stealth import (
    Backpack,
    BankLayer,
    ClientRequestObjectTarget,
    ClientTargetResponse,
    GetColor,
    GetDistance,
    GetParent,
    GetQuantity,
    GetStaticTileData,
    GetType,
    IsContainer,
    ObjAtLayer,
    Self,
    UseObject,
    WaitForClientTargetResponse,
)

from logger import log_event, logger
from packages.bard import INSTRUMENT_TYPES
from packages.client import character, inventory
from packages.crafting.unravel import tooltip
from packages.events import Emit, Status
from packages.selling import GOLD_TYPE, _hidden_bags, _item_name

CATEGORIES = {
    "tools": "Tools",
    "books": "Books, scrolls and maps",
    "potions": "Reagents and potions",
    "materials": "Materials",
    "food": "Food and fish",
    "wearables": "Clothes, armour and weapons",
    "other": "Everything else",
}
REACH = 2  # ServUO's limit for dropping items into a container on the ground.
MOVE_PAUSE_SECONDS = 0.8  # Added to the check after a move; servers limit lifts.
MAX_REFUSALS = 2
_DISCONNECTED = "Stealth disconnected"
_PICK_WAIT_MS = 15000
_READ_ERRORS = (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError)

_KEPT_CLILOCS = {1038021: "blessed", 1061682: "insured", 1072351: "quest item"}
_USES_REMAINING = 1060584
_WEARABLE_FLAG = 0x00400000
_WEARABLE_CLILOCS = frozenset(
    {
        1061167,  # weapon speed
        1061168,  # weapon damage
        1061170,  # strength requirement
        *range(1060445, 1060450),  # resists
    }
)
# Opening any other container could spring a trap.
_SOFT_BAG_TYPES = (0x0E75, 0x0E76)

_TRASH_BAG_TYPE = 0x0FAE
_TRASH_LOOKALIKES = (0x0E77, 0x0E40, 0x0E41)  # Barrel and metal chest art.
_CONTENTS_WITH_LIMIT = 1072241  # ~items~/~max~ items, ~weight~/~max~ stones
_CONTENTS_SECURED = 1073841  # Shown inside other containers and when secured.

_GRAPHICS = {
    "tools": {
        *INSTRUMENT_TYPES,
        *(0x0DBF, 0x0DC0, 0x0E81, 0x0E82),  # Fishing poles and crooks
        *(0x0E85, 0x0E86, 0x0F39, 0x0F3A),  # Pickaxes and shovels
        *(0x0F43, 0x0F44, 0x13E3, 0x13E4),  # Hatchets and smith's hammers
        *(0x0EC2, 0x0EC3, 0x0EC4, 0x0EC5, 0x13F6, 0x13F7),  # Kitchen knives
        *(0x0E8A, 0x0E9B, 0x0F9D, 0x0F9E, 0x0F9F),  # Pipe, mortar, sewing, scissors
        *(0x0FA9, 0x0FAB, 0x0FB4, 0x0FB5, 0x0FBB, 0x0FBC),  # Dyes, hammers, tongs
        *(0x0FBF, 0x0FC0, 0x097F, 0x103E, 0x1043),  # Pens and cooking tools
        *(0x1022, 0x1023, *range(0x1026, 0x1036), 0x10E4, 0x10E5, 0x10E6, 0x10E7),
        *(0x12B3, 0x1EB8, 0x1EB9, 0x1EBC),  # Chisel and tinker's tools
        *(0x14F5, 0x14F6, 0x1057, 0x1058, 0x14FB, 0x14FC, 0x14FD, 0x14FE),
        *range(0x100E, 0x1014),  # Keys and key rings
    },
    "books": {
        *(0x0EFA, 0x0FBD, 0x0FBE, *range(0x0FEF, 0x0FF5), 0x1C11, 0x1E20),
        *(0x2252, 0x2253, 0x225A, 0x238C, 0x23A0, 0x2D50, 0x2D9D),
        *(0x0E34, 0x0EF3, *range(0x1F2D, 0x1F73)),  # Blank and Magery scrolls
        *range(0x2260, 0x2271),  # Necromancy scrolls
        *(*range(0x2D51, 0x2D61), *range(0x2D9E, 0x2DAE)),
        *(*range(0x14EB, 0x14EF), *range(0x1F14, 0x1F18)),  # Maps and runes
    },
    "potions": {
        *(*range(0x0F06, 0x0F0E), 0x1940),  # Potions and kegs
        *(0x0E20, 0x0E21),  # Bandages
        *(set(range(0x0F78, 0x0F92)) - {0x0F7E}),  # Every reagent, but not bones
    },
    "food": {
        *(*range(0x0976, 0x097F), 0x098C, 0x0993, 0x0994, 0x0C5C, 0x0C5D),
        *(*range(0x09B4, 0x09BC), 0x09C0, 0x09C9, 0x099F, 0x09D0, 0x09D1, 0x09D2),
        *(0x09E9, 0x09EB, 0x09EC, 0x09F1, 0x09F2, 0x0A1E, *range(0x0C64, 0x0C83)),
        *(0x0D3A, 0x0F36, 0x1039, 0x103A, 0x103B, 0x103C, 0x103D, 0x103F),
        *(0x1040, 0x1041, 0x1042, 0x1083, *range(0x15F8, 0x160C)),
        *range(0x171D, 0x172E),
        *(*range(0x09CC, 0x09D0), *range(0x0DD6, 0x0DDA)),  # Fish
        *(*range(0x4302, 0x430C), *range(0x44C3, 0x44C7), 0x44E5, 0x44E6),
    },
    "materials": {
        *(*range(0x19B7, 0x19BB), *range(0x1BD1, 0x1BFB)),  # Ore, ingots, wood
        *(0x1067, 0x1068, 0x1078, 0x1079, 0x107A, 0x1081, 0x1082),  # Leather
        *(*range(0x1765, 0x1769), *range(0x0F95, 0x0F9D), 0x0FA0, 0x0FA1),  # Cloth
        *(0x0DF8, 0x0DF9, 0x0E1D, 0x0E1E, 0x0E1F, 0x1A9C, 0x1A9D),  # Fibres
        *(0x0DE1, 0x0DE2, 0x0F0E, 0x0F7E, 0x1422),  # Kindling, bottles, wax
        *range(0x0F0F, 0x0F31),  # Gems
        *(*range(0x104D, 0x1057), *range(0x1059, 0x105F)),  # Clock and sextant parts
        *(*range(0x1EB1, 0x1EB8), 0x1DB7, 0x1DB8, 0x1779, 0x136C, 0x423A),
        *(*range(0x26B2, 0x26B8), *range(0x2DB1, 0x2DB7), 0x2F57),
        *(*range(0x2F5C, 0x2F60), 0x315A, *range(0x3183, 0x319A)),
        *(*range(0x571C, 0x574A), 0x4077, 0x4B80),  # Imbuing ingredients
    },
    "wearables": {
        *(0x0F3F, 0x1BFB, 0x1BFC, 0x1BFD, 0x1BFE, 0x1BFF),  # Arrows and bolts
        *range(0x170B, 0x1713),  # Shoes, boots and sandals
    },
}


class Item(NamedTuple):
    """One item or stack in the backpack; a problem means it stays put."""

    serial: int
    graphic: int
    hue: int
    quantity: int
    name: str
    category: str
    place: str
    holders: tuple = ()
    problem: str = ""


class Destination(NamedTuple):
    """A container that items can be moved into."""

    serial: int
    name: str
    in_backpack: bool = True


class ItemResult(NamedTuple):
    """What happened to one item; an empty reason means it moved."""

    item: Item
    reason: str = ""


class TidyStopped(Exception):
    """Work ended early, with text to show the user and a stop reason."""

    def __init__(self, detail: str, reason: str = "unavailable") -> None:
        super().__init__(detail)
        self.reason = reason


def categorize(graphic: int, lines) -> str:
    """Choose a category from the graphic first, then the tooltip lines."""
    if graphic in _GRAPHICS["tools"] or _USES_REMAINING in lines:
        return "tools"
    for category, graphics in _GRAPHICS.items():
        if graphic in graphics:
            return category
    if _WEARABLE_CLILOCS & set(lines) or _is_wearable(graphic):
        return "wearables"
    return "other"


def _is_wearable(graphic: int) -> bool:
    try:
        data = GetStaticTileData(graphic)
        flags = int(inventory.record_field(data, "Flags", 0) or 0)
    except ConnectionError:
        raise
    except _READ_ERRORS:
        return False
    return bool(flags & _WEARABLE_FLAG)


def keep_reason(lines) -> str:
    """Explain why an item must stay, or return an empty string."""
    if not lines:
        return "unreadable"
    return next((why for code, why in _KEPT_CLILOCS.items() if code in lines), "")


def holders(serial: int) -> tuple:
    """List the containers and mobile around an item, innermost first."""
    found = []
    parent = int(GetParent(serial) or 0)
    while parent and parent not in found:
        found.append(parent)
        parent = int(GetParent(parent) or 0)
    return tuple(found)


def _looks_like_trash(serial: int, lines) -> bool:
    """Spot containers that destroy items; some share an ordinary chest's art."""
    graphic = int(GetType(serial))
    if graphic == _TRASH_BAG_TYPE or "trash" in _item_name(serial).casefold():
        return True
    contents = lines.get(_CONTENTS_WITH_LIMIT)
    if contents:
        # ServUO's trash has no weight limit and isn't locked down or secured.
        return len(contents) < 4 or str(contents[3]).strip() == "0"
    return _CONTENTS_SECURED not in lines and graphic in _TRASH_LOOKALIKES


def destination(serial: int) -> Destination:
    """Check that items can safely go here, or explain why not."""
    backpack = Backpack()
    if not serial or not IsContainer(serial):
        raise TidyStopped("that is not a container Stealth can see")
    if serial == backpack:
        raise TidyStopped("that is your main backpack; choose a bag inside it")
    lines = tooltip(serial)
    around = holders(serial)
    bank = serial == int(ObjAtLayer(BankLayer()) or 0)
    name = "Bank box" if bank else _item_name(serial)
    if bank or backpack in around:
        return Destination(serial, name, not bank)
    if not lines:
        raise TidyStopped("that container could not be checked")
    if _looks_like_trash(serial, lines):
        raise TidyStopped(f"{name} may destroy items")
    if Self() not in around:
        distance = int(GetDistance(around[-1] if around else serial))
        if not 0 <= distance <= REACH:
            raise TidyStopped(f"{name} is more than {REACH} tiles away")
    return Destination(serial, name, False)


def pick_destination(stop_event) -> Destination | None:
    """Wait for a container to be clicked in the game; None if cancelled."""
    ClientRequestObjectTarget()
    received = WaitForClientTargetResponse(_PICK_WAIT_MS)
    if stop_event.is_set() or not received:
        return None
    response = ClientTargetResponse()
    serial = int(inventory.record_field(response or {}, "ID", 0) or 0)
    return destination(serial) if serial else None


def open_bags(stop_event) -> list[str]:
    """Open closed bags; return the names of containers left closed."""
    for _ in range(4):
        closed = [s for s in _hidden_bags() if int(GetType(s)) in _SOFT_BAG_TYPES]
        if not closed:
            break
        for serial in closed:
            UseObject(serial)
            if stop_event.wait(0.6):
                raise TidyStopped("stopped", "manual")
    return [_item_name(serial) for serial in _hidden_bags()]


def scan(stop_event) -> tuple[list[Item], list[Destination], list[str]]:
    """List the backpack's items, the bags inside it and any still closed."""
    closed = open_bags(stop_event)
    backpack = Backpack()
    serials = inventory.find_ids(backpack)
    bags = {}
    for serial in sorted(s for s in serials if IsContainer(s)):
        name = _item_name(serial)
        same = sum(bag.name.partition(" #")[0] == name for bag in bags.values())
        label = f"{name} #{same + 1}" if same else name
        bags[serial] = Destination(serial, label)
    items = []
    for serial in serials:
        if stop_event.is_set():
            raise TidyStopped("stopped", "manual")
        if serial in bags:
            continue
        try:
            graphic = int(GetType(serial))
            if graphic in (0, GOLD_TYPE):
                continue
            lines = tooltip(serial)
            around = holders(serial)
            items.append(
                Item(
                    serial,
                    graphic,
                    int(GetColor(serial)),
                    max(1, int(GetQuantity(serial))),
                    _item_name(serial),
                    categorize(graphic, lines),
                    bags[around[0]].name if around and around[0] in bags else "",
                    around,
                    keep_reason(lines),
                )
            )
        except ConnectionError:
            raise
        except _READ_ERRORS:
            logger.debug("Skipping stale item 0x%X", serial)
    items.sort(key=lambda item: (bool(item.problem), item.name, item.serial))
    return items, list(bags.values()), closed


class Tidy:
    """Move each chosen item to its destination and check that it arrived."""

    def __init__(
        self,
        moves,
        *,
        character_id: str,
        emit: Emit = lambda _event: None,
        reconnector=None,
    ) -> None:
        self._moves = list(moves)
        self._character_id = character_id
        self._emit = emit
        self._reconnector = reconnector
        self._stop_event = threading.Event()
        self._requested = "manual"
        self._refusals = {}
        self.results: list[ItemResult] = []
        self.stop_reason = None
        self.stop_detail = ""

    def terminate(self, reason: str = "manual") -> None:
        """Stop before the next move."""
        if not self._stop_event.is_set():
            self._requested = reason
            self._stop_event.set()

    @property
    def stopping(self) -> bool:
        """Report whether a stop was requested."""
        return self._stop_event.is_set()

    @property
    def moved(self) -> int:
        """Count the items and stacks that arrived."""
        return sum(not result.reason for result in self.results)

    def summary(self) -> str:
        """Describe a finished run in one line."""
        text = f"Tidy: moved {self.moved} of {len(self._moves)}"
        return f"{text} — {self.stop_detail}" if self.stop_detail else text

    def alert(self) -> str:
        """Return the text that tells an absent user the run is over."""
        outcome = "finished" if self.stop_reason == "completed" else "stopped"
        return f"Tidy {outcome}"

    def _can_act(self) -> bool:
        return (
            character.identity() == self._character_id and not character.dead()
        )

    def _check(self) -> None:
        if self._stop_event.is_set():
            raise TidyStopped("stopped", self._requested)
        if not character.connected():
            raise TidyStopped(_DISCONNECTED, "disconnected")
        current = character.identity()
        if not current:  # It can also drop between the two reads.
            raise TidyStopped(_DISCONNECTED, "disconnected")
        if current != self._character_id:
            raise TidyStopped("the character changed", "character_changed")
        if character.dead():
            raise TidyStopped("the character died", "dead")

    def run(self) -> str:
        """Move every item, recording results and why the run ended."""
        log_event(
            "tidy.start",
            "Tidying %d item(s)",
            len(self._moves),
            moves=[[hex(i.serial), hex(d.serial)] for i, d in self._moves],
        )
        inventory.forget_unconfirmed_moves()
        try:
            reason, detail = self._attempt()
            while reason == "disconnected" and self._reconnector is not None:
                reason, detail = self._reconnector.wait(
                    self._stop_event, "Tidy", check=self._missing
                )
                if self._stop_event.is_set():
                    reason = self._requested
                if reason:
                    break  # A refusal is also a disconnect, but a final one.
                reason, detail = self._attempt(resumed=True)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Tidying failed.")
            reason, detail = "error", f"unexpected error ({type(exc).__name__})"
        self.stop_reason, self.stop_detail = reason, detail
        for item, _target in self._moves[len(self.results) :]:
            self.results.append(ItemResult(item, "not reached"))
        completed = reason == "completed"
        log_event(
            "tidy.end",
            "Tidying finished: %d of %d moved%s",
            self.moved,
            len(self._moves),
            "" if completed else f" ({detail})",
            level=logging.INFO if completed else logging.WARNING,
            stop_reason=reason,
            stop_detail=detail,
            results=[[hex(r.item.serial), r.reason] for r in self.results],
        )
        return reason

    def _attempt(self, *, resumed: bool = False) -> tuple[str, str]:
        """Move the items without a result yet; return why this ended."""
        total = len(self._moves)
        try:
            self._check()
            if resumed:
                # Items in bags are unknown after a login until the bags open.
                open_bags(self._stop_event)
            self._open_destinations()
            for item, target in self._moves[len(self.results) :]:
                number = len(self.results) + 1
                self._check()
                self._emit(Status(f"Moving {item.name} ({number} of {total})…"))
                self._check()
                reason = self._move(item, target)
                self.results.append(ItemResult(item, reason))
                if not reason and number < total:
                    self._pause(MOVE_PAUSE_SECONDS)
        except TidyStopped as exc:
            if self._stop_event.is_set() and exc.reason == "manual":
                return self._requested, str(exc)
            return exc.reason, str(exc)
        except ConnectionError:
            return "disconnected", _DISCONNECTED
        return "completed", ""

    def _missing(self) -> str:
        """Name a remaining destination that a reconnected run cannot use."""
        left = self._moves[len(self.results) :]
        for target in {target.serial: target for _, target in left}.values():
            if target.in_backpack:
                continue  # Its bag may still be closed; each move checks it.
            if Self() in holders(target.serial):
                return f"{target.name} is in the bank, which closes on logout"
            try:
                destination(target.serial)
            except TidyStopped as exc:
                return f"{target.name} can't be used: {exc}"
        return ""

    def _open_destinations(self) -> None:
        """Open outside containers so arriving stacks can be counted."""
        bank = int(ObjAtLayer(BankLayer()) or 0)
        left = self._moves[len(self.results) :]
        for target in {target.serial: target for _, target in left}.values():
            if not target.in_backpack and target.serial != bank:
                destination(target.serial)
                UseObject(target.serial)
                self._pause(MOVE_PAUSE_SECONDS)

    def _pause(self, seconds: float) -> None:
        if self._stop_event.wait(seconds):
            raise TidyStopped("stopped", "manual")

    def _move(self, item: Item, target: Destination) -> str:
        """Move one item; return why it stayed, or an empty string."""
        if self._refusals.get(target.serial, 0) >= MAX_REFUSALS:
            return f"{target.name} is not accepting items"
        # The player may have changed things since the list was read.
        serial = item.serial
        around = holders(serial)
        if not inventory.matches(serial, (item.graphic,)) or Backpack() not in around:
            return "no longer in your backpack"
        if target.serial in around:
            return "already there"
        problem = keep_reason(tooltip(serial))
        if problem:
            return problem
        destination(target.serial)
        quantity = max(1, int(GetQuantity(serial)))
        before = self._stored(item, target)
        arrived = inventory.move_stack(
            serial,
            quantity,
            target.serial,
            stop_event=self._stop_event,
            can_act=self._can_act,
        )
        if not arrived:
            # Stacks that merge lose their serial, and Stop can interrupt a move.
            sleep(inventory.SCAN_CONFIRM_SECONDS)
            if not self._can_act():
                self._check()
            arrived = (
                target.serial in holders(serial)
                or self._stored(item, target) >= before + quantity
            )
        if arrived:
            inventory.settle_move(serial)
            self._refusals.pop(target.serial, None)
            return ""
        if Backpack() not in holders(serial):
            raise TidyStopped(
                f"{item.name} left your backpack but did not arrive", "item_lost"
            )
        self._check()
        inventory.settle_move(serial)
        self._refusals[target.serial] = self._refusals.get(target.serial, 0) + 1
        self._stop_event.wait(MOVE_PAUSE_SECONDS)
        return f"refused by {target.name}"

    @staticmethod
    def _stored(item: Item, target: Destination) -> int:
        return inventory.count_units(target.serial, item.graphic, hue=item.hue)
