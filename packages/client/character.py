"""Character and skill readings shared by trainers and the GUI."""

from typing import NamedTuple

from stealth import (
    HP,
    CharName,
    Connected,
    Dead,
    Dex,
    GetExtInfo,
    GetSkillCap,
    GetSkillCurrentValue,
    GetSkillValue,
    Int,
    Mana,
    MaxHP,
    MaxMana,
    MaxWeight,
    Self,
    ShardName,
    Str,
    Weight,
)

from logger import logger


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


def skill_stats(skill: str) -> SkillStats:
    """Read a skill once for all progress and plan displays."""
    return SkillStats(
        skill_value(skill),
        float(GetSkillCurrentValue(skill)),
        float(GetSkillCap(skill)),
    )


def attributes() -> Attributes:
    """Read strength, dexterity and intelligence together."""
    return Attributes(int(Str()), int(Dex()), int(Int()))


def stat_cap(default: int = 225) -> int:
    """Handle both mapping and record forms returned by Stealth."""
    try:
        info = GetExtInfo()
        value = info.get("StatCap") if isinstance(info, dict) else info.StatCap
        if value and int(value) > 0:
            return int(value)
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        logger.debug("Could not read StatCap from GetExtInfo(): %s", exc)
    return default


def health() -> tuple:
    """Read current and maximum hit points."""
    return int(HP()), int(MaxHP())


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
