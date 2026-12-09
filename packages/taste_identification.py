"""Taste Identification skill trainer module."""

from packages.base import TargetedItemTrainer


class TasteIdentification(TargetedItemTrainer):
    """Taste Identification Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Taste Identification", wait_time=1.5)
