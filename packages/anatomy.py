"""Anatomy skill trainer module."""

from packages.base import TargetedMobileTrainer


class Anatomy(TargetedMobileTrainer):
    """Anatomy Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Anatomy", wait_time=1.5)
