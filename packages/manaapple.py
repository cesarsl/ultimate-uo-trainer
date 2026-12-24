"""Background Enchanted Apple helper."""

import threading

from stealth import UseObject

from logger import logger
from packages.client.inventory import find_type


class ManaApple(threading.Thread):
    """Background helper to periodically eat an Enchanted Apple from backpack."""

    _APPLE_TYPE = 0x2FD8
    _APPLE_COLOR = 0x0488

    def __init__(self, cooldown: float = 30.0) -> None:
        super().__init__(daemon=True)
        self._cooldown = cooldown
        self._stop_event = threading.Event()

    def run(self) -> None:
        """Periodically consume an Enchanted Apple until terminated."""
        try:
            while not self._stop_event.is_set():
                apple_id = find_type(self._APPLE_TYPE, hue=self._APPLE_COLOR)
                if apple_id:
                    UseObject(apple_id)
                else:
                    logger.warning("ManaApple: no enchanted apple found in backpack.")
                self._stop_event.wait(self._cooldown)
        except ConnectionError:
            logger.warning("Stopping ManaApple: character disconnected.")

    def terminate(self) -> None:
        """Stop the background apple helper thread."""
        self._stop_event.set()
