"""Healing skill trainer module."""

from stealth import CancelTarget, Self, UseObject

from packages.base import BaseSkillTrainer
from packages.client import character
from packages.client.inventory import find_type


class Healing(BaseSkillTrainer):
    """Healing Skill Trainer Thread"""

    _BANDAGE_TYPE = 0x0E21

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Healing", wait_time=10.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        bandage_id = find_type(self._BANDAGE_TYPE)
        if not bandage_id:
            self._skip("no bandages found in backpack")
            return
        current, maximum = character.health()
        if 0 < maximum <= current and not character.poisoned():
            self._skip("waiting for damage, at full health")
            return
        CancelTarget()
        UseObject(bandage_id)
        self._target_object(Self())
