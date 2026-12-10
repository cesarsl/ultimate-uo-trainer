"""Remove Trap skill trainer module."""

from stealth import (
    Backpack,
    CancelTarget,
    FindItem,
    FindTypesArrayEx,
    TargetToObject,
    UseSkill,
    WaitForTarget,
)

from logger import logger
from packages.base import BaseSkillTrainer


class RemoveTrap(BaseSkillTrainer):
    """Remove Trap Skill Trainer Thread"""

    _BOX_TYPES = (
        0x09AA, 0x09AB, 0x0E40, 0x0E41, 0x0E42, 0x0E43, 0x0E7C, 0x0E7D, 0x0E80
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Remove Trap", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        box_id = (
            FindTypesArrayEx(self._BOX_TYPES, [0xFFFF], [Backpack()], True)
            or FindItem()
        )
        if not box_id:
            logger.warning("Remove Trap: no trapped box found in backpack.")
            self._window.Element("status_bar").Update(
                "Remove Trap: no box found in backpack"
            )
            return

        CancelTarget()
        UseSkill(self._skill)
        if WaitForTarget(2000):
            TargetToObject(box_id)
