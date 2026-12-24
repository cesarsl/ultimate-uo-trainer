"""Snooping skill trainer module."""

from stealth import (
    BpackLayer,
    GetType,
    IsNPC,
    MobileCanBeRenamed,
    ObjAtLayerEx,
    UseObject,
)

from packages.base import TargetedMobileTrainer

# Pack horse, pack llama and giant beetle.
_PACK_ANIMALS = frozenset((0x123, 0x124, 0x317))


class Snooping(TargetedMobileTrainer):
    """Snooping Skill Trainer Thread"""

    _SEARCH_DISTANCE = 1
    _NOTORIETIES = (1, 7, 3, 2, 5, 6)
    _REFUSALS = (
        (500209, "You cannot peek into the container."),
        (1001018, "You cannot perform negative acts on your target."),
    )
    _RETRY_LATER = ((500446, "That is too far away."),)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Snooping", wait_time=2.5)

    def _accepts(self, serial: int) -> bool:
        """ServUO ignores snooping on NPCs, except another player's pack animal."""
        if not IsNPC(serial):
            return True
        return GetType(serial) in _PACK_ANIMALS and not MobileCanBeRenamed(serial)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        target_id = self._get_target()
        if not target_id:
            self._no_target("player or pack animal")
            return

        pack_id = ObjAtLayerEx(BpackLayer(), target_id)
        if not pack_id:
            self._pass_over(target_id, "no backpack", self._RETRY_SECONDS)
            self._skip("target has no backpack")
            return
        self._begin_attempt(target_id)
        UseObject(pack_id)
