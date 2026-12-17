"""Spell selection, mana recovery and targeting for spellcasting trainers."""

from __future__ import annotations

from stealth import CancelTarget, Cast, UseSkill, WaitTargetSelf

from logger import logger
from packages.base import BaseSkillTrainer
from packages.client import character
from packages.servuo_data import SpellBracket, servuo_spell_plan


class SpellCasterTrainer(BaseSkillTrainer):
    """Cast the current bracket's spell or meditate when mana is low."""

    _SPELLS: tuple[SpellBracket, ...] = ()

    def _select_spell(self) -> SpellBracket:
        for spell in self._SPELLS:
            if self._current < spell.max_skill:
                return spell
        return self._SPELLS[-1]

    def perform_skill(self) -> None:
        """Queue self-targeting only when the selected spell needs it."""
        spell = self._select_spell()
        current_mana = character.mana()
        if current_mana < spell.mana_cost:
            maximum = character.max_mana()
            logger.info(
                "%s: low mana (%d/%d) for %s, meditating.",
                self._skill,
                current_mana,
                maximum,
                spell.name,
            )
            self._set_status(
                f"{self._skill}: meditating ({current_mana}/{maximum} mana)"
            )
            UseSkill("Meditation")
            return

        CancelTarget()
        if spell.self_target:
            WaitTargetSelf()
        Cast(spell.name)


def make_spell_trainer(
    skill_name: str, plan, *, wait_time: float = 3.5, check_low_hp: bool = False
) -> type[SpellCasterTrainer]:
    """Bind a validated ServUO spell plan and session settings to one skill."""
    spells = servuo_spell_plan(skill_name, plan)

    class _SkillSpellTrainer(SpellCasterTrainer):
        _SPELLS = spells
        _CHECK_LOW_HP = check_low_hp

        def __init__(self, window) -> None:
            super().__init__(window, skill_name=skill_name, wait_time=wait_time)

    _SkillSpellTrainer.__name__ = skill_name.replace(" ", "")
    _SkillSpellTrainer.__doc__ = f"{skill_name} skill trainer."
    return _SkillSpellTrainer
