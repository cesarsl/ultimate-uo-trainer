"""Meditation skill trainer module."""

from packages.base import BaseSkillTrainer
from packages.client import character


class Meditation(BaseSkillTrainer):
    """Meditation Skill Trainer Thread"""

    _NOTICES = (
        (500135, "Regenerative forces cannot penetrate your armor."),
        (502626, "Your hands must be free to cast spells or meditate"),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Meditation", wait_time=10.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if character.mana() >= character.max_mana():
            self._skip("spend mana; no gains while it is full")
            return
        self._begin_attempt()
        super().perform_skill()
