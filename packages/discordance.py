"""Discordance skill trainer module."""

from packages.base import TargetedMobileTrainer


class Discordance(TargetedMobileTrainer):
    """Discordance Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Discordance", wait_time=10.5)
