"""Begging skill trainer module."""

from packages.base import TargetedMobileTrainer


class Begging(TargetedMobileTrainer):
    """Begging Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Begging", wait_time=10.0)
