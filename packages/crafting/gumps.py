"""Crafting dialog text and localized shortage messages."""

import html
import re

from packages.client import gumps

from .materials import SCROLL_SUPPLIES


class CraftGump:
    """Read crafting feedback, caching localized messages per session."""

    # ServUO craft messages; the text is a fallback for English clients.
    _NO_RESOURCE_MESSAGES = (
        (500315, "You need an empty bottle to make a potion."),
        (1044450, "You do not have a blank map or scroll."),
        (502925, "You don't have the resources required to make that item."),
        (1044253, "You don't have the components needed to make that."),
        (1044037, "You do not have sufficient metal to make that."),
        (1044351, "You do not have sufficient wood to make that."),
        (1044287, "You do not have sufficient cloth to make that."),
        (1044463, "You do not have sufficient leather to make that item."),
        (
            1073495,
            "You need more level 1 treasure maps that have been completed by you.",
        ),
        (
            1073499,
            "You need more level 3 treasure maps that have been completed by you.",
        ),
        (
            1073501,
            "You need more level 4 treasure maps that have been completed by you.",
        ),
        (
            1073503,
            "You need more level 5 treasure maps that have been completed by you.",
        ),
        (1079773, "You do not have enough resources to imbue this item."),
        (1154171, "You need workable glass to make that."),
    )
    _SCROLL_SHORTAGES = tuple(
        (code, f"You do not have enough {name} to make that.")
        for code, name in SCROLL_SUPPLIES.values()
    )
    _FAILURES = (
        (
            1044043,
            "You failed to create the item, and some of your materials are lost.",
        ),
        (1044157, "You failed to create the item, but no materials were lost."),
        (500287, "You fail to create a useful potion."),
        (501630, "You fail to inscribe the scroll, and the scroll is ruined."),
        (1079774, "You attempt to imbue the item, but fail."),
    )
    _SUCCESSES = (
        (500279, "You pour the potion into a bottle..."),
        (501629, "You inscribe the spell and put the scroll in your backpack."),
        (1044154, "You create the item."),
        (1044155, "You create an exceptional quality item."),
        (
            1044156,
            "You create an exceptional quality item and affix your maker's mark.",
        ),
        (1079775, "You successfully imbue the item!"),
    )
    _BACKPACK_FULL_MESSAGES = (
        "Your backpack can't hold anything else.",
        "Your backpack cannot hold anything else.",
        "Your backpack is too full.",
        "You don't have enough room in your backpack!",
        "You cannot fit any more items in your backpack.",
    )
    # Imbuing refusals that repeating the attempt cannot fix.
    _IMBUING_STOPS = (
        (
            1113572,
            "You haven't imbued anything yet!",
            "nothing to repeat; imbue one plain dagger by hand, then start again",
        ),
        (
            1079787,
            "You must be near a soulforge to imbue an item.",
            "too far from a soulforge; stand within 2 tiles of one",
        ),
        (
            1079772,
            "You cannot imbue this item with any more item properties.",
            "this item cannot take the property; imbue a plain dagger by hand",
        ),
    )
    _NO_LAST_ITEM = ((1044165, "You haven't made anything yet."),)

    def __init__(self):
        self._messages = {}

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

    def _matches(self, text, entries):
        if not text:
            return False
        if entries not in self._messages:
            messages = set()
            for cliloc_id, fallback in entries:
                messages.add(self._normalize_message(fallback))
                localized = gumps.localized_text(cliloc_id)
                if localized:
                    messages.add(self._normalize_message(localized))
            self._messages[entries] = messages
        return any(message and message in text for message in self._messages[entries])

    def has_resource_shortage(self, gump_text: str) -> bool:
        """Check normalized gump text for a missing-resource notice."""
        return self._matches(gump_text, self._NO_RESOURCE_MESSAGES) or self._matches(
            gump_text, self._SCROLL_SHORTAGES
        )

    def missing_spell(self, gump_text: str) -> bool:
        """Recognize a missing spellbook entry in the craft menu."""
        return self._matches(gump_text, ((1042404, "You don't have that spell!"),))

    def has_no_last_item(self, text: str) -> bool:
        """Recognize Make Last when no recipe has completed in this session."""
        return self._matches(text, self._NO_LAST_ITEM)

    def imbuing_stop_reason(self, text: str) -> str:
        """Return why Imbuing cannot continue, or an empty string."""
        for code, fallback, reason in self._IMBUING_STOPS:
            if self._matches(text, ((code, fallback),)):
                return reason
        return ""

    def outcome(self, text: str) -> str:
        """Recognize explicit results without guessing from silence."""
        text = self._normalize_message(text)
        if self._matches(text, self._FAILURES):
            return "failed"
        if self._matches(text, self._SUCCESSES):
            return "success"
        if (
            self.has_resource_shortage(text)
            or self.has_backpack_full(text)
            or self.missing_spell(text)
            or "you lack the required mana" in text
        ):
            return "blocked"
        return "unconfirmed"
