"""Veterinary skill trainer module."""

from stealth import (
    Backpack,
    CancelTarget,
    FindItem,
    FindType,
    TargetToObject,
    UseObject,
    WaitForTarget,
)

from logger import logger
from packages.base import TargetedMobileTrainer


class Veterinary(TargetedMobileTrainer):
    """Veterinary Skill Trainer Thread"""

    _BANDAGE_TYPE = 0x0E21
    _NOTORIETIES = (4, 1, 2, 3, 5, 6)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Veterinary", wait_time=10.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        bandage_id = FindType(self._BANDAGE_TYPE, Backpack()) or FindItem()
        if not bandage_id:
            logger.warning("Veterinary: no bandages found in backpack.")
            self._window.Element("status_bar").Update(
                "Veterinary: no bandages found in backpack"
            )
            return

        target_id = self._get_target()
        if not target_id:
            logger.warning(
                "Veterinary: no nearby pet/animal within %d tiles.",
                self._SEARCH_DISTANCE,
            )
            self._window.Element("status_bar").Update(
                "Veterinary: no nearby pet/animal found"
            )
            return

        CancelTarget()
        UseObject(bandage_id)
        if WaitForTarget(2000):
            TargetToObject(target_id)
