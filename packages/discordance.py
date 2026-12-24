"""Discordance skill trainer module."""

from packages.bard import InstrumentMixin
from packages.base import TargetedMobileTrainer


class Discordance(InstrumentMixin, TargetedMobileTrainer):
    """Discordance Skill Trainer Thread"""

    _SEARCH_DISTANCE = 8
    _REFUSALS = ((1049535, "A song of discord would have no effect on that."),)
    # A discorded creature cannot be used again until the effect ends.
    _RETRY_LATER = (
        (1049537, "That creature is already in discord."),
        (1049539, "You play jarring music, suppressing your target's strength."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Discordance", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        self._ready_instrument()
        super().perform_skill()
