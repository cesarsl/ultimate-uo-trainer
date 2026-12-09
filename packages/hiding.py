"""Hiding skill trainer module."""

from packages.base import BaseSkillTrainer


class Hiding(BaseSkillTrainer):
    """Hiding Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Hiding", wait_time=11.0)
