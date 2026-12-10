"""Gathering skill trainer module."""

from stealth import (
    Backpack,
    CancelTarget,
    FindItem,
    FindTypesArrayEx,
    GetType,
    GetX,
    GetY,
    GetZ,
    LhandLayer,
    ObjAtLayer,
    RhandLayer,
    Self,
    TargetToXYZ,
    UseObject,
    WaitForTarget,
)

from logger import logger
from packages.base import BaseSkillTrainer


class GatheringTrainer(BaseSkillTrainer):
    """Base trainer for tool-based gathering skills (Mining, Lumberjacking, Fishing)."""

    _TOOL_TYPES = ()
    _OFFSET_X = 0
    _OFFSET_Y = 0

    def __init__(self, window, skill_name: str, wait_time: float = 2.0) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=wait_time)
        self._tool_id = 0

    def _find_tool(self) -> int:
        for layer in (RhandLayer(), LhandLayer()):
            item_id = ObjAtLayer(layer)
            if item_id and GetType(item_id) in self._TOOL_TYPES:
                return item_id
        return (
            FindTypesArrayEx(self._TOOL_TYPES, [0xFFFF], [Backpack()], True)
            or FindItem()
        )

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if not self._tool_id:
            self._tool_id = self._find_tool()
        if not self._tool_id:
            logger.warning("%s: no gathering tool found.", self._skill)
            self._window.Element("status_bar").Update(f"{self._skill}: no tool found")
            return

        CancelTarget()
        UseObject(self._tool_id)
        if WaitForTarget(2000):
            me = Self()
            TargetToXYZ(
                GetX(me) + self._OFFSET_X,
                GetY(me) + self._OFFSET_Y,
                GetZ(me),
            )


class Mining(GatheringTrainer):
    """Mining Skill Trainer Thread"""

    _TOOL_TYPES = (0x0E86, 0x0F39)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Mining", wait_time=2.0)


class Lumberjacking(GatheringTrainer):
    """Lumberjacking Skill Trainer Thread"""

    _TOOL_TYPES = (0x0F43, 0x0F44, 0x0F49, 0x0F4B, 0x13FA, 0x1443)
    _OFFSET_X = 1

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Lumberjacking", wait_time=2.0)


class Fishing(GatheringTrainer):
    """Fishing Skill Trainer Thread"""

    _TOOL_TYPES = (0x0DBF, 0x0DC0)
    _OFFSET_X = 2

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Fishing", wait_time=4.0)
