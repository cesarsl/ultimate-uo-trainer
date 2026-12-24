"""Herding skill trainer module."""

from stealth import CancelTarget, Self, UseObject

from packages.base import TargetedMobileTrainer
from packages.client import inventory


class Herding(TargetedMobileTrainer):
    """Herding Skill Trainer Thread"""

    _CROOK_TYPE = 0x0E81
    _NOTORIETIES = (4, 1, 3, 7, 2, 5, 6)
    _REFUSALS = (
        (502467, "That animal looks tame already."),
        (502468, "That is not a herdable animal."),
        (502471, "That wasn't even challenging."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Herding", wait_time=1.5)

    def _find_crook(self) -> int:
        crook = (self._CROOK_TYPE,)
        return inventory.equipped(crook) or inventory.find_type(self._CROOK_TYPE)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        crook_id = self._find_crook()
        if not crook_id:
            self._skip("no Shepherd's Crook found")
            return

        target_id = self._get_target()
        if not target_id:
            self._no_target("animal")
            return

        CancelTarget()
        self._begin_attempt(target_id)
        UseObject(crook_id)
        if self._target_object(target_id):
            self._target_object(Self())
