"""Window defaults and asset configuration for the trainer GUI."""

from __future__ import annotations

TITLE: str = "Ultimate UO Trainer v1.0"
CHOOSE_SKILL = "Choose a skill..."
SIZE: tuple[int, int] = (960, 600)
MIN_SIZE: tuple[int, int] = (840, 600)
TEXTS: dict[str, str] = {
    "crafting_requirements": (
        "Pick a supply source and an output container. "
        "Use Bank requires an open bank box. A trash barrel discards output."
        "\n\nRefills target 60% weight (up to 75% for one craft). "
        "At 80%, or sooner to make room, "
        "only items crafted this run are deposited. Remaining products are "
        "deposited at skill cap."
    ),
    "default_requirements": "Select a skill before proceeding.",
    "default_skill_current": "-",
    "default_skill_real": "-",
    "default_skill_cap": "-",
    "default_skill_session": "+0.0",
    "default_skill_gain_rate": "0.0",
    "default_char_stats": "- / - / -",
    "default_stat_total": "- / 225",
}
IMAGES: dict[str, str] = {
    "default_flag": "../assets/img/flag_blank.png",
}
