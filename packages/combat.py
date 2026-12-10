"""Combat skill trainer module."""

from stealth import Attack, SetWarMode

from logger import logger
from packages.base import TargetedMobileTrainer


class CombatTrainer(TargetedMobileTrainer):
    """Base trainer for combat skills against nearby attackable mobiles."""

    _SEARCH_DISTANCE = 8
    _NOTORIETIES = (4, 3, 5, 6)
    _CHECK_LOW_HP = True

    def __init__(self, window, skill_name: str) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=2.0)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        target_id = self._get_target()
        if not target_id:
            logger.warning("%s: no nearby attackable target.", self._skill)
            self._window.Element("status_bar").Update(
                f"{self._skill}: no nearby target found"
            )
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
