"""Item Identification skill trainer module."""

from packages.base import TargetedItemTrainer


class ItemIdentification(TargetedItemTrainer):
    """Item Identification Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Item Identification", wait_time=1.5)
