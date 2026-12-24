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
        before = gumps.snapshot()
        UseSkill(self._skill)
        # The server may close an older gump first, leaving the count unchanged.
        index = gumps.wait_for_last(self._stop_event, 2.0, before=before)
        if index is not None:
            gumps.click(index, 1, self._stop_event)
