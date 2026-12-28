"""Veterinary skill trainer module."""

from stealth import CancelTarget, GetHP, GetMaxHP, GetType, IsPoisoned, UseObject

from packages.base import TargetedMobileTrainer
from packages.client.inventory import find_type

# Human, elf and gargoyle bodies. Bandaging these uses Healing instead.
_PEOPLE = frozenset((0x190, 0x191, 0x25D, 0x25E, 0x29A, 0x29B))


class Veterinary(TargetedMobileTrainer):
    """Veterinary Skill Trainer Thread"""

    _BANDAGE_TYPE = 0x0E21
    _SEARCH_DISTANCE = 2
    _NOTORIETIES = (4, 1, 2, 3, 5, 6)
    _REFUSALS = (
        (500970, "Bandages cannot be used on that."),
        (500951, "You cannot heal that."),
        (1001017, "You cannot perform beneficial acts on your target."),
    )
    _RETRY_LATER = (
        (500955, "That being is not damaged!"),
        (500295, "You are too far away to do that."),
    )
    _RETRY_SECONDS = 15.0

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Veterinary", wait_time=10.0)

    def _accepts(self, serial: int) -> bool:
        if GetType(serial) in _PEOPLE:
            return False
        # Stealth reports 0 until the server has sent this mobile's health.
        maximum = GetMaxHP(serial)
        return not 0 < maximum <= GetHP(serial) or bool(IsPoisoned(serial))

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        bandage_id = find_type(self._BANDAGE_TYPE)
        if not bandage_id:
            self._skip("no bandages found in backpack")
            return

        target_id = self._get_target()
        if not target_id:
            self._no_target("injured pet/animal")
            return

        CancelTarget()
        self._begin_attempt(target_id)
        UseObject(bandage_id)
        self._target_object(target_id)
