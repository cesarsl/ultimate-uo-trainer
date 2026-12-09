"""Resisting Spells skill trainer module."""

from packages.base import SpellCasterTrainer


class ResistingSpells(SpellCasterTrainer):
    """Resisting Spells Skill Trainer Thread"""

    _CHECK_LOW_HP = True
    _SPELLS = (
        (40.0, "Clumsy", 4, True),
        (60.0, "Weaken", 4, True),
        (80.0, "Curse", 11, True),
        (120.0, "Mana Vampire", 40, True),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Resisting Spells", wait_time=3.5)
