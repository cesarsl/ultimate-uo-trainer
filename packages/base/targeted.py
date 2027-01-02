"""Base classes for trainers that target nearby mobiles or backpack items."""

from stealth import (
    Backpack,
    CancelTarget,
    GetDistance,
    GetName,
    Ignore,
    Self,
    SetFindDistance,
    UseSkill,
)

from logger import logger
from packages.base.trainer import BaseSkillTrainer
from packages.client import inventory, targeting
from packages.events import Emit


class TargetedMobileTrainer(BaseSkillTrainer):
    """Base trainer for skills that target a nearby NPC, animal, or player."""

    _SEARCH_DISTANCE = 10
    _NOTORIETIES = (7, 1, 4, 2, 3, 5, 6)

    def __init__(
        self,
        emit: Emit,
        skill_name: str,
        wait_time: float = 1.5,
        poll_interval: float = 0.5,
    ) -> None:
        super().__init__(
            emit,
            skill_name=skill_name,
            wait_time=wait_time,
            poll_interval=poll_interval,
        )
        self._target_id = 0

    def _find_nearby_target(self) -> int:
        SetFindDistance(self._SEARCH_DISTANCE)
        Ignore(Self())
        for noto in self._NOTORIETIES:
            for target_id in targeting.mobile_ids(noto):
                if (
                    not target_id
                    or target_id == Self()
                    or not self._usable(target_id)
                    or not self._accepts(target_id)
                ):
                    continue
                logger.info(
                    "%s target found: %s (0x%X)",
                    self._skill,
                    GetName(target_id),
                    target_id,
                )
                return target_id
        return 0

    def _accepts(self, _serial: int) -> bool:
        """Reject mobiles that can never raise the skill, before using it."""
        return True

    def _no_target(self, wanted: str = "target") -> None:
        reason = f"no nearby {wanted} found"
        if self._excluded():
            reason += " (the others were refused)"
        self._skip(reason)

    def _get_target(self) -> int:
        if self._custom_target_id:
            return self._custom_target_id
        if (
            self._target_id
            and self._usable(self._target_id)
            and 0 <= GetDistance(self._target_id) <= self._SEARCH_DISTANCE
            and self._accepts(self._target_id)
        ):
            return self._target_id
        self._target_id = self._find_nearby_target()
        return self._target_id

    def perform_skill(self) -> None:
        """Target a nearby mobile and apply the skill."""
        target_id = self._get_target()
        if not target_id:
            self._no_target()
            return
        CancelTarget()
        self._begin_attempt(target_id)
        UseSkill(self._skill)
        self._target_object(target_id)


class TargetedItemTrainer(BaseSkillTrainer):
    """Base trainer for skills that target an equipped or backpack item."""

    def __init__(
        self,
        emit: Emit,
        skill_name: str,
        wait_time: float = 1.5,
        poll_interval: float = 0.5,
    ) -> None:
        super().__init__(
            emit,
            skill_name=skill_name,
            wait_time=wait_time,
            poll_interval=poll_interval,
        )
        self._target_id = 0

    def _find_target_item(self) -> int:
        excluded = self._excluded()
        for item_id in inventory.held():
            if item_id not in excluded:
                return item_id
        item_id = inventory.find_type(inventory.ANY)
        if item_id and item_id not in excluded:
            return item_id
        return next(
            (
                item
                for item in inventory.find_ids(Backpack())
                if item not in excluded
            ),
            0,
        )

    def _get_target(self) -> int:
        if self._custom_target_id:
            return self._custom_target_id
        if not (
            self._target_id
            and self._usable(self._target_id)
            and inventory.exists(self._target_id)
        ):
            self._target_id = self._find_target_item()
            if self._target_id:
                logger.info(
                    "%s target item: %s (0x%X)",
                    self._skill,
                    GetName(self._target_id),
                    self._target_id,
                )
        return self._target_id

    def perform_skill(self) -> None:
        """Target an equipped or backpack item and apply the skill."""
        target_id = self._get_target()
        if not target_id:
            self._skip("no usable item found in hands/backpack")
            return
        CancelTarget()
        self._begin_attempt(target_id)
        UseSkill(self._skill)
        self._target_object(target_id)
