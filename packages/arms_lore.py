"""Arms Lore skill trainer module."""

from packages.base import TargetedItemTrainer


class ArmsLore(TargetedItemTrainer):
    """Arms Lore Skill Trainer Thread"""

    _REFUSALS = ((500352, "This is neither weapon nor armor."),)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Arms Lore", wait_time=1.5)
