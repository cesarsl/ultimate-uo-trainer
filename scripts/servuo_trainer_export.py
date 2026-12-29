"""Export ServUO data referenced by the trainer packages."""

import argparse
import ast
import json
import re
from collections import defaultdict
from pathlib import Path

try:
    from scripts.servuo_crafting_export import (
        _class_item_ids,
        _iter_calls,
        _literal,
        _mask_comments,
        _matching,
    )
except ImportError:
    from servuo_crafting_export import (
        _class_item_ids,
        _iter_calls,
        _literal,
        _mask_comments,
        _matching,
    )

_CLASS_PATTERN = re.compile(
    r"\bclass\s+(\w+)\s*(?:<[^>]+>)?\s*(?::\s*([^\{\n]+))?\s*\{"
)
_MAGERY_CIRCLES = (
    "First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"
)


def _csharp_string(value):
    try:
        parsed = ast.literal_eval(value.strip())
    except (SyntaxError, ValueError):
        return None
    return parsed if isinstance(parsed, str) else None


def _numeric_property(source, name):
    match = re.search(rf"\b{re.escape(name)}\s*\{{", source)
    if match:
        open_pos = source.find("{", match.start(), match.end())
        close_pos = _matching(source, open_pos, "{", "}")
        body = source[open_pos + 1 : close_pos]
        result = re.search(r"\breturn\s+([^;]+);", body)
        if result:
            return _source_number(result.group(1))
    expression = re.search(
        rf"\b{re.escape(name)}\s*=>\s*([^;]+);", source
    )
    return _source_number(expression.group(1)) if expression else None


def _source_number(expression):
    number = _literal(expression)
    if number is not None:
        return number
    conditional = re.fullmatch(
        r"Core\.\w+\s*\?\s*([^:]+)\s*:\s*(.+)", expression.strip()
    )
    # ServUO export defaults to all Core feature flags enabled.
    return _literal(conditional.group(1)) if conditional else None


def _enum_property(source, name, enum_type):
    match = re.search(
        rf"\b{re.escape(name)}\s*\{{.*?\breturn\s+{re.escape(enum_type)}\.(\w+)",
        source,
        re.DOTALL,
    )
    if match:
        return match.group(1)
    match = re.search(
        rf"\b{re.escape(name)}\s*=>\s*{re.escape(enum_type)}\.(\w+)", source
    )
    return match.group(1) if match else None


def _skills(source_root):
    path = source_root / "Server/Skills.cs"
    if not path.is_file():
        raise ValueError(f"ServUO skill table not found: {path}")
    source = _mask_comments(path.read_text(encoding="utf-8", errors="replace"))
    records = []
    for call in _iter_calls(source, ("SkillInfo",)):
        args = call["args"]
        if len(args) < 6:
            continue
        skill_id = _literal(args[0])
        name = _csharp_string(args[1])
        title = _csharp_string(args[5])
        if not isinstance(skill_id, int) or not name:
            continue
        records.append({
            "id": skill_id,
            "name": name,
            "title": title,
            "localization_cliloc_id": 1044060 + skill_id,
            "strength_scale": _literal(args[2]),
            "dexterity_scale": _literal(args[3]),
            "intelligence_scale": _literal(args[4]),
            "source": {"file": "Server/Skills.cs", "line": call["line"]},
        })
    return sorted(records, key=lambda record: record["id"])


def _trainer_spell_configs(project_root):
    """Read literal spell plans without importing Stealth or the runtime catalog."""
    relative_path = "packages/spellcasting/plans.py"
    path = project_root / relative_path
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    records = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "make_spell_trainer"
        ):
            continue
        try:
            skill, plan = map(ast.literal_eval, node.args)
        except (ValueError, TypeError) as exc:
            raise ValueError(
                f"{path}:{node.lineno}: expected a literal skill and spell plan."
            ) from exc
        for max_skill, name, self_target in plan:
            records.append({
                "skill": skill,
                "name": name,
                "trainer_max_skill": max_skill,
                "self_target": self_target,
                "trainer_source": relative_path,
            })
    if not records:
        raise ValueError(f"No spell plans found in {path}.")
    return records


