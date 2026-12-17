"""Spell brackets: exclusive skill limit, cast name and self-target flag."""

from .trainer import make_spell_trainer

Bushido = make_spell_trainer(
    "Bushido",
    (
        (60.0, "Confidence", False),
        (75.0, "Counter Attack", False),
        (105.0, "Evasion", False),
        (120.0, "Momentum Strike", False),
    ),
    wait_time=3.0,
)

Chivalry = make_spell_trainer(
    "Chivalry",
    (
        (45.0, "Consecrate Weapon", False),
        (60.0, "Divine Fury", False),
        (70.0, "Enemy of One", False),
        (90.0, "Holy Light", False),
        (120.0, "Noble Sacrifice", False),
    ),
    wait_time=3.0,
)

Magery = make_spell_trainer(
    "Magery",
    (
        (45.0, "Bless", True),
        (65.0, "Greater Heal", True),
        (80.0, "Magic Reflection", False),
        (95.0, "Invisibility", True),
        (120.0, "Polymorph", False),
    ),
)

Mysticism = make_spell_trainer(
    "Mysticism",
    (
        (30.0, "Healing Stone", False),
        (55.0, "Stone Form", False),
        (80.0, "Cleansing Winds", True),
        (120.0, "Spell Trigger", False),
    ),
)

Necromancy = make_spell_trainer(
    "Necromancy",
    (
        (40.0, "Curse Weapon", False),
        (50.0, "Pain Spike", True),
        (70.0, "Horrific Beast", False),
        (90.0, "Wither", False),
        (100.0, "Lich Form", False),
        (120.0, "Vampiric Embrace", False),
    ),
)

Ninjitsu = make_spell_trainer(
    "Ninjitsu",
    (
        (60.0, "Mirror Image", False),
        (85.0, "Focus Attack", False),
        (100.0, "Ki Attack", False),
        (120.0, "Death Strike", False),
    ),
    wait_time=3.0,
)

ResistingSpells = make_spell_trainer(
    "Resisting Spells",
    (
        (40.0, "Clumsy", True),
        (60.0, "Weaken", True),
        (80.0, "Curse", True),
        (120.0, "Mana Vampire", True),
    ),
    check_low_hp=True,
)

Spellweaving = make_spell_trainer(
    "Spellweaving",
    (
        (25.0, "Arcane Circle", False),
        (50.0, "Gift of Renewal", True),
        (70.0, "Reaper Form", False),
        (90.0, "Essence of Wind", False),
        (120.0, "Gift of Life", True),
    ),
)
