"""Evaluating Intelligence skill trainer module."""

from packages.base import TargetedMobileTrainer


class EvaluatingIntelligence(TargetedMobileTrainer):
    """Evaluating Intelligence Skill Trainer Thread"""

    _SEARCH_DISTANCE = 8
    _REFUSALS = (
        (500907, "He looks smart enough to remember the news."),
        (500909, "That person could probably calculate the cost"),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Evaluating Intelligence", wait_time=1.5)
