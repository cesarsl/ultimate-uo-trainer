"""Animal Taming skill trainer module."""

from stealth import MobileCanBeRenamed

from packages.base import TargetedMobileTrainer


class AnimalTaming(TargetedMobileTrainer):
    """Animal Taming Skill Trainer Thread"""

    _SEARCH_DISTANCE = 3
    _NOTORIETIES = (3, 4, 1)
    _REFUSALS = (
        (1049655, "That creature cannot be tamed."),
        (502469, "That being cannot be tamed."),
        (502801, "You can't tame that!"),
        (502804, "That animal looks tame already."),
        (502799, "It seems to accept you as master."),
        (1049653, "That creature can only be tamed by males."),
        (1049652, "That creature can only be tamed by females."),
        (1005615, "This animal has had too many owners"),
        (1054025, "You must subdue this creature before you can tame it!"),
        (502806, "You have no chance of taming this creature."),
        # A former pet accepts at once, without a skill check.
        (502797, "That wasn't even challenging."),
    )
    _RETRY_LATER = ((502802, "Someone else is already taming this."),)
    _NOTICES = ((1049611, "You have too many followers to tame that creature."),)

    def __init__(self, window) -> None:
        # Up to four 3-second attempts run before the result.
        super().__init__(window, skill_name="Animal Taming", wait_time=13.0)

    def _accepts(self, serial: int) -> bool:
        return not MobileCanBeRenamed(serial)  # Only your own pets can be.
