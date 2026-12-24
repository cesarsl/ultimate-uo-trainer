"""Focus skill trainer module."""

from packages.base import BaseSkillTrainer
from packages.client import character


class Focus(BaseSkillTrainer):
    """Focus Passive Skill Monitor Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Focus", wait_time=2.0)

    def perform_skill(self) -> None:
        """Report when Focus, which gains only while regenerating, is idle."""
        if character.stamina_full() and character.mana() >= character.max_mana():
            self._skip("spend stamina or mana; no gains while both are full")
