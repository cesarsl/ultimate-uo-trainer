"""Snooping skill trainer module."""

from stealth import BpackLayer, ObjAtLayerEx, UseObject

from logger import logger
from packages.base import TargetedMobileTrainer


class Snooping(TargetedMobileTrainer):
    """Snooping Skill Trainer Thread"""

    _SEARCH_DISTANCE = 2
    _NOTORIETIES = (1, 7, 3, 2, 5, 6)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Snooping", wait_time=2.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        target_id = self._get_target()
        if not target_id:
            logger.warning("Snooping: no nearby NPC or player within 2 tiles.")
            self._window.Element("status_bar").Update(
                "Snooping: no nearby target found"
            )
            return

        pack_id = ObjAtLayerEx(BpackLayer(), target_id)
        if not pack_id:
            logger.warning("Snooping: target has no accessible backpack.")
            self._window.Element("status_bar").Update(
                "Snooping: target has no backpack"
            )
            return
        UseObject(pack_id)
