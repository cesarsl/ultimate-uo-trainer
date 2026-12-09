"""Forensic Evaluation skill trainer module."""

from packages.base import TargetedMobileTrainer


class ForensicEvaluation(TargetedMobileTrainer):
    """Forensic Evaluation Skill Trainer Thread"""

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Forensic Evaluation", wait_time=1.5)
