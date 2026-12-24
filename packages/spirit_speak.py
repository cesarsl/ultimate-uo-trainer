"""Spirit Speak skill trainer module."""

from packages.base import BaseSkillTrainer


class SpiritSpeak(BaseSkillTrainer):
    """Spirit Speak Skill Trainer Thread"""

    # It costs 10 mana unless a corpse is within 3 tiles.
    _NOTICES = ((1061285, "You lack the mana required to use this skill."),)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Spirit Speak", wait_time=10.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        self._begin_attempt()
        super().perform_skill()
