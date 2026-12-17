"""Lockpicking skill trainer module."""

from stealth import (
    CancelTarget,
    TargetToObject,
    UseObject,
    WaitForTarget,
)

from logger import logger
from packages.base import BaseSkillTrainer
from packages.client.inventory import find_first, find_type


class Lockpicking(BaseSkillTrainer):
    """Lockpicking Skill Trainer Thread"""

    _LOCKPICK_TYPE = 0x14FC
    _BOX_TYPES = (
        0x09AA, 0x09AB, 0x0E40, 0x0E41, 0x0E42, 0x0E43, 0x0E7C, 0x0E7D, 0x0E80
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Lockpicking", wait_time=4.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        pick_id = find_type(self._LOCKPICK_TYPE)
        if not pick_id:
            logger.warning("Lockpicking: no lockpicks found in backpack.")
            self._window.Element("status_bar").Update(
                "Lockpicking: no lockpicks in backpack"
            )
            return

        box_id = find_first(self._BOX_TYPES, fallback=True)
        if not box_id:
            logger.warning("Lockpicking: no lockbox/chest found in backpack.")
            self._window.Element("status_bar").Update(
                "Lockpicking: no lockbox in backpack"
            )
            return

        CancelTarget()
        UseObject(pick_id)
        if WaitForTarget(2000):
            TargetToObject(box_id)
