"""Hiding skill trainer module."""

from packages.base import BaseSkillTrainer


class Hiding(BaseSkillTrainer):
    """Hiding Skill Trainer Thread"""

    def __init__(self, emit) -> None:
        super().__init__(emit, skill_name="Hiding", wait_time=11.0)
