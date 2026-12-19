"""Crafting dialog text and localized shortage messages."""

import html
import re

from packages.client import gumps


class CraftGump:
    """Read crafting feedback, caching localized messages per session."""

    # ServUO craft messages; the text is a fallback for English clients.
    _NO_RESOURCE_MESSAGES = (
        (502925, "You don't have the resources required to make that item."),
        (1044253, "You don't have the components needed to make that."),
        (1044037, "You do not have sufficient metal to make that."),
        (1044351, "You do not have sufficient wood to make that."),
        (1044287, "You do not have sufficient cloth to make that."),
        (1044463, "You do not have sufficient leather to make that item."),
        (1154171, "You need workable glass to make that."),
    )
    _BACKPACK_FULL_MESSAGES = (
        "Your backpack can't hold anything else.",
        "Your backpack cannot hold anything else.",
        "Your backpack is too full.",
        "You don't have enough room in your backpack!",
        "You cannot fit any more items in your backpack.",
    )

    def __init__(self):
        self._resource_shortage_messages = None

    def craft_gump_text(self, gump_index: int) -> str:
        """Return normalized text from the current craft gump."""
        return self._normalize_message(gumps.text(gump_index))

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
                localized = gumps.localized_text(cliloc_id)
                if localized:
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
