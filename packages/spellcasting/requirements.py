"""ServUO checks that can reject a cast before it rolls for skill gain."""

from __future__ import annotations

from stealth import (
    GetDistance,
    Hidden,
    HorseLayer,
    IsDead,
    IsNPC,
    LhandLayer,
    ObjAtLayer,
    RhandLayer,
    Self,
    WarTargetID,
)

from packages.client import character, gumps, journal
from packages.servuo_data import SpellBracket

# Cliloc IDs from Spellbook, Spell, ArcanistSpell and move validation.
_FAILURES = {
    500015: "You do not have that spell!",
    502345: "This spell has been temporarily disabled.",
    502630: "More reagents are needed for this spell.",
    1061091: "You cannot cast that spell in this form.",
    1063096: "You cannot use this ability while holding a shield.",
    1063097: "You must be wielding a melee weapon without a shield",
    1063087: "You must be in stealth mode to use this ability.",
    1076206: "Your skill with your equipped weapon must be 50 or higher",
    1073220: "You must have completed the epic arcanist quest",
    1113415: "You cannot use this ability while flying.",
    501078: "You must be holding a weapon.",
    1062944: "You must have a weapon or a shield equipped",
}

_FIZZLES = {
    502632: "The spell fizzles.",
    500641: "Your concentration is disturbed, thus ruining thy spell.",
    502644: "You have not yet recovered from casting a spell.",
    1063168: "You fail to use the ability.",
}

_ARMED_SPELLS = {"Curse Weapon", "Counter Attack", "Evasion", "Focus Attack"}


def _match_messages(index: int | None, messages: dict[int, str]) -> str:
    lines = journal.lines_since(index)
    if lines:
        text = " ".join(lines).casefold()
        for code, fallback in messages.items():
            localized = gumps.localized_text(code)
            if fallback.casefold() in text or (
                localized and localized.casefold() in text
            ):
                return fallback
    return ""


def rejection_since(index: int | None) -> str:
    """Detect permanent spell rejections without treating a fizzle as a stop."""
    return _match_messages(index, _FAILURES)


def fizzled_since(index: int | None) -> bool:
    """Report whether the last cast fizzled or failed before taking effect."""
    return bool(_match_messages(index, _FIZZLES))


def needs_weapon(spell: SpellBracket) -> bool:
    """Active Meditation moves held weapons to the backpack, so avoid it here."""
    return spell.special_move or spell.name in _ARMED_SPELLS


def blocked_reason(spell: SpellBracket, target: int) -> str:
    """Return instructions for missing prerequisites, or an empty string."""
    name = spell.name
    if spell.tithing:
        points = character.extended_value("Tithing_points")
        if points is not None and points < spell.tithing:
            return f"need {spell.tithing} tithing points"
    if name in _ARMED_SPELLS and not (
        ObjAtLayer(RhandLayer()) or ObjAtLayer(LhandLayer())
    ):
        if name in {"Counter Attack", "Evasion"}:
            return "equip a weapon or shield"
        return "equip a melee weapon"
    if name == "Mirror Image" and ObjAtLayer(HorseLayer()):
        return "dismount before training"
    if name == "Word of Death" and (
        not target
        or target == Self()
        or target != WarTargetID()
        or not IsNPC(target)
        or IsDead(target)
        or not 0 <= GetDistance(target) <= 10
    ):
        return "use Pick Target on your current NPC opponent within 10 tiles"
    if spell.special_move:
        if name == "Surprise Attack":
            # Stealth breaks on the hit. The player initiates each ambush.
            if not Hidden():
                return "enter stealth before starting, then strike from hiding"
        else:
            opponent = WarTargetID()
            if not opponent or IsDead(opponent) or not 0 <= GetDistance(opponent) <= 1:
                return "engage a nearby opponent in melee before training"
    return ""
