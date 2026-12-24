"""Stealth Skill skill trainer module."""

from stealth import Hidden, UseSkill

from logger import logger
from packages.base import BaseSkillTrainer
from packages.client import character


class StealthSkill(BaseSkillTrainer):
    """Stealth Skill Trainer Thread"""

    _MIN_HIDING_SKILL = 30.0
    _NOTICES = (
        (502727, "You could not hope to move quietly wearing this much armor."),
    )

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
            return self._stop_with_status(
                "prerequisite",
                f"Stealth requires Hiding >= {self._MIN_HIDING_SKILL:.1f} "
                f"({hiding_val:.1f})"
            )
        return True

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if not Hidden():
            UseSkill("Hiding")
            return
        # ServUO rolls up to 60 + 2 * armor rating; mage armor counts as 0.
        rating = (self._effective - 60) / 2
        if rating >= 0 and not self._hint:
            self._show_hint(f"gains need an armor rating above {rating:.0f}")
        self._begin_attempt()
        UseSkill(self._skill)
