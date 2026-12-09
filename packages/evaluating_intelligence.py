"""Evaluating Intelligence skill trainer module."""

from packages.base import TargetedMobileTrainer


class EvaluatingIntelligence(TargetedMobileTrainer):
    """Evaluating Intelligence Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Evaluating Intelligence", wait_time=1.5)
