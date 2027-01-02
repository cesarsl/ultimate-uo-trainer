"""Sell chosen plain items from the backpack and one container to a vendor.

Stealth sells by type and colour, never by serial, so a group is only offered
when every item in it is plain. ServUO silently drops a sale of 100 or more
stacks, and also sells from bags that Stealth has not opened yet.
"""

from __future__ import annotations

import logging
import threading
from time import monotonic, sleep
from typing import NamedTuple

from stealth import (
    AutoSell,
    Backpack,
    BankLayer,
    ClearContextMenu,
    GetColor,
    GetContextMenuRec,
    GetDistance,
    GetQuantity,
    GetTooltip,
    GetType,
    IsContainer,
    IsNPC,
    ObjAtLayer,
    RequestContextMenu,
    Self,
    SetContextMenuHook,
    SetFindDistance,
    UseObject,
)

from logger import log_event, logger
from packages.client import character, inventory, targeting
from packages.crafting.materials import (
    BACKPACK_ITEM_LIMIT,
    WEIGHT_LIMIT_RATIO,
    unit_weight,
)
from packages.crafting.unravel import PLAIN_DAGGER_CLILOCS, tooltip
from packages.events import Emit, Status
from packages.resume import on_character

GOLD_TYPE = 0x0EED
VENDOR_RANGE = 8  # ServUO offers the Sell entry within 8 tiles.
MAX_SALE_STACKS = 90
MAX_SALE_UNITS = 30000
SALE_WAIT_SECONDS = 4.0
MENU_WAIT_SECONDS = 2.0
MOVE_SETTLE_SECONDS = 1.0  # Longer than the server's delay between moves.
_DISCONNECTED = "Stealth disconnected"
_VENDOR_NOTORIETY = 7
_SELL_CLILOCS = (6104, 3006104)
_READ_ERRORS = (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError)

_EXCEPTIONAL = 1060636
_CRAFTED_BY = 1050043
_DAMAGE_INCREASE = 1060401
_USES_REMAINING = 1060584
_BLESSED = 1038021
_INSURED = 1061682
_CONTENTS = (1073841, 1072241, 1050044)
_STACK_NAME = 1050039  # ~1_NUMBER~ ~2_ITEMNAME~
_RESOURCE_NAME = 1053099  # ~1_oretype~ ~2_armortype~
_CUSTOM_NAMES = (1042971, 1070722)
# Lines on ordinary equipment. The item's own name is checked separately.
_PLAIN_CLILOCS = PLAIN_DAGGER_CLILOCS | {
    1060445,  # cold resist
    1060446,  # energy resist
    1060447,  # fire resist
    1060448,  # physical resist
    1060449,  # poison resist
    1061175,  # skill required: archery
    1111709,  # gargoyles only
    1112075,  # skill required: throwing
    _EXCEPTIONAL,
    _CRAFTED_BY,
}


class ItemGroup(NamedTuple):
    """Items that Stealth cannot tell apart when selling."""

    graphic: int
    hue: int
    name: str
    in_backpack: int
    in_container: int
    problem: str = ""

    @property
    def units(self) -> int:
        """Return the quantity in both places."""
        return self.in_backpack + self.in_container


class Vendor(NamedTuple):
    """A nearby vendor that may buy items."""

    serial: int
    name: str
    distance: int


class GroupResult(NamedTuple):
    """What happened to one chosen group."""

    group: ItemGroup
    sold: int
    reason: str = ""


class SaleStopped(Exception):
    """The sale ended early, with text to show the user and a stop reason."""

    def __init__(self, detail: str, reason: str = "unavailable") -> None:
        super().__init__(detail)
        self.reason = reason


class _SentSale(NamedTuple):
    """The backpack before a sale whose result has not been counted yet."""

    requested: int
    units: int
    gold: int
    others: set


class HiddenContents(Exception):
    """A backpack bag holds items that Stealth cannot see."""


