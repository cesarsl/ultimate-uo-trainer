"""Poisoning skill trainer module."""

from stealth import CancelTarget, UseSkill

from logger import logger
from packages.base import TargetedItemTrainer
from packages.client.inventory import find_type


class Poisoning(TargetedItemTrainer):
    """Poisoning Skill Trainer Thread"""

    _POISON_TYPE = 0x0F0A

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Poisoning", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        potion_id = find_type(self._POISON_TYPE)
        if not potion_id:
            logger.warning("Poisoning: no poison potion found in backpack.")
            self._window.Element("status_bar").Update(
                "Poisoning: no poison potion in backpack"
            )
            return

        target_id = self._get_target()
        if not target_id:
            logger.warning("Poisoning: no target weapon/item found.")
            self._window.Element("status_bar").Update(
                "Poisoning: no weapon/item found"
            )
            return

        CancelTarget()
        UseSkill(self._skill)
        if self._target_object(potion_id):
            self._target_object(target_id)
