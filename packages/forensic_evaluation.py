"""Forensic Evaluation skill trainer module."""

from stealth import Ground, SetFindDistance

from packages.base import TargetedMobileTrainer
from packages.client.inventory import find_type

_CORPSE_TYPE = 0x2006


class ForensicEvaluation(TargetedMobileTrainer):
    """Forensic Evaluation Skill Trainer Thread"""

    # ServUO checks corpses from 30 to 55 and mobiles from 36 to 100.
    _MIN_SKILL = 30.0
    _MOBILE_SKILL = 36.0
    _CORPSE_MAX = 55.0

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Forensic Evaluation", wait_time=1.5)

    def _get_target(self) -> int:
        if self._custom_target_id:
            return self._custom_target_id
        if self._effective < self._CORPSE_MAX:
            SetFindDistance(self._SEARCH_DISTANCE)
            corpse = find_type(_CORPSE_TYPE, container=Ground())
            if corpse:
                return corpse
        if self._effective < self._MOBILE_SKILL:
            return 0
        return super()._get_target()

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if self._effective < self._MIN_SKILL:
            self._skip(f"no gains below {self._MIN_SKILL:.0f}; buy skill from an NPC")
            return
        super().perform_skill()

    def _no_target(self, wanted: str = "target") -> None:
        if self._effective < self._MOBILE_SKILL:
            wanted = f"corpse (needed below {self._MOBILE_SKILL:.0f})"
        super()._no_target(wanted)
