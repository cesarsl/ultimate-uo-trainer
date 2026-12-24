"""Lockpicking skill trainer module."""

from stealth import CancelTarget, UseObject

from packages.base import BaseSkillTrainer
from packages.client.inventory import find_first, find_type


class Lockpicking(BaseSkillTrainer):
    """Lockpicking Skill Trainer Thread"""

    _PICK_TARGET = True
    _LOCKPICK_TYPE = 0x14FC
    _BOX_TYPES = (
        0x09AA, 0x09AB, 0x0E40, 0x0E41, 0x0E42, 0x0E43, 0x0E7C, 0x0E7D, 0x0E80
    )
    _REFUSALS = (
        (502073, "This lock cannot be picked by normal means"),
        (502072, "You don't see how that lock can be manipulated."),
    )
    # The player can lock the box again.
    _RETRY_LATER = (
        (502069, "This does not appear to be locked."),
        (502076, "The lock quickly yields to your skill."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Lockpicking", wait_time=4.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        pick_id = find_type(self._LOCKPICK_TYPE)
        if not pick_id:
            self._skip("no lockpicks in backpack")
            return

        excluded = self._excluded()
        box_id = self._custom_target_id or find_first(
            self._BOX_TYPES, exclude=excluded, fallback=True
        )
        if not box_id:
            self._skip(
                "no locked box within your skill left in backpack"
                if excluded
                else "no lockbox in backpack"
            )
            return

        CancelTarget()
        self._begin_attempt(box_id)
        UseObject(pick_id)
        self._target_object(box_id)
