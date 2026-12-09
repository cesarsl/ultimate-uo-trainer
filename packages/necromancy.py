"""Necromancy skill trainer module."""

from packages.base import SpellCasterTrainer


class Necromancy(SpellCasterTrainer):
    """Necromancy Skill Trainer Thread"""

    _SPELLS = (
        (40.0, "Curse Weapon", 7, False),
        (50.0, "Pain Spike", 5, True),
        (70.0, "Horrific Beast", 11, False),
        (90.0, "Wither", 23, False),
        (100.0, "Lich Form", 23, False),
        (120.0, "Vampiric Embrace", 23, False),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Necromancy", wait_time=3.5)
