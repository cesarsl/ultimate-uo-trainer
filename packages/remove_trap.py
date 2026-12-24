"""Remove Trap skill trainer module."""

from stealth import CancelTarget, UseSkill

from packages.base import BaseSkillTrainer
from packages.client.inventory import find_first


class RemoveTrap(BaseSkillTrainer):
    """Remove Trap Skill Trainer Thread"""

    _PICK_TARGET = True
    _BOX_TYPES = (
        0x09AA, 0x09AB, 0x0E40, 0x0E41, 0x0E42, 0x0E43, 0x0E7C, 0x0E7D, 0x0E80
    )
    _REFUSALS = (
        (502816, "You feel that such an action would be inappropriate."),
        (1159010, "That is not your chest!"),
    )
    # The player can trap or unlock the box again.
    _RETRY_LATER = (
        (502373, "That doesn't appear to be trapped."),
        (502377, "You successfully render the trap harmless."),
        (501283, "That is locked."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Remove Trap", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        excluded = self._excluded()
        box_id = self._custom_target_id or find_first(
            self._BOX_TYPES, exclude=excluded, fallback=True
        )
        if not box_id:
            self._skip(
                "no trapped, unlocked box left in backpack"
                if excluded
                else "no box found in backpack"
            )
            return

        CancelTarget()
        self._begin_attempt(box_id)
        UseSkill(self._skill)
        self._target_object(box_id)
