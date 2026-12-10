"""Window defaults and asset configuration for the trainer GUI."""

from __future__ import annotations

TITLE: str = "Ultimate UO Trainer v1.0"
SIZE: tuple[int, int] = (760, 560)
TEXTS: dict[str, str] = {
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
