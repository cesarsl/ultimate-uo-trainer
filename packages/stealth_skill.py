"""Stealth Skill skill trainer module."""

from stealth import Hidden, UseSkill

from logger import logger
from packages.base import BaseSkillTrainer
from packages.client import character


class StealthSkill(BaseSkillTrainer):
    """Stealth Skill Trainer Thread"""

    _MIN_HIDING_SKILL = 30.0

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Stealth", wait_time=11.0)

    def _can_continue(self) -> bool:
        if not super()._can_continue():
            return False
        hiding_val = character.skill_value("Hiding")
        if hiding_val < self._MIN_HIDING_SKILL:
            logger.warning(
                "Stopping %s: Hiding must be at least %.1f (currently %.1f).",
                self._skill,
                self._MIN_HIDING_SKILL,
                hiding_val,
            )
            self._window.Element("status_bar").Update(
                f"Stealth requires Hiding >= {self._MIN_HIDING_SKILL:.1f} "
                f"({hiding_val:.1f})"
            )
            return False
        return True

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if not Hidden():
            UseSkill("Hiding")
            return
        UseSkill(self._skill)
