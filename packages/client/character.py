"""Character and skill readings shared by trainers and the GUI."""

from __future__ import annotations

from typing import NamedTuple

from stealth import (
    HP,
    CharName,
    Connected,
    Dead,
    Dex,
    GetBuffBarInfo,
    GetExtInfo,
    GetSkillCap,
    GetSkillCurrentValue,
    GetSkillID,
    GetSkillLockState,
    GetSkillValue,
    GetStatLockState,
    Int,
    Mana,
    MaxHP,
    MaxMana,
    MaxStam,
    MaxWeight,
    Poisoned,
    Self,
    SetSkillLockState,
    SetStatState,
    ShardName,
    Stam,
    Str,
    Weight,
)

from logger import logger

_STAT_INDEX = {"str": 0, "dex": 1, "int": 2}
STAT_UP = 0
STAT_DOWN = 1
STAT_LOCKED = 2


class SkillStats(NamedTuple):
    """Base skill value, modified value and training cap."""

    real: float
    current: float
    cap: float

    @property
    def progress(self) -> float:
        """Return progress based on the real skill, excluding temporary modifiers."""
        if self.cap <= 0:
            return 0.0
        return min(100.0, max(0.0, self.real / self.cap * 100))


class Attributes(NamedTuple):
    """Primary character attributes in display order."""

    strength: int
    dexterity: int
    intelligence: int


def name() -> str:
    """Return the connected character's name."""
    return CharName()


def identity() -> str:
    """Return the shard and serial, or an empty key if the client drops."""
    if not connected():
        return ""
    try:
        shard, serial = ShardName(), Self()
    except ConnectionError:
        return ""
    return f"{shard}:{serial:X}" if shard and serial else ""


def connected() -> bool:
    """Check the client connection before reading character state."""
    try:
        return Connected()
    except ConnectionError:
        return False


def dead() -> bool:
    """Return whether the character is dead."""
    return Dead()


def skill_value(skill: str) -> float:
    """Read an unmodified skill value for prerequisite checks."""
    return float(GetSkillValue(skill))


def extended_value(field: str) -> int | None:
    """Read an optional field from Stealth's mapping or record form."""
    try:
        info = GetExtInfo()
        value = info.get(field) if isinstance(info, dict) else getattr(info, field)
        return int(value) if value is not None else None
    except ConnectionError:
        raise
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        logger.debug("Could not read %s from GetExtInfo(): %s", field, exc)
        return None


def effective_skill(skill: str) -> float:
    """Include ServUO's racial floors omitted from the client skill packet."""
    value = float(GetSkillCurrentValue(skill))
    if value < 30:
        # The status packet sends RaceID + 1 (Server/Network/Packets.cs).
        race = extended_value("Race")
        if race == 1:
            return max(20.0, value)
        if race == 3 and skill in ("Imbuing", "Throwing"):
            return max(30.0 if skill == "Imbuing" else 20.0, value)
    return value


def skill_stats(skill: str) -> SkillStats:
    """Read a skill once for all progress and plan displays."""
    return SkillStats(
        skill_value(skill),
        effective_skill(skill),
        float(GetSkillCap(skill)),
    )


def attributes() -> Attributes:
    """Read strength, dexterity and intelligence together."""
    return Attributes(int(Str()), int(Dex()), int(Int()))


def stat_lock_state(stat: str) -> int:
    """Return the Stealth lock state for strength, dexterity or intelligence."""
    return int(GetStatLockState(_STAT_INDEX[stat]))


def set_stat_lock_state(stat: str, state: int) -> None:
    """Request a Stealth stat lock state change."""
    SetStatState(_STAT_INDEX[stat], state)


def skill_lock_state(skill: str):
    """Return a skill's Stealth lock state, or None for an unknown skill."""
    skill_id = GetSkillID(skill)
    if skill_id < 0:
        return None
    return int(GetSkillLockState(skill_id))


def shown_skill_lock_state(skill: str):
    """Read a skill lock for display, returning None when it is unavailable."""
    try:
        return skill_lock_state(skill)
    except ConnectionError:
        raise
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        logger.debug("Could not read the %s lock state: %s", skill, exc)
        return None


def set_skill_lock_state(skill: str, state: int) -> None:
    """Request a Stealth skill lock state change."""
    skill_id = GetSkillID(skill)
    if skill_id >= 0:
        SetSkillLockState(skill_id, state)


def stat_cap(default: int = 225) -> int:
    """Handle both mapping and record forms returned by Stealth."""
    value = extended_value("StatCap")
    return value if value and value > 0 else default


def health() -> tuple:
    """Read current and maximum hit points."""
    return int(HP()), int(MaxHP())


def _record_field(record, name: str):
    return record.get(name) if isinstance(record, dict) else getattr(record, name, None)


def meditating() -> bool:
    """Check ServUO's ActiveMeditation buff without relying on translated text."""
    return any(
        _record_field(buff, "Attribute_ID") == 0x3F5
        or _record_field(buff, "ClilocID1") == 1075657
        for buff in GetBuffBarInfo() or ()
    )


def poisoned() -> bool:
    """Report whether poison is active on the character."""
    return bool(Poisoned())


def stamina_full() -> bool:
    """Report whether stamina regeneration has stopped."""
    maximum = int(MaxStam())
    return 0 < maximum <= int(Stam())


def mana_full() -> bool:
    """Report whether mana regeneration has stopped."""
    maximum = int(MaxMana())
    return 0 < maximum <= int(Mana())


def mana() -> int:
    """Read available mana."""
    return int(Mana())


def max_mana() -> int:
    """Read the mana limit when reporting a shortage."""
    return int(MaxMana())


def weight() -> float:
    """Read current carried weight, preserving fractional values."""
    return float(Weight())


def max_weight() -> float:
    """Read maximum carrying capacity."""
    return float(MaxWeight())
