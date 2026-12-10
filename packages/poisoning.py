"""Poisoning skill trainer module."""

from stealth import (
    Backpack,
    CancelTarget,
    FindItem,
    FindType,
    TargetToObject,
    UseSkill,
    WaitForTarget,
)

from logger import logger
from packages.base import TargetedItemTrainer


class Poisoning(TargetedItemTrainer):
    """Poisoning Skill Trainer Thread"""

    _POISON_TYPE = 0x0F0A

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Poisoning", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        potion_id = FindType(self._POISON_TYPE, Backpack()) or FindItem()
        if not potion_id:
            logger.warning("Poisoning: no poison potion found in backpack.")
            self._window.Element("status_bar").Update(
                "Poisoning: no poison potion in backpack"
            )
            return

        if not self._target_id:
            self._target_id = self._find_target_item()
        if not self._target_id:
            logger.warning("Poisoning: no target weapon/item found.")
            self._window.Element("status_bar").Update(
                "Poisoning: no weapon/item found"
            )
            return

        CancelTarget()
        UseSkill(self._skill)
        if WaitForTarget(2000):
            TargetToObject(potion_id)
            if WaitForTarget(2000):
                TargetToObject(self._target_id)
