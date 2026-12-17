"""Crafting session lifecycle, tool selection and menu actions."""

from __future__ import annotations

from typing import ClassVar

from stealth import (
    Backpack,
    FindTypesArrayEx,
    GetFindedList,
    GetGumpsCount,
    GetQuantity,
    GetType,
    IsContainer,
    LhandLayer,
    NumGumpButton,
    ObjAtLayer,
    RhandLayer,
    UseObject,
    UseSkill,
)

from logger import logger
from packages.base import BaseSkillTrainer
from packages.servuo_data import CraftRecipe

from .gumps import CraftGump
from .inventory import move_stack
from .outputs import OutputTracking
from .resources import ResourceRefill


class CraftingTrainer(ResourceRefill, OutputTracking, BaseSkillTrainer):
    """Base trainer for craft-gump skills with skill-bracket recipe selection."""

    _TOOL_TYPES = ()
    _RESOURCE_TYPES = ()
    _RESOURCE_ALIASES: ClassVar[dict] = {}
    _OUTPUT_TYPES = ()
    _CONVERT_LOGS_TO_BOARDS = False
    _MAKE_LAST_BUTTON = 21
    _USE_SKILL_TO_OPEN = False
    _RECIPES: tuple[CraftRecipe, ...] = ()

    def __init__(self, window, skill_name: str, wait_time: float = 2.5) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=wait_time)
        self._tool_id = 0
        self._unusable_tool_ids = set()
        self._last_bracket = None
        self._resource_container_id = 0
        self._output_container_id = 0
        self._pending_outputs = {}
        self._observed_outputs = {}
        self._last_output_types = ()
        self._last_output_scan = ()
        self._gump = CraftGump()

    def _find_tool_in_container(self, container_id: int) -> int:
        """Find a non-exhausted crafting tool in one container."""
        found = FindTypesArrayEx(self._TOOL_TYPES, [0xFFFF], [container_id], True)
        if found and found not in self._unusable_tool_ids:
            return found
        if found:
            for item_id in GetFindedList() or []:
                if item_id and item_id not in self._unusable_tool_ids:
                    return item_id
        return 0

    def _find_tool(self) -> int:
        """Find a tool in hand, backpack, or the selected supply container."""
        for layer in (RhandLayer(), LhandLayer()):
            item_id = ObjAtLayer(layer)
            if not item_id or item_id in self._unusable_tool_ids:
                continue
            try:
                if GetType(item_id) in self._TOOL_TYPES:
                    return item_id
            except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
                continue

        backpack_id = Backpack()
        tool_id = self._find_tool_in_container(backpack_id)
        if tool_id:
            return tool_id

        container_id = self._resource_container_id
        if not container_id or container_id == backpack_id:
            return 0
        if not IsContainer(container_id):
            return 0
        tool_id = self._find_tool_in_container(container_id)
        if not tool_id:
            return 0
        amount = max(1, int(GetQuantity(tool_id)))
        if self._stop_event.is_set():
            return 0
        if not move_stack(tool_id, amount, backpack_id):
            logger.warning(
                "%s: could not retrieve crafting tool 0x%X from container",
                self._skill,
                tool_id,
            )
            return 0
        return 0 if self._stop_event.wait(0.3) else tool_id

    def _replace_tool(self, item_id: int, reason: str) -> bool:
        """Retire a depleted/unresponsive tool and select another one."""
        if item_id:
            self._unusable_tool_ids.add(item_id)
        self._tool_id = self._find_tool()
        if not self._tool_id:
            return False
        logger.info(
            "%s: %s; switching to crafting tool 0x%X",
            self._skill,
            reason,
            self._tool_id,
        )
        self._set_status(f"{self._skill}: switching to replacement crafting tool")
        return True

    def _stop_crafting(self, message: str) -> None:
        logger.warning("%s: %s", self._skill, message)
        self._set_status(f"{self._skill}: {message}")
        self._stop_event.set()

    def _select_recipe(self) -> CraftRecipe | None:
        for bracket in self._RECIPES:
            if self._current < bracket.max_skill:
                return bracket
        return self._RECIPES[-1] if self._RECIPES else None

    def _open_craft_gump(self) -> bool:
        if self._stop_event.is_set():
            return False
        if self._USE_SKILL_TO_OPEN:
            UseSkill(self._skill)
            return True

        if self._tool_id:
            try:
                tool_type = GetType(self._tool_id)
            except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
                tool_type = 0
            if tool_type not in self._TOOL_TYPES:
                self._unusable_tool_ids.add(self._tool_id)
                self._tool_id = 0
        if not self._tool_id:
            self._tool_id = self._find_tool()
        if self._stop_event.is_set():
            return False
        if not self._tool_id:
            self._stop_crafting("no crafting tool found in backpack or container")
            return False

        UseObject(self._tool_id)
        return True

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        previous_count = GetGumpsCount()
        if not self._open_craft_gump():
            return
        if self._stop_event.wait(0.4):
            return
        gump_count = GetGumpsCount()
        if gump_count <= 0 or gump_count < previous_count:
            if not self._USE_SKILL_TO_OPEN and self._tool_id:
                self._replace_tool(self._tool_id, "tool did not open a crafting gump")
            return

        gump_idx = gump_count - 1
        recipe = self._select_recipe()
        recipe_name = recipe.name if recipe else self._skill
        output_types = recipe.output_types if recipe else ()
        if recipe is not None and recipe != self._last_bracket:
            logger.info("%s: switching recipe to %s", self._skill, recipe_name)
            self._set_status(f"{self._skill}: crafting {recipe_name}")
            if self._stop_event.is_set():
                return
            NumGumpButton(gump_idx, recipe.category_button)
            if self._stop_event.wait(0.3):
                return
            gump_idx = GetGumpsCount() - 1
            if gump_idx < 0:
                return
            button = recipe.item_button
        else:
            button = self._MAKE_LAST_BUTTON

        before = self._inventory_snapshot(output_types)
        self._observe_output_snapshot(before, self._last_output_types)
        if self._stop_event.is_set():
            return
        NumGumpButton(gump_idx, button)
        self._last_bracket = recipe
        if self._stop_event.wait(0.5):
            return
        gump_text = self._gump.craft_gump_text(gump_idx)
        if self._gump.has_backpack_full(gump_text):
            if self._deposit_outputs_if_overweight(force=True):
                self._set_status(
                    f"{self._skill}: backpack full; crafted items deposited; retrying"
                )
            return
        if self._gump.has_resource_shortage(gump_text):
            moved = self._refill_resources(
                self._recipe_resource_types(recipe),
                recipe.resource_amounts if recipe else (),
            )
            if self._stop_event.is_set():
                return
            if moved:
                self._set_status(
                    f"{self._skill}: resources retrieved; retrying {recipe_name}"
                )
                return
            self._stop_crafting(f"out of resources for {recipe_name}; trainer stopped")
            return
        self._record_crafted_outputs(before, output_types)