def _is_fixed_name(lines: dict) -> bool:
    """Reject names typed by a player or set on a special item."""
    first = next(iter(lines))
    if first in _CUSTOM_NAMES:
        return False
    if first == _STACK_NAME:
        return len(lines[first]) > 1 and str(lines[first][1]).startswith("#")
    if first == _RESOURCE_NAME:
        return all(str(value).startswith("#") for value in lines[first])
    return True


def sale_problem(serial: int, lines: dict | None = None) -> str:
    """Explain why an item must be kept; empty when it is plain."""
    lines = tooltip(serial) if lines is None else lines
    if not lines:
        return "unreadable"
    for cliloc, problem in (
        (_BLESSED, "blessed"),
        (_INSURED, "insured"),
        (_USES_REMAINING, "tool in use"),
    ):
        if cliloc in lines:
            return problem
    extra = set(list(lines)[1:]) - _PLAIN_CLILOCS
    if _EXCEPTIONAL in lines:
        extra.discard(_DAMAGE_INCREASE)
    contents = extra.intersection(_CONTENTS)
    if any(str((lines[code] or ("?",))[0]).strip() != "0" for code in contents):
        return "not empty"
    if extra - contents or not _is_fixed_name(lines):
        return "special properties"
    return ""


def _item_name(serial: int) -> str:
    """Read the item's name without its stack size."""
    name = (GetTooltip(serial) or "").split("|")[0].strip()
    amount, _, rest = name.partition(" ")
    if rest and amount.replace(",", "").isdigit():
        name = rest
    return name[:1].upper() + name[1:] or "Unknown item"


def _hidden_bags() -> list:
    """List backpack bags whose reported contents are not all visible."""
    hidden = []
    for serial in inventory.find_ids(Backpack()):
        if not IsContainer(serial):
            continue
        lines = tooltip(serial)
        counts = [lines[code] for code in _CONTENTS if lines.get(code)]
        if counts and str(counts[0][0]).strip() != str(len(inventory.find_ids(serial))):
            hidden.append(serial)
    return hidden


def _check_character(character_id: str) -> None:
    """Stop before opening bags if Stealth disconnected or switched character."""
    if not character_id:
        return
    current = character.identity()
    if not current:
        raise ConnectionError("Stealth disconnected")
    if current != character_id:
        raise SaleStopped("Your character changed. Close this window.")


def reveal_backpack(stop_event, *, character_id: str = "") -> None:
    """Open closed bags, since the server sells their contents too."""
    for _ in range(4):
        _check_character(character_id)
        hidden = _hidden_bags()
        if not hidden:
            return
        for serial in hidden:
            _check_character(character_id)
            UseObject(serial)
            if stop_event.wait(0.6):
                raise SaleStopped("stopped", "manual")
    _check_character(character_id)
    hidden = _hidden_bags()
    if hidden:
        raise HiddenContents(_item_name(hidden[0]))


def scan(container: int, stop_event, *, character_id: str = "") -> list[ItemGroup]:
    """Group the backpack and container contents by type and colour."""
    reveal_backpack(stop_event, character_id=character_id)
    if container and container != ObjAtLayer(BankLayer()):
        _check_character(character_id)
        UseObject(container)
        if stop_event.wait(0.6):
            return []
    found = {}
    for place, holder in enumerate((Backpack(), container)):
        for serial in inventory.find_ids(holder) if holder else ():
            if stop_event.is_set():
                return []
            try:
                key = int(GetType(serial)), int(GetColor(serial))
                quantity = max(1, int(GetQuantity(serial)))
                if key[0] in (0, GOLD_TYPE):
                    continue
                lines = tooltip(serial)
                problem = sale_problem(serial, lines)
                name = _item_name(serial)
                if _EXCEPTIONAL in lines:
                    name += " (exceptional)"
            except ConnectionError:
                raise
            except _READ_ERRORS:
                logger.debug("Skipping stale item 0x%X", serial)
                continue
            entry = found.setdefault(key, {"names": [], "units": [0, 0], "why": ""})
            entry["units"][place] += quantity
            entry["why"] = entry["why"] or problem
            if name not in entry["names"]:
                entry["names"].append(name)
    groups = [
        ItemGroup(*key, " / ".join(entry["names"]), *entry["units"], entry["why"])
        for key, entry in found.items()
    ]
    return sorted(groups, key=lambda group: (bool(group.problem), group.name))


