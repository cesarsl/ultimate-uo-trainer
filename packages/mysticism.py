"""Mysticism skill trainer module."""

from packages.base import SpellCasterTrainer


class Mysticism(SpellCasterTrainer):
    """Mysticism Skill Trainer Thread"""

    _SPELLS = (
        (30.0, "Healing Stone", 4, False),
        (55.0, "Stone Form", 11, False),
        (80.0, "Cleansing Winds", 20, True),
        (120.0, "Spell Trigger", 14, False),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Mysticism", wait_time=3.5)
