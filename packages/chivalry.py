"""Chivalry skill trainer module."""

from packages.base import SpellCasterTrainer


class Chivalry(SpellCasterTrainer):
    """Chivalry Skill Trainer Thread"""

    _SPELLS = (
        (45.0, "Consecrate Weapon", 10, False),
        (60.0, "Divine Fury", 10, False),
        (70.0, "Enemy of One", 20, False),
        (90.0, "Holy Light", 10, False),
        (120.0, "Noble Sacrifice", 20, False),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Chivalry", wait_time=3.0)
