from packages.base import BaseSkillTrainer


class Focus(BaseSkillTrainer):
    """Focus Passive Skill Monitor Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Focus", wait_time=2.0)

    def perform_skill(self) -> None:
        # Focus is passive and gains automatically while regenerating stamina/mana.
        pass
