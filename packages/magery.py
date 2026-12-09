"""Magery skill trainer module."""

from packages.base import SpellCasterTrainer


class Magery(SpellCasterTrainer):
    """Magery Skill Trainer Thread"""

    _SPELLS = (
        (30.0, "Night Sight", 4, True),
        (45.0, "Bless", 9, True),
        (65.0, "Greater Heal", 11, True),
        (80.0, "Magic Reflection", 14, False),
        (95.0, "Invisibility", 20, True),
        (120.0, "Polymorph", 40, False),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Magery", wait_time=3.5)
