"""Combat skill trainer module."""

from stealth import Attack, LhandLayer, ObjAtLayer, SetWarMode

from packages.base import TargetedMobileTrainer
from packages.client import character, inventory

# Weapon tooltip lines: "skill required: ..." (BaseWeapon.cs).
_WEAPON_SKILLS = {
    "Swordsmanship": 1061172,
    "Mace Fighting": 1061173,
    "Fencing": 1061174,
    "Archery": 1061175,
    "Throwing": 1112075,
}
_BEST_SKILL = 1060400  # use best weapon skill
_TWO_HANDED = 1061171
# Armor/shield tooltip lines (BaseShield -> BaseArmor). Excludes torches/books.
_SHIELD_CLILOCS = frozenset({
    1060445,  # cold resist
    1060446,  # energy resist
    1060447,  # fire resist
    1060448,  # physical resist
    1060449,  # poison resist
    1060639,  # durability
})


def _equipment_problem(skill: str) -> str:
    """Explain why the held items cannot raise the skill, or return ""."""
    if skill not in _WEAPON_SKILLS and skill not in ("Wrestling", "Parrying"):
        return ""
    required = frozenset(_WEAPON_SKILLS.values())
    tooltips = [inventory.tooltip_ids(serial) for serial in inventory.held()]
    weapon = next((ids for ids in tooltips if ids & required), frozenset())
    if skill == "Wrestling":
        return "unequip your weapon" if weapon else ""
    if skill == "Parrying":
        shield = ObjAtLayer(LhandLayer())
        if shield:
            shield_ids = inventory.tooltip_ids(shield)
            if not shield_ids or (
                not shield_ids & required and shield_ids & _SHIELD_CLILOCS
            ):
                return ""
        # Without a shield, ServUO checks the skill only when Bushido's parry
        # chance is the higher one, and never for ranged weapons.
        bushido = 51.42 if _TWO_HANDED in weapon else 60.0
        ranged = {_WEAPON_SKILLS["Archery"], _WEAPON_SKILLS["Throwing"]}
        if (
            weapon
            and not weapon & ranged
            and character.effective_skill("Bushido") > bushido
        ):
            return ""
        return "equip a shield"
    if weapon & {_WEAPON_SKILLS[skill], _BEST_SKILL}:
        return ""
    if tooltips and not weapon and not all(tooltips):
        return ""  # The tooltip has not arrived yet.
    return f"equip a weapon that uses {skill}"


class CombatTrainer(TargetedMobileTrainer):
    """Base trainer for combat skills against nearby attackable mobiles."""

    _SEARCH_DISTANCE = 8
    _NOTORIETIES = (4, 3, 5, 6)
    _CHECK_LOW_HP = True

    def __init__(self, window, skill_name: str) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=2.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        problem = _equipment_problem(self._skill)
        if problem:
            self._skip(problem)
            return
        target_id = self._get_target()
        if not target_id:
            self._no_target()
            return
        SetWarMode(True)
        Attack(target_id)


def make_combat_trainer(skill_name: str):
    """Create a CombatTrainer subclass bound to a specific combat skill."""

    class _SkillCombatTrainer(CombatTrainer):
        def __init__(self, window) -> None:
            super().__init__(window, skill_name=skill_name)

    _SkillCombatTrainer.__name__ = skill_name.replace(" ", "")
    _SkillCombatTrainer.__doc__ = f"{skill_name} Skill Trainer Thread"
    return _SkillCombatTrainer


Archery = make_combat_trainer("Archery")
Fencing = make_combat_trainer("Fencing")
MaceFighting = make_combat_trainer("Mace Fighting")
Parrying = make_combat_trainer("Parrying")
Swordsmanship = make_combat_trainer("Swordsmanship")
Tactics = make_combat_trainer("Tactics")
Throwing = make_combat_trainer("Throwing")
Wrestling = make_combat_trainer("Wrestling")
