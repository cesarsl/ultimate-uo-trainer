"""Ninjitsu skill trainer module."""

from packages.base import SpellCasterTrainer


class Ninjitsu(SpellCasterTrainer):
    """Ninjitsu Skill Trainer Thread"""

    _SPELLS = (
        (60.0, "Mirror Image", 10, False),
        (85.0, "Focus Attack", 10, False),
        (100.0, "Ki Attack", 25, False),
        (120.0, "Death Strike", 30, False),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Ninjitsu", wait_time=3.0)
