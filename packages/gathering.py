"""Gathering skill trainer module."""

from stealth import (
    Backpack,
    CancelTarget,
    FindTypesArrayEx,
    GetStaticTilesArray,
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
    WaitTargetTile,
    WorldNum,
)

from logger import logger
from packages.base import BaseSkillTrainer


class GatheringTrainer(BaseSkillTrainer):
    """Base trainer for tool-based gathering skills (Mining, Lumberjacking, Fishing)."""

    _TOOL_TYPES = ()
    _OFFSET_X = 0
    _OFFSET_Y = 0
    _NO_TARGET_MESSAGE = "no harvestable target nearby"

    def __init__(self, window, skill_name: str, wait_time: float = 2.0) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=wait_time)
        self._tool_id = 0

    def _find_tool(self) -> int:
        for layer in (RhandLayer(), LhandLayer()):
            item_id = ObjAtLayer(layer)
            if item_id and GetType(item_id) in self._TOOL_TYPES:
                return item_id
        return FindTypesArrayEx(self._TOOL_TYPES, [0xFFFF], [Backpack()], True)

    def _target_coordinates(self):
        me = Self()
        return (
            GetX(me) + self._OFFSET_X,
            GetY(me) + self._OFFSET_Y,
            GetZ(me),
        )

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        if not self._tool_id:
            self._tool_id = self._find_tool()
        if not self._tool_id:
            logger.warning("%s: no gathering tool found.", self._skill)
            self._window.Element("status_bar").Update(f"{self._skill}: no tool found")
            return

        target = self._target_coordinates()
        if target is None:
            logger.warning("%s: %s.", self._skill, self._NO_TARGET_MESSAGE)
            self._window.Element("status_bar").Update(
                f"{self._skill}: {self._NO_TARGET_MESSAGE}"
            )
            return

        CancelTarget()
        UseObject(self._tool_id)
        if WaitForTarget(2000):
            self._send_target(target)

    def _send_target(self, target) -> None:
        TargetToXYZ(*target)


class Mining(GatheringTrainer):
    """Mining Skill Trainer Thread"""

    _TOOL_TYPES = (0x0E86, 0x0F39)

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Mining", wait_time=2.0)


class Lumberjacking(GatheringTrainer):
    """Lumberjacking Skill Trainer Thread"""

    _TOOL_TYPES = (0x0F43, 0x0F44, 0x0F49, 0x0F4B, 0x13FA, 0x1443)
    _TREE_SEARCH_RADIUS = 2
    _NO_TARGET_MESSAGE = "no tree within 2 tiles"
    # ServUO lumberjacking IDs normalized to static-art tile IDs.
    _TREE_TILE_TYPES = (
        0x0CCA, 0x0CCB, 0x0CCC, 0x0CCD, 0x0CCE, 0x0CCF, 0x0CD0, 0x0CD1,
        0x0CD2, 0x0CD3, 0x0CD4, 0x0CD5, 0x0CD6, 0x0CD7, 0x0CD8, 0x0CD9,
        0x0CDA, 0x0CDB, 0x0CDC, 0x0CDD, 0x0CDE, 0x0CDF, 0x0CE0, 0x0CE1,
        0x0CE2, 0x0CE3, 0x0CE4, 0x0CE5, 0x0CE6, 0x0CE7, 0x0CE8, 0x0CF8,
        0x0CF9, 0x0CFA, 0x0CFB, 0x0CFC, 0x0CFD, 0x0CFE, 0x0CFF, 0x0D00,
        0x0D01, 0x0D02, 0x0D03, 0x0D41, 0x0D42, 0x0D43, 0x0D44, 0x0D45,
        0x0D46, 0x0D47, 0x0D48, 0x0D49, 0x0D4A, 0x0D4B, 0x0D4C, 0x0D4D,
        0x0D4E, 0x0D4F, 0x0D50, 0x0D51, 0x0D52, 0x0D53, 0x0D57, 0x0D58,
        0x0D59, 0x0D5A, 0x0D5B, 0x0D5C, 0x0D5D, 0x0D5E, 0x0D5F, 0x0D60,
        0x0D61, 0x0D62, 0x0D63, 0x0D64, 0x0D65, 0x0D66, 0x0D67, 0x0D68,
        0x0D69, 0x0D6E, 0x0D6F, 0x0D70, 0x0D71, 0x0D72, 0x0D73, 0x0D74,
        0x0D75, 0x0D76, 0x0D77, 0x0D78, 0x0D79, 0x0D7A, 0x0D7B, 0x0D7C,
        0x0D7D, 0x0D7E, 0x0D7F, 0x0D84, 0x0D85, 0x0D86, 0x0D87, 0x0D88,
        0x0D89, 0x0D8A, 0x0D8B, 0x0D8C, 0x0D8D, 0x0D8E, 0x0D8F, 0x0D90,
        0x0D95, 0x0D96, 0x0D97, 0x0D99, 0x0D9A, 0x0D9B, 0x0D9D, 0x0D9E,
        0x0D9F, 0x0DA1, 0x0DA2, 0x0DA3, 0x0DA5, 0x0DA6, 0x0DA7, 0x0DA9,
        0x0DAA, 0x0DAB, 0x12B5, 0x12B6, 0x12B7, 0x12B8, 0x12B9, 0x12BA,
        0x12BB, 0x12BC, 0x12BD, 0x12BE, 0x12BF, 0x12C0, 0x12C1, 0x12C2,
        0x12C3, 0x12C4, 0x12C5, 0x12C6, 0x12C7,
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Lumberjacking", wait_time=2.0)

    def _target_coordinates(self):
        me = Self()
        x, y = GetX(me), GetY(me)
        radius = self._TREE_SEARCH_RADIUS
        trees = GetStaticTilesArray(
            max(0, x - radius),
            max(0, y - radius),
            min(0xFFFF, x + radius),
            min(0xFFFF, y + radius),
            WorldNum(),
            list(self._TREE_TILE_TYPES),
        ) or []

        reachable = []
        for tree in trees:
            tile, tree_x, tree_y, tree_z = (int(value) for value in tree)
            dx, dy = abs(tree_x - x), abs(tree_y - y)
            distance = max(dx, dy)
            if distance <= radius:
                reachable.append(
                    (distance, dx + dy, tree_x, tree_y, tree_z, tile)
                )

        if not reachable:
            return None
        _, _, tree_x, tree_y, tree_z, tile = min(reachable)
        return tile, tree_x, tree_y, tree_z

    def _send_target(self, target) -> None:
        WaitTargetTile(*target)


class Fishing(GatheringTrainer):
    """Fishing Skill Trainer Thread"""

    _TOOL_TYPES = (0x0DBF, 0x0DC0)
    _OFFSET_X = 2

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Fishing", wait_time=4.0)
