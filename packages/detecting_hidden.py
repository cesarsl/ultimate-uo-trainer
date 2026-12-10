"""Detecting Hidden skill trainer module."""

from stealth import CancelTarget, Self, TargetToObject, UseSkill, WaitForTarget

from packages.base import BaseSkillTrainer


class DetectingHidden(BaseSkillTrainer):
    """Detecting Hidden Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Detecting Hidden", wait_time=10.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        CancelTarget()
        UseSkill(self._skill)
        if WaitForTarget(2000):
            TargetToObject(Self())
