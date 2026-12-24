"""Taste Identification skill trainer module."""

from packages.base import TargetedItemTrainer


class TasteIdentification(TargetedItemTrainer):
    """Taste Identification Skill Trainer Thread"""

    # Only food reaches the skill check.
    _REFUSALS = (
        (502820, "That's not something you can taste."),
        (502813, "You already know what kind of potion that is."),
        (502228, "There is nothing in the keg to taste!"),
        (502229, "You are already familiar with this keg's contents."),
        (502816, "You feel that such an action would be inappropriate."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Taste Identification", wait_time=1.5)
