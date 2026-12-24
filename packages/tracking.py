"""Tracking skill trainer module."""

from stealth import UseSkill

from packages.base import BaseSkillTrainer
from packages.client import gumps


class Tracking(BaseSkillTrainer):
    """Tracking Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Tracking", wait_time=10.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        before = gumps.count()
        UseSkill(self._skill)
        index = gumps.wait_for_last(self._stop_event, 2.0, minimum=before + 1)
        if index is not None:
            gumps.click(index, 1, self._stop_event)