def _trainer_crafting_plans(project_root, crafting_catalog):
    system_by_trainer = {
        "Alchemy": "DefAlchemy",
        "Blacksmithy": "DefBlacksmithy",
        "Bowcraft/Fletching": "DefBowFletching",
        "Carpentry": "DefCarpentry",
        "Cartography": "DefCartography",
        "Cooking": "DefCooking",
        "Inscription": "DefInscription",
        "Tailoring": "DefTailoring",
        "Tinkering": "DefTinkering",
    }
    source_systems = crafting_catalog.get("systems", {})
    plans = []
    crafting_path = project_root / "packages/crafting/plans.py"
    tree = ast.parse(crafting_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "make_crafting_trainer"
        ):
            continue
        try:
            trainer = ast.literal_eval(node.args[0])
        except (IndexError, TypeError, ValueError):
            continue
        recipes_node = next(
            (keyword.value for keyword in node.keywords if keyword.arg == "recipes"),
            None,
        )
        if not (
            isinstance(recipes_node, ast.Call)
            and isinstance(recipes_node.func, ast.Name)
            and recipes_node.func.id == "servuo_craft_plan"
        ):
            continue
        try:
            plan_skill = ast.literal_eval(recipes_node.args[0])
            selected_items = ast.literal_eval(recipes_node.args[1])
        except (IndexError, TypeError, ValueError) as exc:
            raise ValueError(
                f"{crafting_path}: {trainer} ServUO craft plan must use literal skill and item classes."
            ) from exc
        if plan_skill != trainer:
            raise ValueError(
                f"{crafting_path}: {trainer} plan names {plan_skill!r} as its skill."
            )
        system_name = system_by_trainer.get(trainer)
        system = source_systems.get(system_name)
        if system is None:
            raise ValueError(
                f"No ServUO craft system found for trainer {trainer!r}."
            )

        tool_types_node = next(
            (keyword.value for keyword in node.keywords if keyword.arg == "tool_types"),
            node.args[1] if len(node.args) > 1 else None,
        )
        if (
            isinstance(tool_types_node, ast.Call)
            and isinstance(tool_types_node.func, ast.Name)
            and tool_types_node.func.id == "servuo_craft_tool_types"
        ):
            try:
                tool_types = ast.literal_eval(tool_types_node.args[1])
            except (IndexError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"{crafting_path}: {trainer} tool IDs must be a literal list."
                ) from exc
        else:
            try:
                tool_types = ast.literal_eval(tool_types_node)
            except (TypeError, ValueError):
                tool_types = []

        recipes_by_class = defaultdict(list)
        for recipe in system.get("recipes", []):
            recipes_by_class[recipe.get("item_class")].append(recipe)
        recipes = []
        resource_type_ids = set()
        for selection in selected_items:
            if isinstance(selection, str):
                item_class, label = selection, None
            elif (
                isinstance(selection, (tuple, list))
                and len(selection) == 2
                and all(isinstance(value, str) for value in selection)
            ):
                item_class, label = selection
            else:
                raise ValueError(
                    f"{crafting_path}: invalid {trainer} craft item selection {selection!r}."
                )
            matches = recipes_by_class.get(item_class, [])
            if len(matches) != 1:
                raise ValueError(
                    f"{trainer} source recipe {item_class!r} matched {len(matches)} definitions."
                )
            source_recipe = matches[0]
            output_id = source_recipe.get("output_item_id")
            if not isinstance(output_id, int) or output_id <= 1:
                raise ValueError(
                    f"{trainer} source recipe {item_class!r} has no resolved output graphic."
                )
            source_resources = source_recipe.get("resources", [])
            for resource in source_resources:
                resource_id = resource.get("type_id")
                if not isinstance(resource_id, int) or resource_id <= 1:
                    raise ValueError(
                        f"{trainer} source recipe {item_class!r} has unresolved resource "
                        f"{resource.get('item_class')!r}."
                    )
                resource_type_ids.add(resource_id)
            recipes.append({
                "item_class": item_class,
                "trainer_label": label or item_class,
                "min_skill": source_recipe["min_skill"],
                "max_skill": source_recipe["max_skill"],
                "category_button_id": source_recipe["category_button_id"],
                "recipe_button_id": source_recipe["recipe_button_id"],
                "output_item_id": output_id,
                "resources": source_resources,
                "source": source_recipe["source"],
            })
        plans.append({
            "skill": trainer,
            "source_system": system_name,
            "tool_type_ids": sorted(set(tool_types)),
            "resource_type_ids": sorted(resource_type_ids),
            "recipes": recipes,
        })
    return plans


