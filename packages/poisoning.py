"""Poisoning skill trainer module."""

from stealth import Backpack, CancelTarget, UseSkill

from packages.base import TargetedItemTrainer
from packages.client import inventory

# Potion name cliloc: (minimum, maximum) skill from ServUO's *PoisonPotion.cs.
_POTION_SKILLS = {
    1041322: (0.0, 60.0),
    1041323: (30.0, 70.0),
    1041324: (60.0, 100.0),
    1041325: (80.0, 100.0),
}
# Weapons with Infectious Strike, and both ninja throwing weapons.
_WEAPON_TYPES = (
    0x0902, 0x406A, 0x08FD, 0x4068, 0x0EC2, 0x0EC3, 0x0F51, 0x0F52, 0x13F6,
    0x13F7, 0x1400, 0x1401, 0x26BE, 0x26C8, 0x26BF, 0x26C9, 0x27AC, 0x2806,
    0x2D21, 0x2D2D, 0x48AE, 0x48AF, 0x48B6, 0x48B7, 0x48BC, 0x48BD, 0x48C8,
    0x48C9,
)


class Poisoning(TargetedItemTrainer):
    """Poisoning Skill Trainer Thread"""

    _POISON_TYPE = 0x0F0A
    _REFUSALS = (
        (1060204, "You cannot poison that!"),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Poisoning", wait_time=10.5)

    def _find_target_item(self) -> int:
        excluded = self._excluded()
        return inventory.equipped(
            _WEAPON_TYPES, exclude=excluded
        ) or inventory.find_first(_WEAPON_TYPES, exclude=excluded)

    def _find_potion(self, first: int) -> int:
        """Choose the potion closest to an even chance; 0 if none can gain.

        ServUO uses up the potion even when the skill is outside its range.
        """
        best = 0
        best_miss = None
        recognized = False
        for potion in inventory.find_ids(Backpack(), (self._POISON_TYPE,)):
            for cliloc in inventory.tooltip_ids(potion) & _POTION_SKILLS.keys():
                recognized = True
                low, high = _POTION_SKILLS[cliloc]
                if not low <= self._effective < high:
                    continue
                miss = abs((self._effective - low) / (high - low) - 0.5)
                if best_miss is None or miss < best_miss:
                    best, best_miss = potion, miss
        return best if recognized else first

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        first = inventory.find_type(self._POISON_TYPE)
        if not first:
            self._skip("no poison potion in backpack")
            return
        potion_id = self._find_potion(first)
        if not potion_id:
            self._skip(f"no poison potion that can gain at {self._effective:.1f}")
            return

        target_id = self._get_target()
        if not target_id:
            self._skip("no infectious weapon found; use Pick Target for food")
            return

        CancelTarget()
        self._begin_attempt(target_id)
        UseSkill(self._skill)
        if self._target_object(potion_id):
            self._target_object(target_id)
