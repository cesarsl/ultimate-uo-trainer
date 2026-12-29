"""Stealing skill trainer module."""

from __future__ import annotations

from stealth import BpackLayer, CancelTarget, GetQuantity, ObjAtLayerEx, UseSkill

from packages.base import TargetedMobileTrainer
from packages.client import inventory, journal

_MAX_WEIGHT = 10
_MAX_ITEMS = 30  # Tooltips to read per attempt.


class Stealing(TargetedMobileTrainer):
    """Stealing Skill Trainer Thread"""

    _SEARCH_DISTANCE = 1
    _NOTORIETIES = (1, 7, 3, 2, 5, 6)
    # The victim is the problem, so none of its items will work.
    _VICTIM_REFUSALS = (
        (1005596, "You must be in the thieves guild to steal from other players."),
        (1005598, "You can't steal from shopkeepers."),
        (502709, "You can't steal from vendors."),
        (1001018, "You cannot perform negative acts on your target."),
    )
    _RETRY_LATER = ((502703, "You must be standing next to an item to steal it."),)
    _REFUSALS = (
        *_VICTIM_REFUSALS,
        (502710, "You can't steal that"),
        (1060025, "You're not skilled enough to attempt the theft of this item."),
        (0, "That is too heavy to steal."),
        (500237, "Target cannot be seen."),
        (500237, "Target can not be seen."),
    )
    _NOTICES = (
        (1005584, "Both hands must be free to steal."),
        (502706, "You are currently suspended from the thieves guild."),
        (1048147, "Your backpack can't hold anything else."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Stealing", wait_time=10.5)

    def _refused_serial(self, serials: tuple, lines: tuple) -> int:
        item_id, victim_id = serials
        victim_replies = (*self._VICTIM_REFUSALS, *self._RETRY_LATER)
        if journal.first_match(lines, victim_replies):
            return victim_id
        return item_id

    def _miss(self, item_id: int) -> float | None:
        """Return the distance from an even chance, or None outside the window."""
        stones = inventory.weight(item_id)
        if stones is None:
            return 25.0
        if stones > _MAX_WEIGHT:
            return None
        quantity = max(1, GetQuantity(item_id))
        if quantity > 1:
            # Only a random part of a stack is taken, up to skill / 10 stones.
            stones = min(stones, max(stones / quantity, self._effective / 10))
        # ServUO rolls from weight * 10 - 22.5 to weight * 10 + 27.5.
        miss = abs(self._effective - (stones * 10 + 2.5))
        return miss if miss < 25 else None

    def _find_item(self, pack_id: int) -> int:
        excluded = self._excluded()
        items = [
            item for item in inventory.find_ids(pack_id) if item not in excluded
        ][:_MAX_ITEMS]
        ranked = [
            (miss, item) for item in items if (miss := self._miss(item)) is not None
        ]
        return min(ranked)[1] if ranked else 0

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if inventory.held():
            self._skip("free both hands")
            return
        target_id = self._get_target()
        if not target_id:
            self._no_target()
            return

        pack_id = ObjAtLayerEx(BpackLayer(), target_id)
        item_id = self._find_item(pack_id) if pack_id else 0
        if not item_id:
            self._pass_over(target_id, "no suitable item", self._RETRY_SECONDS)
            self._skip("no item of a suitable weight seen in target pack")
            return

        CancelTarget()
        self._begin_attempt(item_id, target_id)
        UseSkill(self._skill)
        self._target_object(item_id)
