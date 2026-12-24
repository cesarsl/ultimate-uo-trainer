"""Instrument selection shared by the bard skills."""

from stealth import UseObject

from packages.client import journal
from packages.client.inventory import find_first

# Harps, lute, drum, tambourines, bamboo flutes, fire horn, Aud-Char, trumpet,
# cello, cowbell and dread flute.
INSTRUMENT_TYPES = (
    0x0EB1,
    0x0EB2,
    0x0EB3,
    0x0EB4,
    0x0E9C,
    0x0E9D,
    0x0E9E,
    0x2805,
    0x2807,
    0x0FC7,
    0x315C,
    0x403B,
    0x4C3C,
    0x4C3E,
    0x4C5A,
)
_NO_INSTRUMENT = (
    (500617, "What instrument shall you play?"),
    (500619, "That is not a musical instrument."),
    (
        1062488,
        "The instrument you are trying to play is no longer in your backpack!",
    ),
)


class InstrumentMixin:
    """Choose an instrument, so the skill's first cursor asks for its target.

    Without one, ServUO opens an instrument cursor first (BaseInstrument.cs).
    """

    _instrument_ready = False

    def _review_attempt(self) -> tuple:
        lines = super()._review_attempt()
        if lines and journal.first_match(lines, _NO_INSTRUMENT):
            self._instrument_ready = False
        return lines

    def _ready_instrument(self) -> None:
        """Playing an instrument also makes the server remember it."""
        if self._instrument_ready:
            return
        instrument = find_first(INSTRUMENT_TYPES)
        if instrument:
            UseObject(instrument)
            self._instrument_ready = True
        else:
            # A known instrument with an unlisted graphic may still be set.
            self._show_hint("no instrument found in backpack")