def _spell_source_records(source_root, expected_names):
    spell_root = source_root / "Scripts/Spells"
    if not spell_root.is_dir():
        raise ValueError(f"ServUO spell sources not found: {spell_root}")

    mana_table = [4, 6, 9, 11, 14, 20, 40, 50]
    magery_path = spell_root / "Base/MagerySpell.cs"
    if magery_path.is_file():
        magery = _mask_comments(magery_path.read_text(encoding="utf-8", errors="replace"))
        table = re.search(r"m_ManaTable\s*=\s*new\s+int\s*\[\s*\]\s*\{([^}]+)\}", magery)
        if table:
            parsed = [_literal(value) for value in table.group(1).split(",")]
            if parsed and all(isinstance(value, int) for value in parsed):
                mana_table = parsed

    records = []
    for path in sorted(spell_root.rglob("*.cs")):
        raw = path.read_text(encoding="utf-8", errors="replace")
        source = _mask_comments(raw)
        for match in _CLASS_PATTERN.finditer(source):
            name = match.group(1)
            base_text = (match.group(2) or "").split(",", 1)[0].strip()
            base_class = base_text.split(".")[-1] if base_text else None
            open_pos = source.find("{", match.start(), match.end())
            try:
                close_pos = _matching(source, open_pos, "{", "}")
            except ValueError:
                continue
            body = source[open_pos + 1 : close_pos]
            calls = list(_iter_calls(body, ("SpellInfo",)))
            for call in calls:
                args = call["args"]
                spell_name = _csharp_string(args[0]) if args else None
                if not spell_name:
                    continue
                reagents = []
                for argument in args[2:]:
                    reagent = re.search(r"\bReagent\.(\w+)", argument)
                    if reagent:
                        reagents.append(reagent.group(1))
                circle = _enum_property(body, "Circle", "SpellCircle")
                required_mana = _numeric_property(body, "RequiredMana")
                if required_mana is None and base_class in (
                    "MagerySpell", "MysticSpell", "MysticTransformationSpell"
                ) and circle in _MAGERY_CIRCLES:
                    index = _MAGERY_CIRCLES.index(circle)
                    if index < len(mana_table):
                        required_mana = mana_table[index]
                records.append({
                    "name": spell_name,
                    "kind": "spell",
                    "class": name,
                    "base_class": base_class,
                    "circle": circle,
                    "required_skill": _numeric_property(body, "RequiredSkill"),
                    "required_mana": required_mana,
                    "required_tithing": _numeric_property(body, "RequiredTithing"),
                    "mantra_cliloc_id": _numeric_property(body, "MantraNumber"),
                    "reagents": list(dict.fromkeys(reagents)),
                    "source": {
                        "file": path.relative_to(source_root).as_posix(),
                        "line": source.count("\n", 0, match.start()) + 1,
                    },
                })
            if not calls:
                normalized_class = re.sub(r"[^a-z0-9]", "", name.casefold())
                for suffix in ("specialmove", "move", "spell"):
                    if normalized_class.endswith(suffix):
                        normalized_class = normalized_class[: -len(suffix)]
                        break
                if normalized_class not in expected_names:
                    continue
                ability = re.search(
                    r"\bAbilityMessage\s*\{.*?new\s+TextDefinition\s*\(\s*(0x[\da-fA-F]+|\d+)",
                    body,
                    re.DOTALL,
                )
                spell_name = expected_names[normalized_class]
                records.append({
                    "name": spell_name,
                    "kind": "special_move",
                    "class": name,
                    "base_class": base_class,
                    "circle": None,
                    "required_skill": _numeric_property(body, "RequiredSkill"),
                    "required_mana": (
                        _numeric_property(body, "RequiredMana")
                        if _numeric_property(body, "RequiredMana") is not None
                        else _numeric_property(body, "BaseMana")
                    ),
                    "required_tithing": None,
                    "mantra_cliloc_id": None,
                    "ability_message_cliloc_id": (
                        int(ability.group(1), 0) if ability else None
                    ),
                    "reagents": [],
                    "source": {
                        "file": path.relative_to(source_root).as_posix(),
                        "line": source.count("\n", 0, match.start()) + 1,
                    },
                })
    return records


def _numeric_values(value):
    if isinstance(value, bool):
        return []
    if isinstance(value, int):
        return [value] if 0 < value <= 0xFFFF else []
    if isinstance(value, (tuple, list, set)):
        return [number for child in value for number in _numeric_values(child)]
    return []


