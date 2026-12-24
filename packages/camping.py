"""Camping skill trainer module."""

from stealth import UseObject

from packages.base import BaseSkillTrainer
from packages.client.inventory import find_type


class Camping(BaseSkillTrainer):
    """Camping Skill Trainer Thread"""

    _KINDLING_TYPE = 0x0DE1

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Camping", wait_time=1.5)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        kindling_id = find_type(self._KINDLING_TYPE)
        if not kindling_id:
            self._skip("no kindling found in backpack")
            return
        UseObject(kindling_id)
