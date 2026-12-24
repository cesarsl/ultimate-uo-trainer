"""Provocation skill trainer module."""

from stealth import (
    CancelTarget,
    Ignore,
    Self,
    SetFindDistance,
    UseSkill,
)

from logger import logger
from packages.base import TargetedMobileTrainer
from packages.client.targeting import mobile_ids


class Provocation(TargetedMobileTrainer):
    """Provocation Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Provocation", wait_time=10.5)

    def _find_two_targets(self):
        SetFindDistance(self._SEARCH_DISTANCE)
        me = Self()
        Ignore(me)
        targets = [self._custom_target_id] if self._custom_target_id else []
        for noto in self._NOTORIETIES:
            for obj_id in mobile_ids(noto):
                if obj_id and obj_id != me and obj_id not in targets:
                    targets.append(obj_id)
                    if len(targets) == 2:
                        return targets
        return targets

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        targets = self._find_two_targets()
        if len(targets) < 2:
            logger.warning("Provocation: need at least 2 nearby mobiles.")
            self._window.Element("status_bar").Update(
                "Provocation: need 2 nearby mobiles"
            )
            return

        CancelTarget()
        UseSkill(self._skill)
        if self._target_object(targets[0]):
            self._target_object(targets[1])
