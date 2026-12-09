"""Spirit Speak skill trainer module."""

from packages.base import BaseSkillTrainer


class SpiritSpeak(BaseSkillTrainer):
    """Spirit Speak Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Spirit Speak", wait_time=10.0)
