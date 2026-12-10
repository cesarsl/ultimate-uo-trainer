"""Tracking skill trainer module."""

from stealth import GetGumpsCount, NumGumpButton, UseSkill

from packages.base import BaseSkillTrainer


class Tracking(BaseSkillTrainer):
    """Tracking Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Tracking", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        before = GetGumpsCount()
        UseSkill(self._skill)
        self._stop_event.wait(0.3)
        if GetGumpsCount() > before:
            NumGumpButton(GetGumpsCount() - 1, 1)