def _trainer_item_references(source_root, project_root, crafting_catalog):
    uses = defaultdict(list)
    app_skill_names = {
        "Blacksmith": "Blacksmithy",
        "Fletching": "Bowcraft/Fletching",
        "Inscribe": "Inscription",
    }

    def add(value, trainer, role):
        for type_id in _numeric_values(value):
            use = {"trainer": trainer, "role": role}
            if use not in uses[type_id]:
                uses[type_id].append(use)

    def literal_tool_types(node):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "servuo_craft_tool_types"
        ):
            node = node.args[1] if len(node.args) > 1 else None
        try:
            return ast.literal_eval(node)
        except (TypeError, ValueError):
            return None

    for path in sorted((project_root / "packages").rglob("*.py")):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assignments = [(tree.body, path.stem)]
        assignments.extend(
            (node.body, node.name)
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
        )
        for statements, trainer in assignments:
            for node in statements:
                if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                    continue
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [target.id for target in targets if isinstance(target, ast.Name)]
                for name in names:
                    if "TYPE" not in name.upper():
                        continue
                    try:
                        value = ast.literal_eval(node.value)
                    except (TypeError, ValueError):
                        continue
                    add(value, trainer, name)
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "make_crafting_trainer"
            ):
                continue
            try:
                trainer = ast.literal_eval(node.args[0])
            except (IndexError, TypeError, ValueError):
                trainer = path.stem
            if len(node.args) > 1:
                add(literal_tool_types(node.args[1]), trainer, "tool_types")
            for keyword in node.keywords:
                if keyword.arg == "tool_types":
                    add(literal_tool_types(keyword.value), trainer, "tool_types")
                    continue
                if keyword.arg != "resource_types":
                    continue
                try:
                    add(ast.literal_eval(keyword.value), trainer, keyword.arg)
                except (TypeError, ValueError):
                    continue

    class_ids = _class_item_ids(source_root)
    craft_systems = crafting_catalog.get("systems", {})
    for system_name, system in craft_systems.items():
        source_skill = system.get("main_skill") or system_name
        trainer = app_skill_names.get(source_skill, source_skill)
        for recipe in system.get("recipes", []):
            output_id = recipe.get("output_item_id")
            if isinstance(output_id, int) and output_id > 0:
                add(output_id, trainer, "craft_output")
            for resource in recipe.get("resources", []):
                resource_class = resource.get("item_class")
                resource_id = class_ids.get(resource_class)
                if isinstance(resource_id, int) and resource_id > 0:
                    add(resource_id, trainer, "craft_resource")

    return uses, class_ids


def _item_class_records(source_root, class_ids):
    records = defaultdict(list)
    class_bases = {}
    candidates = []
    for path in sorted(source_root.rglob("*.cs")):
        if any(part in {".git", "obj", "bin"} for part in path.parts):
            continue
        source = _mask_comments(path.read_text(encoding="utf-8", errors="replace"))
        for match in _CLASS_PATTERN.finditer(source):
            name = match.group(1)
            base_text = (match.group(2) or "").split(",", 1)[0].strip()
            class_bases.setdefault(
                name, base_text.split("<", 1)[0].split(".")[-1] if base_text else None
            )
            if "Scripts" in path.parts:
                candidates.append((path, source, match, name))

    def is_item_class(name, seen=None):
        if name == "Item":
            return True
        seen = set() if seen is None else seen
        if name in seen:
            return False
        seen.add(name)
        base = class_bases.get(name)
        return is_item_class(base, seen) if base else False

    for path, source, match, name in candidates:
        item_ids = []
        item_id = class_ids.get(name)
        if isinstance(item_id, int) and item_id > 1:
            item_ids.append(item_id)
        prefix = source[max(0, match.start() - 300) : match.start()]
        flipable = re.search(r"\bFlipable(?:Attribute)?\s*\(([^)]*)\)", prefix)
        if flipable:
            item_ids.extend(
                int(value, 0)
                for value in re.findall(r"0x[\da-fA-F]+|\b\d+\b", flipable.group(1))
            )
        item_ids = list(dict.fromkeys(value for value in item_ids if value > 1))
        if not item_ids or not is_item_class(name):
            continue
        open_pos = source.find("{", match.start(), match.end())
        try:
            close_pos = _matching(source, open_pos, "{", "}")
        except ValueError:
            continue
        body = source[open_pos + 1 : close_pos]
        label_id = _numeric_property(body, "LabelNumber")
        for item_id in item_ids:
            record = {
                "class": name,
                "type_id": item_id,
                "label_cliloc_id": label_id if isinstance(label_id, int) and label_id > 0 else None,
                "source_file": path.relative_to(source_root).as_posix(),
            }
            if record not in records[item_id]:
                records[item_id].append(record)
    return records


