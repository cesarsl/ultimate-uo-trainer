"""Animal Taming skill trainer module."""

from packages.base import TargetedMobileTrainer


class AnimalTaming(TargetedMobileTrainer):
    """Animal Taming Skill Trainer Thread"""

    _NOTORIETIES = (4, 3, 1)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Animal Taming", wait_time=12.0)
