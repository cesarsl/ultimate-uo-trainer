"""Spell selection, mana recovery and targeting for spellcasting trainers."""

from __future__ import annotations

from time import monotonic

from stealth import (
    CancelTarget,
    Cast,
    GetBuffBarInfo,
    IsActiveSpellAbility,
    TargetToObject,
    UseSkill,
    WaitTargetSelf,
)

from packages.base import BaseSkillTrainer
from packages.client import character, inventory, journal
from packages.servuo_data import SpellBracket, servuo_spell_plan

from .requirements import blocked_reason, fizzled_since, needs_weapon, rejection_since

# ServUO calls this spell Air Elemental. Stealth's Spell enum uses SummonAirElemental.
_CAST_NAMES = {"Air Elemental": "Summon Air Elemental"}
_FOLLOWERS = {"Air Elemental": 2, "Mirror Image": 1}


class SpellCasterTrainer(BaseSkillTrainer):
    """Cast the current bracket's spell or wait for its prerequisites."""

    _SPELLS: tuple[SpellBracket, ...] = ()
    _MIN_TRAINING_SKILL = 0.0

    def __init__(self, emit, skill_name: str, wait_time: float) -> None:
        super().__init__(emit, skill_name=skill_name, wait_time=wait_time)
        self._pending_cast = None
        self._ready_at = {}
        self._summon_until = {}
        self._status = ""

    def _activity(self) -> str:
        return self._status or super()._activity()

    @classmethod
    def select_spell(cls, effective: float) -> SpellBracket | None:
        """Return the spell bracket for *effective* skill, or None."""
        if effective < cls._MIN_TRAINING_SKILL:
            return None
        return next((s for s in cls._SPELLS if effective < s.max_skill), None)

    def _select_spell(self) -> SpellBracket | None:
        return self.select_spell(self._effective)

    def _stop_spell(self, detail: str) -> None:
        self._stop_with_status("spell", f"{self._skill}: {detail}")

    def _waiting(self, spell: SpellBracket) -> bool:
        name = spell.name
        now = monotonic()
        if name == "Gift of Renewal" and any(
            inventory.record_field(buff, "ClilocID1") == 1031602
            for buff in GetBuffBarInfo() or ()
        ):
            # ServUO starts a further 60-second lockout when the buff ends.
            self._ready_at[name] = now + 60 + self._wait_time
        if now < self._ready_at.get(name, 0):
            self._status = f"Waiting for {name} cooldown"
            return True
        if name in _FOLLOWERS:
            maximum = character.extended_value("PetsMax")
            used = character.extended_value("PetsCurrent")
            if maximum and used is not None and maximum - used < _FOLLOWERS[name]:
                if now >= self._summon_until.get(name, 0):
                    self._stop_spell(f"{name} needs {_FOLLOWERS[name]} free pet slots")
                else:
                    self._status = f"Waiting for {name} follower slots"
                return True
        return False

    def perform_skill(self) -> None:
        """Check eligibility before sending any target or spell to the client."""
        self._status = ""
        if self._pending_cast:
            previous, index = self._pending_cast
            self._pending_cast = None
            rejection = rejection_since(index)
            if rejection:
                self._stop_spell(f"{previous} — {rejection}")
                return
            if fizzled_since(index):
                self._ready_at.pop(previous, None)
                self._summon_until.pop(previous, None)
        spell = self._select_spell()
        if spell is None:
            self._stop_spell(
                f"need effective skill from {self._MIN_TRAINING_SKILL:.1f} "
                f"to below {self._SPELLS[-1].max_skill:.1f} "
                f"(currently {self._effective:.1f})"
            )
            return

        name = spell.name
        # LightningStrike.CheckGain rolls against the individual character cap.
        if name == "Lightning Strike" and self._effective >= self._cap:
            self._stop_spell("remove Bushido bonuses to get below your skill cap")
            return
        reason = blocked_reason(spell, self._custom_target_id)
        if reason:
            self._stop_spell(f"{name} — {reason}")
            return
        if self._waiting(spell):
            return
        if spell.special_move and IsActiveSpellAbility(name):
            self._status = f"{name} ready — land a hit"
            return

        current_mana = character.mana()
        if current_mana < spell.mana_cost:
            maximum = character.max_mana()
            if maximum < spell.mana_cost:
                self._stop_spell(
                    f"{name} needs {spell.mana_cost} mana, maximum {maximum}"
                )
                return
            passive = needs_weapon(spell)
            action = "waiting for mana" if passive else "meditating"
            self._status = f"{self._skill}: {action} ({current_mana}/{maximum} mana)"
            self._set_running_status(self._status)
            # Using Meditation again would break an active trance.
            if not passive and not character.meditating():
                UseSkill("Meditation")
            return

        if not self._can_act():
            return
        self._pending_cast = (name, journal.high_index())
        CancelTarget()
        if spell.self_target:
            WaitTargetSelf()
        Cast(_CAST_NAMES.get(name, name))
        if name == "Word of Death":
            # A 3.5s cast can outlive the opponent or the session. Never
            # leave a damaging target queued for an unrelated cursor.
            if not self._wait_for_target(timeout=5000):
                if not self._stop_event.is_set():
                    rejection = rejection_since(self._pending_cast[1])
                    self._stop_spell(f"{name} — {rejection or 'no targeting cursor'}")
                return
            reason = blocked_reason(spell, self._custom_target_id)
            if reason:
                CancelTarget()
                self._stop_spell(f"{name} — {reason}")
                return
            TargetToObject(self._custom_target_id)
        self._status = f"{name} ready — land a hit" if spell.special_move else name
        # Include casting time and keep polling for cap, character and bracket changes.
        now = monotonic()
        if name in _FOLLOWERS:
            lifetime = (
                4 * self._effective
                if name == "Air Elemental"
                else 30 + self._effective / 4
            )
            self._summon_until[name] = now + lifetime + 5
        if name == "Evasion":
            self._ready_at[name] = now + 22
        elif name == "Sleep":
            self._ready_at[name] = now + 15


def make_spell_trainer(
    skill_name: str,
    plan,
    *,
    minimum: float = 0.0,
    wait_time: float = 3.5,
    check_low_hp: bool = False,
) -> type[SpellCasterTrainer]:
    """Bind a validated ServUO spell plan and session settings to one skill."""
    spells = servuo_spell_plan(skill_name, plan)

    class _SkillSpellTrainer(SpellCasterTrainer):
        _SPELLS = spells
        _MIN_TRAINING_SKILL = minimum
        _CHECK_LOW_HP = check_low_hp
        _PICK_TARGET = any(s.name == "Word of Death" for s in spells)

        def __init__(self, emit) -> None:
            super().__init__(emit, skill_name, wait_time)

    _SkillSpellTrainer.__name__ = skill_name.replace(" ", "")
    _SkillSpellTrainer.__doc__ = f"{skill_name} skill trainer."
    return _SkillSpellTrainer
