"""Provocation skill trainer module."""

from stealth import (
    CancelTarget,
    Ignore,
    Self,
    SetFindDistance,
    UseSkill,
)

from packages.bard import InstrumentMixin
from packages.base import TargetedMobileTrainer
from packages.client import journal
from packages.client.targeting import mobile_ids


class Provocation(InstrumentMixin, TargetedMobileTrainer):
    """Provocation Skill Trainer Thread"""

    _SEARCH_DISTANCE = 8
    _REFUSALS = (
        (501589, "You can't incite that!"),
        (501590, "They are too loyal to their master to be provoked."),
        # The only replies when the second creature cannot be attacked.
        (1001018, "You cannot perform negative acts on your target."),
        (0, "cannot be harmed."),
    )
    # ServUO does not say which creature of the pair caused these.
    _RETRY_LATER = (
        (1049446, "You have no chance of provoking those creatures."),
        (1049450, "The creatures you are trying to provoke are too far away"),
    )
    _FIRST_ACCEPTED = (
        (1008085, "You play your music and your target becomes angered."),
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Provocation", wait_time=10.5)
        self._blamed_seconds = set()

    def _refused_serial(self, serials: tuple, lines: tuple) -> int:
        first, second = serials
        if journal.first_match(lines, self._FIRST_ACCEPTED) or journal.first_match(
            lines, self._RETRY_LATER
        ):
            self._blamed_seconds.add(second)
            return second
        return first

    def _drop_first(self, first: int) -> bool:
        """Give the refused seconds another chance beside a different first."""
        seconds = self._blamed_seconds & set(self._excluded())
        self._blamed_seconds.clear()
        if not seconds or first == self._custom_target_id:
            return False
        for serial in seconds:
            del self._passed_over[serial]
        self._pass_over(first, "no partner accepted", self._REFUSAL_SECONDS)
        return True

    def _find_two_targets(self):
        SetFindDistance(self._SEARCH_DISTANCE)
        me = Self()
        Ignore(me)
        targets = [self._custom_target_id] if self._custom_target_id else []
        for noto in self._NOTORIETIES:
            for obj_id in mobile_ids(noto):
                if (
                    obj_id
                    and obj_id != me
                    and obj_id not in targets
                    and self._usable(obj_id)
                ):
                    targets.append(obj_id)
                    if len(targets) == 2:
                        return targets
        return targets

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        targets = self._find_two_targets()
        if len(targets) == 1 and self._drop_first(targets[0]):
            targets = self._find_two_targets()
        if len(targets) < 2:
            self._skip("need 2 nearby mobiles that can be provoked")
            return

        self._ready_instrument()
        CancelTarget()
        self._begin_attempt(*targets)
        UseSkill(self._skill)
        if self._target_object(targets[0]):
            self._target_object(targets[1])
