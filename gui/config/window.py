"""Window defaults and asset configuration for the trainer GUI."""

from __future__ import annotations

TITLE: str = "Ultimate UO Trainer v1.0"
CHOOSE_SKILL = "Choose a skill..."
SIZE: tuple[int, int] = (960, 600)
MIN_SIZE: tuple[int, int] = (840, 600)
TEXTS: dict[str, str] = {
    "crafting_requirements": (
        "Pick a supply source and an output container. "
        "Use Bank requires an open bank box; a trash barrel discards output."
        "\n\nRefills target {refill:.0%} of carrying capacity (up to "
        "{limit:.0%} when needed). At {weight:.0%} weight or {items} backpack "
        "items, or sooner to make room, the trainer deposits products from "
        "this run. Remaining products are deposited at skill cap, on Stop, "
        "or on an automatic stop."
    ),
    "default_requirements": "Select a skill before proceeding.",
    "default_skill_session": "+0.0",
    "default_skill_eta": "—",
    "default_skill_gain_rate": "—",
}
IMAGES: dict[str, str] = {
    "default_flag": "../assets/img/flag_blank.png",
}
