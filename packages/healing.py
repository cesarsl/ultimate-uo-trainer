"""Healing skill trainer module."""

from stealth import (
    CancelTarget,
    Self,
    TargetToObject,
    UseObject,
    WaitForTarget,
)

from logger import logger
from packages.base import BaseSkillTrainer
from packages.client.inventory import find_type


class Healing(BaseSkillTrainer):
    """Healing Skill Trainer Thread"""

    _BANDAGE_TYPE = 0x0E21

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Healing", wait_time=10.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        bandage_id = find_type(self._BANDAGE_TYPE)
        if not bandage_id:
            logger.warning("Healing: no bandages found in backpack.")
            self._window.Element("status_bar").Update(
                "Healing: no bandages found in backpack"
            )
            return
        CancelTarget()
        UseObject(bandage_id)
        if WaitForTarget(2000):
            TargetToObject(Self())
