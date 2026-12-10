"""Camping skill trainer module."""

from stealth import Backpack, FindItem, FindType, UseObject

from logger import logger
from packages.base import BaseSkillTrainer


class Camping(BaseSkillTrainer):
    """Camping Skill Trainer Thread"""

    _KINDLING_TYPE = 0x0DE1

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Camping", wait_time=1.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        kindling_id = FindType(self._KINDLING_TYPE, Backpack()) or FindItem()
        if not kindling_id:
            logger.warning("Camping: no kindling found in backpack.")
            self._window.Element("status_bar").Update(
                "Camping: no kindling found in backpack"
            )
            return
        UseObject(kindling_id)
