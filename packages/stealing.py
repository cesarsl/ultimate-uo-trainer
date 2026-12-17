"""Stealing skill trainer module."""

from stealth import (
    BpackLayer,
    CancelTarget,
    ObjAtLayerEx,
    TargetToObject,
    UseSkill,
    WaitForTarget,
)

from logger import logger
from packages.base import TargetedMobileTrainer
from packages.client import inventory


class Stealing(TargetedMobileTrainer):
    """Stealing Skill Trainer Thread"""

    _SEARCH_DISTANCE = 2
    _NOTORIETIES = (1, 7, 3, 2, 5, 6)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Stealing", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        target_id = self._get_target()
        if not target_id:
            logger.warning("Stealing: no nearby target within 2 tiles.")
            self._window.Element("status_bar").Update(
                "Stealing: no nearby target found"
            )
            return

        pack_id = ObjAtLayerEx(BpackLayer(), target_id)
        item_id = (
            inventory.find_type(inventory.ANY, container=pack_id) if pack_id else 0
        )
        if not item_id:
            logger.warning("Stealing: no stealable item found in target backpack.")
            self._window.Element("status_bar").Update(
                "Stealing: no item in target pack"
            )
            return

        CancelTarget()
        UseSkill(self._skill)
        if WaitForTarget(2000):
            TargetToObject(item_id)
