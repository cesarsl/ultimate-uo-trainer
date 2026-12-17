"""Public spellcasting trainers."""

from .plans import (
    Bushido,
    Chivalry,
    Magery,
    Mysticism,
    Necromancy,
    Ninjitsu,
    ResistingSpells,
    Spellweaving,
)
from .trainer import SpellCasterTrainer, make_spell_trainer

__all__ = [
    "Bushido",
    "Chivalry",
    "Magery",
    "Mysticism",
    "Necromancy",
    "Ninjitsu",
    "ResistingSpells",
    "SpellCasterTrainer",
    "Spellweaving",
    "make_spell_trainer",
]
