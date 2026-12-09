"""Spellweaving skill trainer module."""

from packages.base import SpellCasterTrainer


class Spellweaving(SpellCasterTrainer):
    """Spellweaving Skill Trainer Thread"""

    _SPELLS = (
        (25.0, "Arcane Circle", 24, False),
        (50.0, "Gift of Renewal", 24, True),
        (70.0, "Reaper Form", 34, False),
        (90.0, "Essence of Wind", 40, False),
        (120.0, "Gift of Life", 70, True),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Spellweaving", wait_time=3.5)
