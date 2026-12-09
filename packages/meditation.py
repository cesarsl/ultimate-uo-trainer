"""Meditation skill trainer module."""

from packages.base import BaseSkillTrainer


class Meditation(BaseSkillTrainer):
    """Meditation Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Meditation", wait_time=10.0)
