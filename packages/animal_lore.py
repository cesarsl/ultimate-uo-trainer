"""Animal Lore skill trainer module."""

from packages.base import TargetedMobileTrainer


class AnimalLore(TargetedMobileTrainer):
    """Animal Lore Skill Trainer Thread"""

    _NOTORIETIES = (4, 1, 3, 7, 2, 5, 6)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Animal Lore", wait_time=1.5)
