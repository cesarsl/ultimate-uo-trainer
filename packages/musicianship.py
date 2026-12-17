"""Musicianship skill trainer module."""

from stealth import GetName, UseObject

from logger import logger
from packages.base import BaseSkillTrainer
from packages.client.inventory import find_first


class Musicianship(BaseSkillTrainer):
    """Musicianship Skill Trainer Thread"""

    # Standing Harp, Lap Harp, Lute (x2), Drum, Tambourine (x2), Bamboo Flute (x2)
    _INSTRUMENT_TYPES = (
        0x0EB1,
        0x0EB2,
        0x0EB3,
        0x0EB4,
        0x0E9C,
        0x0E9D,
        0x0E9E,
        0x2805,
        0x2807,
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Musicianship", wait_time=7.5)
        self._instrument_id = 0

    def _find_instrument(self) -> int:
        return find_first(self._INSTRUMENT_TYPES, fallback=True)

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if not self._instrument_id:
            self._instrument_id = self._find_instrument()
            if self._instrument_id:
                logger.info(
                    "Musicianship instrument: %s (0x%X)",
                    GetName(self._instrument_id),
                    self._instrument_id,
                )
        if not self._instrument_id:
            logger.warning("Musicianship: no instrument found in backpack.")
            self._window.Element("status_bar").Update(
                "Musicianship: no instrument found in backpack"
            )
            return
        UseObject(self._instrument_id)
