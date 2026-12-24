"""Musicianship skill trainer module."""

from stealth import UseObject

from packages.bard import INSTRUMENT_TYPES
from packages.base import BaseSkillTrainer
from packages.client.inventory import find_first


class Musicianship(BaseSkillTrainer):
    """Musicianship Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Musicianship", wait_time=7.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        # Look each time: instruments wear out and are deleted.
        instrument_id = find_first(INSTRUMENT_TYPES, fallback=True)
        if not instrument_id:
            self._skip("no instrument found in backpack")
            return
        UseObject(instrument_id)
