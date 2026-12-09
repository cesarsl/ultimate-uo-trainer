"""Bushido skill trainer module."""

from packages.base import SpellCasterTrainer


class Bushido(SpellCasterTrainer):
    """Bushido Skill Trainer Thread"""

    _SPELLS = (
        (60.0, "Confidence", 10, False),
        (75.0, "Counter Attack", 5, False),
        (105.0, "Evasion", 10, False),
        (120.0, "Momentum Strike", 10, False),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Bushido", wait_time=3.0)
