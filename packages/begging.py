"""Begging skill trainer module."""

from packages.base import TargetedMobileTrainer


class Begging(TargetedMobileTrainer):
    """Begging Skill Trainer Thread"""

    _SEARCH_DISTANCE = 2
    _REFUSALS = (
        (500398, "Perhaps just asking would work better."),
        (500399, "There is little chance of getting money from that!"),
    )
    _RETRY_LATER = (
        (500401, "You are too far away to beg from him."),
        (500402, "You are too far away to beg from her."),
    )

    def __init__(self, window) -> None:
        # The 10-second skill delay starts after a 2-second bow.
        super().__init__(window, skill_name="Begging", wait_time=12.5)
