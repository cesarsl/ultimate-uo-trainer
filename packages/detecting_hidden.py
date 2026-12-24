"""Detecting Hidden skill trainer module."""

from stealth import CancelTarget, Self, UseSkill

from packages.base import BaseSkillTrainer


class DetectingHidden(BaseSkillTrainer):
    """Detecting Hidden Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Detecting Hidden", wait_time=10.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        CancelTarget()
        UseSkill(self._skill)
        self._target_object(Self())