def nearby_vendors() -> list[Vendor]:
    """List vendors close enough to sell to, nearest first."""
    SetFindDistance(VENDOR_RANGE)
    vendors = []
    for serial in targeting.mobile_ids(_VENDOR_NOTORIETY):
        distance = int(GetDistance(serial))
        if serial == Self() or not IsNPC(serial) or not 0 <= distance <= VENDOR_RANGE:
            continue
        name = (GetTooltip(serial) or "").split("|")[0].strip()
        vendors.append(Vendor(serial, name or f"0x{serial:X}", distance))
    return sorted(vendors, key=lambda vendor: (vendor.distance, vendor.name))


class Sale:
    """Sell the chosen groups one at a time and verify every step."""

    def __init__(
        self,
        groups,
        vendor: Vendor,
        container: int,
        *,
        character_id: str,
        emit: Emit = lambda _event: None,
        reconnector=None,
    ) -> None:
        self._groups = list(groups)
        self._vendor = vendor
        self._container = container
        self._character_id = character_id
        self._emit = emit
        self._reconnector = reconnector
        self._stop_event = threading.Event()
        self._requested = "manual"
        self.results: list[GroupResult] = []
        self.gold = 0
        self.stop_reason = None
        self.stop_detail = ""
        # Kept for the current group, which a disconnect can interrupt.
        self._original = None
        self._sold = 0
        self._borrowed = False
        self._sent = None

    def terminate(self, reason: str = "manual") -> None:
        """Stop before the next step; closing also skips returning leftovers."""
        if not self.stopping or reason == "window_closed":
            self._requested = reason
        self._stop_event.set()

    @property
    def stopping(self) -> bool:
        """Report whether a stop was requested."""
        return self._stop_event.is_set()

    @property
    def _closing(self) -> bool:
        return self.stopping and self._requested == "window_closed"

    @property
    def sold(self) -> int:
        """Count the units sold."""
        return sum(result.sold for result in self.results)

    def summary(self) -> str:
        """Describe a finished run in one line."""
        items = f"{self.sold} item{'' if self.sold == 1 else 's'}"
        text = f"Sell: sold {items} for {self.gold} gold"
        return f"{text} — {self.stop_detail}" if self.stop_detail else text

    def alert(self) -> str:
        """Return the text that tells an absent user the run is over."""
        outcome = "finished" if self.stop_reason == "completed" else "stopped"
        return f"Sale {outcome}"

    def _can_act(self) -> bool:
        return character.identity() == self._character_id and not character.dead()

    def _check_character(self) -> None:
        current = character.identity()
        if not current:
            raise SaleStopped(_DISCONNECTED, "disconnected")
        if current != self._character_id:
            raise SaleStopped("the character changed", "character_changed")

    def _check(self) -> None:
        if self._stop_event.is_set():
            raise SaleStopped("stopped", "manual")
        self._check_character()
        if character.dead():
            raise SaleStopped("the character died", "dead")
        if not self._vendor_near():
            raise SaleStopped(f"{self._vendor.name} is too far away")

    def _vendor_near(self) -> bool:
        return 0 <= int(GetDistance(self._vendor.serial)) <= VENDOR_RANGE

    def _pause(self, seconds: float) -> None:
        if self._stop_event.wait(seconds):
            raise SaleStopped("stopped", "manual")

    def run(self) -> str:
        """Sell every group, recording results, gold and why the run ended."""
        log_event(
            "sale.start",
            "Selling %d group(s) to %s",
            len(self._groups),
            self._vendor.name,
            vendor=hex(self._vendor.serial),
            groups=[[hex(g.graphic), g.hue, g.units] for g in self._groups],
        )
        inventory.forget_unconfirmed_moves()
        try:
            reason, detail = self._attempt()
            while reason == "disconnected" and self._reconnector is not None:
                reason, detail = self._reconnector.wait(
                    self._stop_event, "Sell", check=self._missing
                )
                if self._stop_event.is_set():
                    reason = self._requested
                if reason:
                    break  # A refusal is also a disconnect, but a final one.
                reason, detail = self._attempt(resumed=True)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Sale failed.")
            reason, detail = "error", f"unexpected error ({type(exc).__name__})"
        if self._original is not None:
            self._abandon_group(self._groups[len(self.results)], detail)
        for group in self._groups[len(self.results) :]:
            self.results.append(GroupResult(group, 0, "not reached"))
        self.stop_reason, self.stop_detail = reason, detail
        completed = reason == "completed"
        log_event(
            "sale.end",
            "Sale finished: %d gold%s",
            self.gold,
            "" if completed else f" ({detail})",
            level=logging.INFO if completed else logging.WARNING,
            gold=self.gold,
            stop_reason=reason,
            stop_detail=detail,
            results=[
                [hex(r.group.graphic), r.group.hue, r.sold, r.reason]
                for r in self.results
            ],
        )
        return reason

    def _attempt(self, *, resumed: bool = False) -> tuple[str, str]:
        """Sell the groups without a result yet; return why this ended."""
        try:
            self._check()
            reveal_backpack(self._stop_event)
            if resumed:
                self._recover()
            for group in self._groups[len(self.results) :]:
                self._check()
                self._sell_group(group)
        except SaleStopped as exc:
            reason, detail = exc.reason, str(exc)
        except HiddenContents as exc:
            reason = "unavailable"
            detail = f"could not see inside {exc} in your backpack"
        except ConnectionError:
            return "disconnected", _DISCONNECTED
        else:
            return "completed", ""
        if reason == "manual":
            reason = self._requested
        elif reason == "unavailable" and not character.connected():
            # Vendors and items also become unreadable when the client drops.
            return "disconnected", _DISCONNECTED
        return reason, detail

    def _missing(self) -> str:
        """Name what a reconnected run needs but cannot use."""
        if not self._vendor_near():
            return f"{self._vendor.name} is too far away"
        if self._needs_container():
            if not IsContainer(self._container):
                return "the container is not available"
            if on_character(self._container):
                return "the container is in the bank, which closes on logout"
        return ""

    def _needs_container(self) -> bool:
        left = self._groups[len(self.results) :]
        return bool(self._container) and any(group.in_container for group in left)

    def _recover(self) -> None:
        """Read what a login hides, then count a sale the drop interrupted."""
        if self._needs_container():
            UseObject(self._container)
            self._pause(0.6)
        if self._sent is not None:
            group = self._groups[len(self.results)]
            self._clear_rule(group)
            self._count_sale(group)

    def _count(self, group, holder=None) -> int:
        holder = Backpack() if holder is None else holder
        return inventory.count_units(holder, group.graphic, hue=group.hue)

    def _sell_group(self, group: ItemGroup) -> None:
        """Sell one group; an interrupted one continues where it was."""
        if self._original is None:
            original = self._count(group)
            self._check()  # An offline backpack looks empty.
            self._original, self._sold, self._borrowed = original, 0, False
        while True:
            self._check()
            reason = self._load(group)
            loaded = self._count(group)
            self._check()
            if not loaded:
                break
            self._emit(Status(f"Selling {group.name}…"))
            if not self._sell_loaded(group):
                reason = "refused by the vendor"
                break
            if reason:
                break
        left = self._return_leftovers(group)
        if left != 0:
            self._check()  # After a drop, try again once back online.
        lost = group.units - self._sold
        if not reason and not left and lost > 0:
            reason = f"{lost} not found"
        self._record(group, reason, left)

    def _abandon_group(self, group: ItemGroup, detail: str) -> None:
        """Record a group that was still being sold when the run ended."""
        if self._sent is not None:
            detail += "; the last sale was not confirmed, so check your gold"
        self._record(group, detail, self._return_leftovers(group))

    def _record(self, group: ItemGroup, reason: str, left: int | None) -> None:
        """Save a group's result; ``left`` is None when it is unknown."""
        if left is None:
            reason += "; items from the container may still be in your backpack"
        elif left:
            reason = f"{reason or 'unsold'}; {left} left in backpack"
        self.results.append(GroupResult(group, self._sold, reason))
        self._original = self._sent = None

    def _plain_ids(self, group: ItemGroup, holder: int) -> tuple:
        """List matching items, or stop if one is no longer plain."""
        ids = inventory.find_ids(holder, (group.graphic,), hue=group.hue)
        for serial in ids:
            problem = sale_problem(serial)
            if problem:
                raise SaleStopped(f"{group.name} now includes an item to keep")
        return ids

    def _load(self, group: ItemGroup) -> str:
        """Carry items from the container; return why loading fell short."""
        if not self._container:
            return ""
        backpack = Backpack()
        for serial in self._plain_ids(group, self._container):
            self._check()
            quantity = int(GetQuantity(serial))
            weight = inventory.weight(serial)
            each = weight / max(1, quantity) if weight else unit_weight(group.graphic)
            spare = character.max_weight() * WEIGHT_LIMIT_RATIO - character.weight()
            quantity = min(quantity, int(spare / each))
            full = len(inventory.find_ids(backpack)) >= BACKPACK_ITEM_LIMIT
            if quantity <= 0 or full:
                # Sell this load first; only an empty load is a real problem.
                return "" if self._count(group) else "backpack too full or heavy"
            self._emit(Status(f"Collecting {group.name}…"))
            self._borrowed = True
            if not inventory.move_stack(
                serial,
                quantity,
                backpack,
                stop_event=self._stop_event,
                graphic=group.graphic,
                can_act=self._can_act,
            ):
                self._check()
                return "could not take it from the container"
        return ""

    def _return_leftovers(self, group: ItemGroup) -> int | None:
        """Put borrowed items back; return how many stayed, or None if unknown."""
        if not self._borrowed:
            return 0
        try:
            excess = 0
            for _ in range(2):
                # Stop can interrupt a move whose items are still on their way.
                if not self._closing:
                    sleep(MOVE_SETTLE_SECONDS)
                excess = max(0, self._count(group) - self._original)
                if not self._can_act():
                    return None
                if not excess or self._closing:
                    break
                self._emit(Status(f"Returning {group.name}…"))
                excess = self._return_units(group, excess)
                if not excess:
                    break
            return excess
        except _READ_ERRORS:
            logger.exception("Could not return %s.", group.name)
            return None

    def _return_units(self, group: ItemGroup, excess: int) -> int:
        """Move units to the container; return how many could not be moved."""
        for stack in tuple(
            inventory.stacks(Backpack(), (group.graphic,), hue=group.hue)
        ):
            if not excess or self._closing:
                break
            quantity = min(excess, stack.quantity)
            if not inventory.move_stack(
                stack.serial,
                quantity,
                self._container,
                stop_event=self._stop_event,
                graphic=group.graphic,
                can_act=self._can_act,
                allow_after_stop=True,
            ):
                break
            excess -= quantity
        return excess

    def _sell_entry(self) -> int:
        """Ask for the vendor's menu and return its Sell entry."""
        serial = self._vendor.serial
        ClearContextMenu()
        RequestContextMenu(serial)
        deadline = monotonic() + MENU_WAIT_SECONDS
        field = inventory.record_field
        while monotonic() < deadline:
            self._pause(0.1)
            menu = GetContextMenuRec()
            if not menu or int(field(menu, "ID", 0) or 0) != serial:
                continue
            for index, entry in enumerate(field(menu, "Entries", ()) or ()):
                if int(field(entry, "IntLocID", 0) or 0) in _SELL_CLILOCS:
                    return int(field(entry, "Tag", index))
            raise SaleStopped(f"{self._vendor.name} does not buy items")
        raise SaleStopped(f"{self._vendor.name} did not answer")

    def _sell_loaded(self, group: ItemGroup) -> int:
        """Run one sale and return how many units the vendor took."""
        backpack = Backpack()
        ids = self._plain_ids(group, backpack)
        sizes = sorted(int(GetQuantity(serial)) for serial in ids)
        quantity = min(sum(sizes[:MAX_SALE_STACKS]), MAX_SALE_UNITS)
        entry = self._sell_entry()
        self._check()
        gold = inventory.count_units(backpack, GOLD_TYPE)
        before = self._count(group)
        others = self._other_items(group)
        self._check()  # These counts must not come from an offline backpack.
        self._sent = _SentSale(quantity, before, gold, others)
        try:
            AutoSell(group.graphic, group.hue, quantity)
            SetContextMenuHook(self._vendor.serial, entry)
            RequestContextMenu(self._vendor.serial)
            deadline = monotonic() + SALE_WAIT_SECONDS
            while monotonic() < deadline and not self._stop_event.is_set():
                sleep(0.1)
                if (
                    self._count(group) < before
                    and inventory.count_units(backpack, GOLD_TYPE) > gold
                ):
                    break
        finally:
            self._clear_rule(group)
        sleep(0.3)  # Let a sale already sent reach the backpack.
        return self._count_sale(group)

    @staticmethod
    def _clear_rule(group: ItemGroup) -> None:
        # ClearShopList() leaves sell rules active; a zero quantity ends one.
        AutoSell(group.graphic, group.hue, 0)
        SetContextMenuHook(0, 0)

    def _count_sale(self, group: ItemGroup) -> int:
        """Add up the sent sale and return how many units the vendor took."""
        sent = self._sent
        sold, earned, missing = self._sale_effect(group, sent)
        self._check_character()
        if missing or (sold and not earned):
            # One scan can be wrong. Believe a loss only when it lasts.
            sleep(inventory.SCAN_CONFIRM_SECONDS)
            sold, earned, missing = self._sale_effect(group, sent)
            self._check_character()
        self._sent = None
        self.gold += earned
        self._sold += sold
        log_event(
            "sale.batch",
            "Sold %d of %d for %d gold",
            sold,
            sent.requested,
            earned,
            graphic=hex(group.graphic),
            hue=group.hue,
            requested=sent.requested,
            sold=sold,
            gold=earned,
        )
        if missing:
            raise SaleStopped(
                "other items left your backpack; check Stealth's own sell rules",
                "item_lost",
            )
        if sold and not earned:
            raise SaleStopped(
                "items left your backpack but no gold arrived", "item_lost"
            )
        return sold

    def _sale_effect(self, group: ItemGroup, sent: _SentSale):
        """Return units sold, gold earned and other items that disappeared."""
        return (
            max(0, sent.units - self._count(group)),
            max(0, inventory.count_units(Backpack(), GOLD_TYPE) - sent.gold),
            sent.others - self._other_items(group),
        )

    def _other_items(self, group: ItemGroup) -> set:
        """Snapshot items this sale must not touch; gold piles may merge."""
        mine = inventory.find_ids(Backpack(), (group.graphic,), hue=group.hue)
        gold = inventory.find_ids(Backpack(), (GOLD_TYPE,))
        return set(inventory.find_ids(Backpack())) - {*mine, *gold}
