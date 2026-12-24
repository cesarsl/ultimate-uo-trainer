"""Anatomy skill trainer module."""

from packages.base import TargetedMobileTrainer


class Anatomy(TargetedMobileTrainer):
    """Anatomy Skill Trainer Thread"""

    _SEARCH_DISTANCE = 8
    _REFUSALS = (
        (500322, "This person looks fine to me, though he may have some news"),
        (500326, "That cannot be inspected."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Anatomy", wait_time=1.5)
