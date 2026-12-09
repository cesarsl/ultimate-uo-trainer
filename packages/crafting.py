"""Crafting skill trainer module."""

from logger import logger
from packages.base import BaseSkillTrainer
from stealth import (
    Backpack,
    FindItem,
    FindTypesArrayEx,
    GetGumpsCount,
    GetType,
    LhandLayer,
    NumGumpButton,
    ObjAtLayer,
    RhandLayer,
    UseObject,
    UseSkill,
)


class CraftingTrainer(BaseSkillTrainer):
    """Base trainer for craft-gump skills with skill-bracket recipe selection."""

    _TOOL_TYPES = []
    _MAKE_LAST_BUTTON = 21
    _USE_SKILL_TO_OPEN = False
    # Optional tuples of (max_skill, category_btn, item_btn, recipe_name)
    _RECIPES = ()

    def __init__(self, window, skill_name: str, wait_time: float = 2.5) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=wait_time)
        self._tool_id = 0
        self._last_bracket = None

    def _find_tool(self) -> int:
        for layer in (RhandLayer(), LhandLayer()):
            item_id = ObjAtLayer(layer)
            if item_id and GetType(item_id) in self._TOOL_TYPES:
                return item_id
        return (
            FindTypesArrayEx(self._TOOL_TYPES, [0xFFFF], [Backpack()], True)
            or FindItem()
        )

    def _select_recipe(self):
        for bracket in self._RECIPES:
            if self._current < bracket[0]:
                return bracket
        return self._RECIPES[-1] if self._RECIPES else None

    def _open_craft_gump(self) -> bool:
        if self._USE_SKILL_TO_OPEN:
            UseSkill(self._skill)
            return True

        if not self._tool_id:
            self._tool_id = self._find_tool()
        if not self._tool_id:
            logger.warning("%s: no crafting tool found in backpack.", self._skill)
            self._window.Element("status_bar").Update(
                f"{self._skill}: no crafting tool found"
            )
            return False

        UseObject(self._tool_id)
        return True

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        before = GetGumpsCount()
        if not self._open_craft_gump():
            return
        self._stop_event.wait(0.4)
        gump_count = GetGumpsCount()
        if gump_count <= 0 or (before > 0 and gump_count < before):
            return

        gump_idx = gump_count - 1
        recipe = self._select_recipe()
        if recipe is not None and recipe != self._last_bracket:
            _, cat_btn, item_btn, recipe_name = recipe
            logger.info("%s: switching recipe to %s", self._skill, recipe_name)
            self._window.Element("status_bar").Update(
                f"{self._skill}: crafting {recipe_name}"
            )
            self._set_skill_status(f"Crafting {recipe_name}")
            NumGumpButton(gump_idx, cat_btn)
            self._stop_event.wait(0.3)
            gump_idx = max(0, GetGumpsCount() - 1)
            NumGumpButton(gump_idx, item_btn)
            self._last_bracket = recipe
        else:
            NumGumpButton(gump_idx, self._MAKE_LAST_BUTTON)


def make_crafting_trainer(
    skill_name: str,
    tool_types,
    recipes=(),
    wait_time: float = 2.5,
    make_last_button: int = 21,
    use_skill_to_open: bool = False,
):
    """Create a CraftingTrainer subclass bound to a specific crafting skill."""

    class _SkillCraftingTrainer(CraftingTrainer):
        _TOOL_TYPES = list(tool_types)
        _RECIPES = tuple(recipes)
        _MAKE_LAST_BUTTON = make_last_button
        _USE_SKILL_TO_OPEN = use_skill_to_open

        def __init__(self, window) -> None:
            super().__init__(window, skill_name=skill_name, wait_time=wait_time)

    _SkillCraftingTrainer.__name__ = skill_name.replace(" ", "").replace("/", "")
    _SkillCraftingTrainer.__doc__ = f"{skill_name} Skill Trainer Thread"
    return _SkillCraftingTrainer


# ServUO CraftGump button IDs:
# categories (1, 8, 15, ...), items (2, 9, 16, ...), Make Last (21)
Alchemy = make_crafting_trainer(
    "Alchemy",
    [0x0E9B],
    recipes=(
        (45.0, 1, 2, "Agility"),
        (65.0, 1, 9, "Greater Agility"),
        (85.0, 8, 2, "Greater Heal"),
        (120.0, 15, 2, "Deadly Poison"),
    ),
)
Blacksmithy = make_crafting_trainer(
    "Blacksmithy",
    [0x13E3, 0x13E4, 0x0FBB, 0x0FBC, 0x0FB4, 0x0FB5],
    recipes=(
        (45.0, 22, 2, "Dagger"),
        (60.0, 29, 2, "Mace"),
        (75.0, 22, 9, "Katana"),
        (95.0, 8, 2, "Platemail Gorget"),
        (120.0, 8, 9, "Platemail Gloves"),
    ),
)
BowcraftFletching = make_crafting_trainer(
    "Bowcraft/Fletching",
    [0x1022],
    recipes=(
        (50.0, 1, 2, "Kindling / Shaft"),
        (70.0, 8, 2, "Bow"),
        (90.0, 8, 9, "Crossbow"),
        (120.0, 8, 16, "Heavy Crossbow"),
    ),
)
Carpentry = make_crafting_trainer(
    "Carpentry",
    [0x1034, 0x1035, 0x1028, 0x1029, 0x102A, 0x102B],
    recipes=(
        (45.0, 1, 2, "Barrel Staves"),
        (65.0, 8, 2, "Wooden Shield"),
        (85.0, 15, 2, "Quarter Staff"),
        (120.0, 15, 9, "Gnarled Staff"),
    ),
)
Cartography = make_crafting_trainer(
    "Cartography",
    [0x0FBF, 0x0FC0],
    recipes=(
        (50.0, 1, 2, "Local Map"),
        (75.0, 1, 9, "City Map"),
        (120.0, 1, 16, "World Map"),
    ),
)
Cooking = make_crafting_trainer(
    "Cooking",
    [0x097F, 0x103E, 0x1043],
    recipes=(
        (50.0, 1, 2, "Dough"),
        (75.0, 8, 2, "Bread Loaf"),
        (120.0, 15, 2, "Fish Steak"),
    ),
)
Imbuing = make_crafting_trainer(
    "Imbuing", [], wait_time=3.0, make_last_button=2, use_skill_to_open=True
)
Inscription = make_crafting_trainer(
    "Inscription",
    [0x0FBF, 0x0FC0],
    recipes=(
        (45.0, 8, 2, "Recall / 4th Circle"),
        (70.0, 15, 2, "Mark / 6th Circle"),
        (90.0, 22, 2, "Flamestrike / 7th Circle"),
        (120.0, 29, 2, "Resurrection / 8th Circle"),
    ),
    wait_time=3.0,
)
Tailoring = make_crafting_trainer(
    "Tailoring",
    [0x0F9D],
    recipes=(
        (45.0, 8, 2, "Skullcap / Cloth"),
        (65.0, 15, 2, "Fancy Shirt"),
        (85.0, 22, 2, "Leather Gorget"),
        (120.0, 29, 2, "Studded Gorget"),
    ),
)
Tinkering = make_crafting_trainer(
    "Tinkering",
    [0x1EB8, 0x1EB9, 0x1EBC],
    recipes=(
        (45.0, 1, 2, "Lockpick"),
        (65.0, 8, 2, "Scissors"),
        (85.0, 15, 2, "Spyglass"),
        (120.0, 22, 2, "Clock"),
    ),
)
