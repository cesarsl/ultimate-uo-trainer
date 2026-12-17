"""Crafting dialog text and localized shortage messages."""

import html
import re

from stealth import (
    GetClilocByID,
    GetGumpFullLines,
    GetGumpTextLines,
)

from logger import logger


class CraftGump:
    """Read crafting feedback, caching localized messages per session."""

    # ServUO craft messages; the text is a fallback for English clients.
    _NO_RESOURCE_MESSAGES = (
        (502925, "You don't have the resources required to make that item."),
        (1044253, "You don't have the components needed to make that."),
        (1044351, "You do not have sufficient wood to make that."),
        (1044287, "You do not have sufficient cloth to make that."),
        (1044463, "You do not have sufficient leather to make that item."),
    )
    _BACKPACK_FULL_MESSAGES = (
        "Your backpack can't hold anything else.",
        "Your backpack cannot hold anything else.",
        "You cannot fit any more items in your backpack.",
    )

    def __init__(self):
        self._resource_shortage_messages = None

    def craft_gump_text(self, gump_index: int) -> str:
        """Return normalized text from the current craft gump."""
        try:
            lines = list(GetGumpFullLines(gump_index) or [])
            lines.extend(GetGumpTextLines(gump_index) or [])
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
            logger.debug("Could not read craft gump text: %s", exc)
            return ""

        return self._normalize_message(" ".join(str(line) for line in lines))

    @staticmethod
    def _normalize_message(text: str) -> str:
        text = re.sub(r"<[^>]*>", " ", html.unescape(text))
        return " ".join(text.casefold().split())

    def has_backpack_full(self, gump_text: str) -> bool:
        """Check normalized gump text for a backpack-capacity failure."""
        return any(
            message.casefold() in gump_text for message in self._BACKPACK_FULL_MESSAGES
        )

    def _resource_shortage_texts(self):
        """Return known English and client-localized craft shortage messages."""
        if self._resource_shortage_messages is None:
            messages = set()
            for cliloc_id, fallback in self._NO_RESOURCE_MESSAGES:
                messages.add(self._normalize_message(fallback))
                try:
                    localized = GetClilocByID(cliloc_id, [])
                except (
                    AttributeError,
                    OSError,
                    RuntimeError,
                    TypeError,
                    ValueError,
                ) as exc:
                    logger.debug(
                        "Could not load craft shortage cliloc %d: %s",
                        cliloc_id,
                        exc,
                    )
                    continue
                if isinstance(localized, str) and localized:
                    messages.add(self._normalize_message(localized))
            self._resource_shortage_messages = tuple(sorted(messages))
        return self._resource_shortage_messages

    def has_resource_shortage(self, gump_text: str) -> bool:
        """Check normalized gump text for a missing-resource notice."""
        return any(
            message in gump_text
            for message in self._resource_shortage_texts()
            if message
        )