def make_crafting_trainer(
    skill_name: str,
    tool_types,
    recipes=(),
    wait_time: float = 2.5,
    make_last_button: int = 21,
    use_skill_to_open: bool = False,
    resource_types=(),
    resource_aliases=None,
    convert_logs_to_boards: bool = False,
):
    """Create a CraftingTrainer subclass bound to a specific crafting skill."""
    recipes = tuple(recipes)
    output_types = tuple(
        dict.fromkeys(t for recipe in recipes for t in recipe.output_types)
    )

    class _SkillCraftingTrainer(CraftingTrainer):
        _TOOL_TYPES = tuple(tool_types)
        _RESOURCE_TYPES = tuple(resource_types)
        _RESOURCE_ALIASES: ClassVar[dict] = dict(resource_aliases or {})
        _OUTPUT_TYPES = output_types
        _RECIPES = recipes
        _MAKE_LAST_BUTTON = make_last_button
        _USE_SKILL_TO_OPEN = use_skill_to_open
        _CONVERT_LOGS_TO_BOARDS = convert_logs_to_boards

        def __init__(self, window) -> None:
            super().__init__(window, skill_name=skill_name, wait_time=wait_time)

    _SkillCraftingTrainer.__name__ = skill_name.replace(" ", "").replace("/", "")
    _SkillCraftingTrainer.__doc__ = f"{skill_name} Skill Trainer Thread"
    return _SkillCraftingTrainer
