"""Spell brackets: exclusive skill limit, cast name and self-target flag."""

from .trainer import make_spell_trainer

Bushido = make_spell_trainer(
    "Bushido",
    (
        (60.0, "Confidence", False),
        (75.0, "Counter Attack", False),
        (95.0, "Evasion", False),
        (120.0, "Lightning Strike", False),
    ),
    minimum=25.0,
    wait_time=3.0,
    check_low_hp=True,
)

Chivalry = make_spell_trainer(
    "Chivalry",
    (
        (35.0, "Remove Curse", True),
        # Recasting Enemy of One only toggles it off, without a skill roll.
        (70.0, "Divine Fury", False),
        (105.0, "Holy Light", False),
        (115.0, "Noble Sacrifice", False),
    ),
    minimum=5.0,
    wait_time=3.0,
    check_low_hp=True,
)

Magery = make_spell_trainer(
    "Magery",
    (
        (10.0, "Reactive Armor", False),
        (45.0, "Bless", True),
        (60.0, "Greater Heal", True),
        (75.0, "Magic Reflection", False),
        (85.0, "Invisibility", True),
        (100.0, "Mass Dispel", True),
        (120.0, "Air Elemental", False),
    ),
)

Mysticism = make_spell_trainer(
    "Mysticism",
    (
        (15.0, "Healing Stone", False),
        (30.0, "Sleep", True),
        (55.0, "Stone Form", False),
        (85.0, "Cleansing Winds", True),
        (120.0, "Nether Cyclone", True),
    ),
)

Necromancy = make_spell_trainer(
    "Necromancy",
    (
        (40.0, "Curse Weapon", False),
        (60.0, "Wraith Form", False),
        (90.0, "Wither", False),
        (100.0, "Lich Form", False),
        (120.0, "Vampiric Embrace", False),
    ),
    check_low_hp=True,
)

Ninjitsu = make_spell_trainer(
    "Ninjitsu",
    (
        (55.0, "Mirror Image", False),
        (65.0, "Focus Attack", False),
        (85.0, "Surprise Attack", False),
        (120.0, "Death Strike", False),
    ),
    minimum=20.0,
    wait_time=3.0,
    check_low_hp=True,
)

ResistingSpells = make_spell_trainer(
    "Resisting Spells",
    (
        (40.0, "Clumsy", True),
        (120.0, "Weaken", True),
    ),
    check_low_hp=True,
)

Spellweaving = make_spell_trainer(
    "Spellweaving",
    (
        (10.0, "Gift of Renewal", True),
        (35.0, "Thunderstorm", False),
        (60.0, "Reaper Form", False),
        (85.0, "Essence of Wind", False),
        (120.0, "Word of Death", False),
    ),
    check_low_hp=True,
)
