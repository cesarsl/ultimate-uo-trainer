"""Herding skill trainer module."""

from stealth import (
    Backpack,
    CancelTarget,
    FindItem,
    FindType,
    GetType,
    LhandLayer,
    ObjAtLayer,
    RhandLayer,
    Self,
    TargetToObject,
    UseObject,
    WaitForTarget,
)

from logger import logger
from packages.base import TargetedMobileTrainer


class Herding(TargetedMobileTrainer):
    """Herding Skill Trainer Thread"""

    _CROOK_TYPE = 0x0E81
    _NOTORIETIES = (4, 1, 3, 7, 2, 5, 6)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Herding", wait_time=1.5)
        self._crook_id = 0

    def _find_crook(self) -> int:
        for layer in (RhandLayer(), LhandLayer()):
            item_id = ObjAtLayer(layer)
            if item_id and GetType(item_id) == self._CROOK_TYPE:
                return item_id
        return FindType(self._CROOK_TYPE, Backpack()) or FindItem()

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if not self._crook_id:
            self._crook_id = self._find_crook()
        if not self._crook_id:
            logger.warning("Herding: no Shepherd's Crook found.")
            self._window.Element("status_bar").Update(
                "Herding: no Shepherd's Crook found"
            )
            return

        target_id = self._get_target()
        if not target_id:
            logger.warning(
                "Herding: no nearby animal within %d tiles.",
                self._SEARCH_DISTANCE,
            )
            self._window.Element("status_bar").Update("Herding: no nearby animal found")
            return

        CancelTarget()
        UseObject(self._crook_id)
        if WaitForTarget(2000):
            TargetToObject(target_id)
            if WaitForTarget(2000):
                TargetToObject(Self())
