"""Runtime access to the generated, pinned ServUO trainer catalog."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_CATALOG_PATH = (
    Path(__file__).resolve().parent.parent
    / "assets"
    / "metadata"
    / "servuo_trainer_catalog.json"
)


@lru_cache(maxsize=1)
def _catalog():
    try:
        with _CATALOG_PATH.open("r", encoding="utf-8") as source:
            data = json.load(source)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Could not load ServUO trainer data from {_CATALOG_PATH}: {exc}"
        ) from exc
    if not isinstance(data, dict) or not isinstance(data.get("source"), dict):
        raise TypeError(f"Invalid ServUO trainer catalog: {_CATALOG_PATH}")
    if not data["source"].get("revision"):
        raise RuntimeError("ServUO trainer catalog has no pinned source revision.")
    return data


def _key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def _client_graphic(item_id):
    """Map ServUO's high art IDs to the 14-bit IDs Stealth returns."""
    return item_id & 0x3FFF if isinstance(item_id, int) else item_id


def servuo_skills():
    """Return skill names and IDs from the source skill table."""
    skills = _catalog().get("skills")
    if not isinstance(skills, list):
        raise TypeError("ServUO trainer catalog has no skill table.")
    return tuple(sorted(skills, key=lambda row: row["id"]))


@dataclass(frozen=True)
class SpellBracket:
    """Spell selected below an exclusive skill threshold."""

    max_skill: float
    name: str
    mana_cost: int
    self_target: bool
    special_move: bool
    tithing: int


def servuo_spell_plan(skill, plan) -> tuple[SpellBracket, ...]:
    """Combine app training thresholds with ServUO spell names and mana costs."""
    source_rows = {
        _key(row.get("name")): row
        for row in _catalog().get("spell_trainers", [])
        if row.get("skill") == skill
    }
    result = []
    for max_skill, cast_name, self_target in plan:
        if result and max_skill <= result[-1].max_skill:
            raise ValueError(f"{skill} needs ascending spell brackets.")
        source_row = source_rows.get(_key(cast_name))
        if source_row is None:
            raise TypeError(
                f"{skill} trainer spell {cast_name!r} is missing from ServUO data."
            )
        definition = source_row.get("servuo") or {}
        mana_cost = definition.get("required_mana")
        if isinstance(mana_cost, bool) or not isinstance(mana_cost, int):
            raise TypeError(
                f"ServUO does not define a mana cost for {skill} spell {cast_name!r}."
            )
        if source_row.get("trainer_max_skill") != max_skill:
            raise RuntimeError(
                f"{skill} trainer threshold for {cast_name!r} differs from the "
                "generated ServUO trainer catalog; regenerate the catalog."
            )
        if bool(source_row.get("self_target")) != bool(self_target):
            raise RuntimeError(
                f"{skill} target rule for {cast_name!r} differs from the "
                "generated ServUO trainer catalog; regenerate the catalog."
            )
        result.append(
            SpellBracket(
                max_skill,
                cast_name,
                mana_cost,
                self_target,
                definition["kind"] == "special_move",
                definition.get("required_tithing") or 0,
            )
        )
    if not result:
        raise ValueError(f"{skill} has no spell brackets.")
    return tuple(result)


def _crafting_trainer(skill):
    for row in _catalog().get("crafting_trainers", []):
        if row.get("skill") == skill:
            return row
    return None


@dataclass(frozen=True)
class CraftRecipe:
    """One training bracket and its ServUO crafting menu selection."""

    min_skill: float
    max_skill: float
    category_button: int
    item_button: int
    name: str
    output_types: tuple[int, ...]
    resource_amounts: tuple[tuple[int, int], ...]

    @property
    def resource_types(self) -> tuple[int, ...]:
        """Return distinct graphics in recipe order."""
        return tuple(dict.fromkeys(graphic for graphic, _ in self.resource_amounts))


def servuo_craft_plan(skill, selected_items) -> tuple[CraftRecipe, ...]:
    """Return recipe buttons, output graphics, and exact material requirements."""
    trainer = _crafting_trainer(skill)
    if trainer is None:
        raise RuntimeError(f"No ServUO craft plan exists for {skill}.")
    source_recipes = trainer.get("recipes", [])
    requested = []
    for selection in selected_items:
        if isinstance(selection, str):
            requested.append((selection, selection))
        else:
            requested.append(tuple(selection))
    generated = [
        (row.get("item_class"), row.get("trainer_label")) for row in source_recipes
    ]
    selected = set(requested)
    ordered_selection = [item for item in generated if item in selected]
    if (
        requested != ordered_selection
        or len(selected) != len(requested)
        or any(item not in generated for item in requested)
    ):
        raise RuntimeError(
            f"{skill} recipe plan must be an ordered subset of the generated "
            "ServUO trainer catalog."
        )

    recipes = []
    for row in source_recipes:
        if (row.get("item_class"), row.get("trainer_label")) not in selected:
            continue
        recipe = CraftRecipe(
            min_skill=row.get("min_skill"),
            max_skill=row.get("max_skill"),
            category_button=row.get("category_button_id"),
            item_button=row.get("recipe_button_id"),
            name=row.get("trainer_label"),
            output_types=(_client_graphic(row.get("output_item_id")),),
            resource_amounts=tuple(
                (_client_graphic(resource.get("type_id")), resource.get("amount"))
                for resource in row.get("resources", [])
            ),
        )
        if (
            isinstance(recipe.min_skill, bool)
            or not isinstance(recipe.min_skill, (int, float))
            or isinstance(recipe.max_skill, bool)
            or not isinstance(recipe.max_skill, (int, float))
            or recipe.max_skill < recipe.min_skill
            or not isinstance(recipe.category_button, int)
            or not isinstance(recipe.item_button, int)
            or not isinstance(recipe.name, str)
            or not isinstance(recipe.output_types[0], int)
        ):
            raise TypeError(
                f"ServUO recipe data for {skill}/{row.get('item_class')} is incomplete."
            )
        if any(
            isinstance(item_type, bool)
            or not isinstance(item_type, int)
            or item_type <= 1
            or isinstance(amount, bool)
            or not isinstance(amount, int)
            or amount <= 0
            for item_type, amount in recipe.resource_amounts
        ):
            raise TypeError(
                f"ServUO recipe material quantities for {skill}/"
                f"{row.get('item_class')} are incomplete."
            )
        recipes.append(recipe)
    return tuple(recipes)


def servuo_craft_tool_types(skill, requested_types=()):
    """Return source catalog tool graphics, retaining Imbuing's app-specific list."""
    trainer = _crafting_trainer(skill)
    if trainer is None:
        return tuple(requested_types)
    requested = tuple(sorted(set(requested_types)))
    source_types = tuple(
        _client_graphic(item_type) for item_type in trainer.get("tool_type_ids", ())
    )
    requested = tuple(_client_graphic(item_type) for item_type in requested)
    if requested and requested != source_types:
        raise RuntimeError(
            f"{skill} tool types differ from the generated ServUO trainer catalog; "
            "regenerate the catalog."
        )
    return source_types


def servuo_craft_resource_types(skill, fallback=()):
    """Return source recipe resource graphics for a trainer plan."""
    trainer = _crafting_trainer(skill)
    if trainer is None:
        return tuple(fallback)
    return tuple(
        _client_graphic(item_type) for item_type in trainer.get("resource_type_ids", ())
    )
