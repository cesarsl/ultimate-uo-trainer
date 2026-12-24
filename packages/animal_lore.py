"""Animal Lore skill trainer module."""

from packages.base import TargetedMobileTrainer
from packages.client import gumps


class AnimalLore(TargetedMobileTrainer):
    """Animal Lore Skill Trainer Thread"""

    _SEARCH_DISTANCE = 8
    _NOTORIETIES = (4, 1, 3, 7, 2, 5, 6)
    _REFUSALS = (
        (500329, "That's not an animal!"),
        (500331, "The spirits of the dead are not the province of animal lore."),
        (1049674, "At your skill level, you can only lore tamed creatures."),
        (
            1049675,
            "At your skill level, you can only lore tamed or tameable creatures.",
        ),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Animal Lore", wait_time=2.0)
        self._gumps_before = None

    def _close_lore_gumps(self) -> None:
        """Close our result; ServUO refuses the skill while it is open."""
        if self._gumps_before is not None:
            opened = gumps.new_since(self._gumps_before)
            if opened is None:
                opened = range(self._gumps_before[0], gumps.count())
            for index in sorted(opened, reverse=True):
                gumps.click(index, 0, self._stop_event)
        self._gumps_before = gumps.snapshot()

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        self._close_lore_gumps()
        super().perform_skill()
