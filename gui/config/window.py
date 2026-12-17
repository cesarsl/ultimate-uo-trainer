"""Window defaults and asset configuration for the trainer GUI."""

from __future__ import annotations

TITLE: str = "Ultimate UO Trainer v1.0"
CHOOSE_SKILL = "Choose a skill..."
SIZE: tuple[int, int] = (1000, 700)
MIN_SIZE: tuple[int, int] = (840, 600)
TEXTS: dict[str, str] = {
    "crafting_requirements": (
        "\n\nResources are withdrawn from the selected resource "
        "container when needed. At 80% weight or if a refill won't "
        "fit within the 75% target, the trainer "
        "deposits tracked products from this run into the selected "
        "output container, or stops if it cannot identify any. "
        "Choose either container or its bank-box shortcut; "
        "choosing a trash barrel discards those products."
        "\n\nBracket labels match the craft menu; crafted item "
        'names may differ (for example, "straw chair" appears as '
        '"chair").'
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