def export_trainer_catalog(source_root, project_root, crafting_path):
    with crafting_path.open("r", encoding="utf-8") as source:
        crafting_catalog = json.load(source)
    source_revision = crafting_catalog.get("source", {}).get("revision")
    source_skills = _skills(source_root)
    trainer_spell_configs = _trainer_spell_configs(project_root)
    expected_spell_names = {
        re.sub(r"[^a-z0-9]", "", row["name"].casefold()): row["name"]
        for row in trainer_spell_configs
    }
    spell_definitions = _spell_source_records(source_root, expected_spell_names)
    definitions_by_name = defaultdict(list)
    for spell in spell_definitions:
        definitions_by_name[re.sub(r"[^a-z0-9]", "", spell["name"].casefold())].append(spell)

    spell_trainers = []
    unmatched_spells = []
    for config in trainer_spell_configs:
        key = re.sub(r"[^a-z0-9]", "", config["name"].casefold())
        matches = definitions_by_name.get(key, [])
        if not matches:
            unmatched_spells.append({"skill": config["skill"], "name": config["name"]})
            continue
        source_record = matches[0]
        required_mana = source_record.get("required_mana")
        if isinstance(required_mana, bool) or not isinstance(required_mana, int):
            unmatched_spells.append({"skill": config["skill"], "name": config["name"]})
            continue
        spell_trainers.append({
            **config,
            "trainer_mana_cost": required_mana,
            "servuo": source_record,
        })
    if unmatched_spells:
        raise ValueError(
            "Trainer spells missing ServUO definitions or mana costs: "
            + ", ".join(f"{row['skill']}: {row['name']}" for row in unmatched_spells)
        )

    item_uses, class_ids = _trainer_item_references(
        source_root, project_root, crafting_catalog
    )
    item_classes = _item_class_records(source_root, class_ids)
    crafting_trainers = _trainer_crafting_plans(project_root, crafting_catalog)
    for trainer in crafting_trainers:
        for type_id in trainer["tool_type_ids"]:
            if not item_classes.get(type_id):
                raise ValueError(
                    f"{trainer['skill']} tool graphic 0x{type_id:04X} has no "
                    "matching ServUO item class."
                )
    trainer_items = []
    for type_id, uses in sorted(item_uses.items()):
        trainer_items.append({
            "type_id": f"0x{type_id:04X}",
            "uses": uses,
            "servuo_classes": item_classes.get(type_id, []),
        })

    cliloc_ids = set(crafting_catalog.get("cliloc_ids", []))
    cliloc_ids.update(record["localization_cliloc_id"] for record in source_skills)
    for trainer_spell in spell_trainers:
        definition = trainer_spell.get("servuo") or {}
        mantra_id = definition.get("mantra_cliloc_id")
        if isinstance(mantra_id, int) and mantra_id > 0:
            cliloc_ids.add(mantra_id)
        ability_message_id = definition.get("ability_message_cliloc_id")
        if isinstance(ability_message_id, int) and ability_message_id > 0:
            cliloc_ids.add(ability_message_id)
    for item in trainer_items:
        for class_record in item["servuo_classes"]:
            label_id = class_record.get("label_cliloc_id")
            if isinstance(label_id, int) and label_id > 0:
                cliloc_ids.add(label_id)

    return {
        "source": {
            "repository": "https://github.com/ServUO/ServUO",
            "revision": source_revision,
            "feature_assumption": crafting_catalog.get("source", {}).get("feature_assumption"),
            "crafting_catalog": crafting_path.name,
        },
        "skills": source_skills,
        "spell_trainers": spell_trainers,
        "crafting_trainers": crafting_trainers,
        "trainer_items": trainer_items,
        "crafting": crafting_catalog,
        "cliloc_ids": sorted(cliloc_ids),
        "unmatched_trainer_spells": unmatched_spells,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="ServUO checkout root")
    parser.add_argument(
        "--crafting-json", type=Path,
        help="Crafting export JSON (defaults to assets/metadata/servuo_crafting.json).",
    )
    parser.add_argument("--output", type=Path, required=True, help="Write the trainer catalog here.")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing output file.")
    args = parser.parse_args(argv)
    project_root = Path(__file__).resolve().parents[1]
    crafting_path = args.crafting_json or project_root / "assets/metadata/servuo_crafting.json"
    if args.output.exists() and not args.force:
        parser.error(f"Output already exists: {args.output}")
    try:
        catalog = export_trainer_catalog(args.source.resolve(), project_root, crafting_path.resolve())
        rendered = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
        print(
            f"Saved {len(catalog['skills'])} skills, "
            f"{len(catalog['spell_trainers'])} trainer spells, "
            f"{len(catalog['crafting_trainers'])} crafting plans with "
            f"{sum(len(plan['recipes']) for plan in catalog['crafting_trainers'])} recipes, "
            f"{len(catalog['trainer_items'])} item types, and "
            f"{len(catalog['cliloc_ids'])} Cliloc IDs to {args.output}"
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Could not export trainer data: {exc}\n")


if __name__ == "__main__":
    main()
