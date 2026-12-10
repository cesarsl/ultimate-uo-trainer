"""Peacemaking skill trainer module."""

from stealth import CancelTarget, Self, TargetToObject, UseSkill, WaitForTarget

from packages.base import BaseSkillTrainer


class Peacemaking(BaseSkillTrainer):
    """Peacemaking Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Peacemaking", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        CancelTarget()
        UseSkill(self._skill)
        if WaitForTarget(2000):
            TargetToObject(Self())
