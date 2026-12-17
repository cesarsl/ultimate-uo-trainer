"""Export ServUO craft definitions and their referenced Cliloc IDs as JSON."""

import argparse
import ast
import json
import re
import subprocess
from pathlib import Path


_INSCRIPTION_CIRCLES = {
    0: (-25.0, 25.0, 1111691),
    1: (-10.8, 39.2, 1111691),
    2: (3.5, 53.5, 1111692),
    3: (17.8, 67.8, 1111692),
    4: (32.1, 82.1, 1111693),
    5: (46.4, 96.4, 1111693),
    6: (60.7, 110.7, 1111694),
    7: (75.0, 125.0, 1111694),
}
_INSCRIPTION_REGENTS = (
    "BlackPearl", "Bloodmoss", "Garlic", "Ginseng", "MandrakeRoot",
    "Nightshade", "SulfurousAsh", "SpidersSilk", "BatWing", "GraveDust",
    "DaemonBlood", "NoxCrystal", "PigIron", "Bone", "DragonBlood",
    "FertileDirt", "DaemonBone",
)


def _mask_comments(source):
    """Replace comments with spaces while preserving strings and line numbers."""
    chars = list(source)
    i = 0
    state = "code"
    verbatim = False
    while i < len(source):
        char = source[i]
        following = source[i + 1] if i + 1 < len(source) else ""
        if state == "code":
            if char == '"':
                state = "string"
                verbatim = i > 0 and source[i - 1] == "@"
            elif char == "'":
                state = "char"
            elif char == "#" and not source[source.rfind("\n", 0, i) + 1 : i].strip():
                line_end = source.find("\n", i)
                line_end = len(source) if line_end < 0 else line_end
                for position in range(i, line_end):
                    chars[position] = " "
                i = line_end - 1
            elif char == "/" and following == "/":
                chars[i] = chars[i + 1] = " "
                i += 1
                state = "line_comment"
            elif char == "/" and following == "*":
                chars[i] = chars[i + 1] = " "
                i += 1
                state = "block_comment"
        elif state in ("string", "char"):
            if char == "\\" and not verbatim:
                i += 1
            elif state == "string" and char == '"':
                if verbatim and following == '"':
                    i += 1
                else:
                    state = "code"
            elif state == "char" and char == "'":
                state = "code"
        elif state == "line_comment":
            if char == "\n":
                state = "code"
            else:
                chars[i] = " "
        elif state == "block_comment":
            if char == "*" and following == "/":
                chars[i] = chars[i + 1] = " "
                i += 1
                state = "code"
            elif char != "\n":
                chars[i] = " "
        i += 1
    return "".join(chars)


def _matching(source, start, opening, closing):
    """Return the matching delimiter position, respecting quoted strings."""
    depth = 0
    state = "code"
    verbatim = False
    i = start
    while i < len(source):
        char = source[i]
        if state == "code":
            if char == '"':
                state = "string"
                verbatim = i > 0 and source[i - 1] == "@"
            elif char == "'":
                state = "char"
            elif char == opening:
                depth += 1
            elif char == closing:
                depth -= 1
                if depth == 0:
                    return i
        elif state in ("string", "char"):
            if char == "\\" and not verbatim:
                i += 1
            elif state == "string" and char == '"':
                if verbatim and i + 1 < len(source) and source[i + 1] == '"':
                    i += 1
                else:
                    state = "code"
            elif state == "char" and char == "'":
                state = "code"
        i += 1
    raise ValueError(f"Unclosed {opening!r} in ServUO source.")


def _split_arguments(source):
    """Split a C# argument list on commas at the outermost level."""
    args = []
    start = 0
    stack = []
    state = "code"
    i = 0
    pairs = {")": "(", "]": "[", "}": "{"}
    while i < len(source):
        char = source[i]
        if state == "code":
            if char == '"':
                state = "string"
            elif char == "'":
                state = "char"
            elif char in "([{" :
                stack.append(char)
            elif char in ")]}" and stack and stack[-1] == pairs[char]:
                stack.pop()
            elif char == "," and not stack:
                args.append(source[start:i].strip())
                start = i + 1
        elif state in ("string", "char"):
            if char == "\\":
                i += 1
            elif state == "string" and char == '"':
                state = "code"
            elif state == "char" and char == "'":
                state = "code"
        i += 1
    tail = source[start:].strip()
    if tail:
        args.append(tail)
    return args


def _iter_calls(source, names):
    """Yield named C# calls with arguments, position, line, and assignment."""
    pattern = re.compile(r"\b(?:this\s*\.\s*)?(" + "|".join(names) + r")\s*\(")
    for match in pattern.finditer(source):
        open_pos = source.find("(", match.start(), match.end())
        close_pos = _matching(source, open_pos, "(", ")")
        previous = max(
            source.rfind(";", 0, match.start()),
            source.rfind("{", 0, match.start()),
            source.rfind("}", 0, match.start()),
        )
        prefix = source[previous + 1 : match.start()].strip()
        yield {
            "name": match.group(1),
            "args": _split_arguments(source[open_pos + 1 : close_pos]),
            "start": match.start(),
            "end": close_pos + 1,
            "line": source.count("\n", 0, match.start()) + 1,
            "assigned_to_index": bool(re.search(r"\bindex\s*=\s*$", prefix)),
        }


def _if_blocks(source):
    blocks = []
    for match in re.finditer(r"\bif\s*\(", source):
        open_pos = source.find("(", match.start(), match.end())
        close_pos = _matching(source, open_pos, "(", ")")
        body_start = close_pos + 1
        while body_start < len(source) and source[body_start].isspace():
            body_start += 1
        if body_start >= len(source) or source[body_start] != "{":
            continue
        body_end = _matching(source, body_start, "{", "}")
        blocks.append(
            {
                "start": body_start,
                "end": body_end,
                "condition": source[open_pos + 1 : close_pos].strip(),
            }
        )
    return blocks


def _active_conditions(blocks, position, disabled_features):
    active = []
    for block in blocks:
        if block["start"] <= position <= block["end"]:
            condition = block["condition"]
            if not _condition_enabled(condition, disabled_features):
                return None
            active.append(condition)
    return active


def _condition_enabled(condition, disabled_features):
    expression = re.sub(
        r"\bCore\.(\w+)",
        lambda match: "False" if match.group(1).upper() in disabled_features else "True",
        condition,
    )
    expression = re.sub(r"\btrue\b", "True", expression, flags=re.IGNORECASE)
    expression = re.sub(r"\bfalse\b", "False", expression, flags=re.IGNORECASE)
    expression = expression.replace("&&", " and ").replace("||", " or ")
    expression = re.sub(r"!(?!=)", " not ", expression)
    try:
        node = ast.parse(expression.strip(), mode="eval").body
    except SyntaxError:
        return True

    def evaluate(part):
        if isinstance(part, ast.Constant) and isinstance(part.value, bool):
            return part.value
        if isinstance(part, ast.BoolOp):
            values = [evaluate(value) for value in part.values]
            return all(values) if isinstance(part.op, ast.And) else any(values)
        if isinstance(part, ast.UnaryOp) and isinstance(part.op, ast.Not):
            return not evaluate(part.operand)
        raise ValueError("unsupported ServUO feature expression")

    try:
        return evaluate(node)
    except ValueError:
        return True


def _literal(value):
    value = value.strip()
    if value.lower().startswith("0x"):
        value = re.sub(r"[uUlL]+$", "", value)
    else:
        value = re.sub(r"[fFdDmMuUlL]+$", "", value)
    try:
        return int(value, 0)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return None


def _text_definition(value):
    value = value.strip()
    number = _literal(value)
    if isinstance(number, int):
        return {"cliloc_id": number, "text": None, "source": value}
    if value.startswith('"') and value.endswith('"'):
        return {"cliloc_id": None, "text": value[1:-1], "source": value}
    return {"cliloc_id": None, "text": None, "source": value}


def _typeof(value):
    match = re.search(r"typeof\s*\(\s*([\w.]+)\s*\)", value)
    return match.group(1).split(".")[-1] if match else None


def _parse_resource(type_arg, name_arg, amount_arg, message_arg=None):
    name = _text_definition(name_arg)
    message = _text_definition(message_arg) if message_arg is not None else None
    return {
        "item_class": _typeof(type_arg),
        "name_cliloc_id": name["cliloc_id"],
        "name_text": name["text"],
        "amount": _literal(amount_arg),
        "failure_cliloc_id": message["cliloc_id"] if message else None,
        "source": {
            "name": name["source"],
            "amount": amount_arg,
            "failure": message["source"] if message else None,
        },
    }


def _parse_add_craft(args, main_skill):
    if len(args) < 8:
        return None
    item_class = _typeof(args[0])
    group = _text_definition(args[1])
    name = _text_definition(args[2])
    if not item_class:
        return None

    if args[3].strip().startswith("SkillName."):
        skill = args[3].strip().split(".")[-1]
        min_index, resource_index = 4, 6
    else:
        skill = main_skill
        min_index, resource_index = 3, 5

    if len(args) <= resource_index + 2:
        return None
    message_arg = args[resource_index + 3] if len(args) > resource_index + 3 else None
    resource = _parse_resource(
        args[resource_index],
        args[resource_index + 1],
        args[resource_index + 2],
        message_arg,
    )
    return {
        "item_class": item_class,
        "category_cliloc_id": group["cliloc_id"],
        "category_text": group["text"],
        "name_cliloc_id": name["cliloc_id"],
        "name_text": name["text"],
        "min_skill": _literal(args[min_index]),
        "max_skill": _literal(args[min_index + 1]),
        "skills": [{
            "skill": skill,
            "min_skill": _literal(args[min_index]),
            "max_skill": _literal(args[min_index + 1]),
        }],
        "resources": [resource],
        "recipe_cliloc_ids": sorted({
            value for value in (group["cliloc_id"], name["cliloc_id"])
            if isinstance(value, int) and value > 0
        }),
    }


def _main_skill(source):
    match = re.search(
        r"override\s+SkillName\s+MainSkill\s*\{.*?return\s+SkillName\.(\w+)",
        source,
        re.DOTALL,
    )
    return match.group(1) if match else None


def _latest_integer_assignment(source, name, position):
    matches = list(re.finditer(
        rf"\b{re.escape(name)}\s*=\s*(-?\d+)\s*;", source[:position]
    ))
    return int(matches[-1].group(1)) if matches else None


def _parse_inscription_spell(args, circle, recipe_index, main_skill):
    if not args:
        return None
    item_type = re.fullmatch(r"typeof\s*\(\s*(\w+)\s*\)", args[0].strip())
    if not item_type or circle not in _INSCRIPTION_CIRCLES:
        return None

    min_skill, max_skill, category_id = _INSCRIPTION_CIRCLES[circle]
    resources = []
    recipe_cliloc_ids = {category_id, 1044381 + recipe_index}
    for argument in args[1:]:
        reg_match = re.search(r"\bReg\.(\w+)", argument)
        if not reg_match:
            continue
        reg = reg_match.group(1)
        try:
            reg_index = _INSCRIPTION_REGENTS.index(reg)
        except ValueError:
            continue
        name_id = 1044353 + reg_index
        failure_id = 1044361 + reg_index
        resources.append({
            "item_class": reg,
            "name_cliloc_id": name_id,
            "amount": 1,
            "failure_cliloc_id": failure_id,
            "source": {
                "name": str(name_id),
                "amount": "1",
                "failure": str(failure_id),
            },
        })
        recipe_cliloc_ids.update((name_id, failure_id))

    resources.append({
        "item_class": "BlankScroll",
        "name_cliloc_id": 1044377,
        "amount": 1,
        "failure_cliloc_id": 1044378,
        "source": {"name": "1044377", "amount": "1", "failure": "1044378"},
    })
    recipe_cliloc_ids.update((1044377, 1044378))
    return {
        "item_class": item_type.group(1),
        "category_cliloc_id": category_id,
        "category_text": None,
        "name_cliloc_id": 1044381 + recipe_index,
        "name_text": None,
        "min_skill": min_skill,
        "max_skill": max_skill,
        "skills": [{
            "skill": main_skill,
            "min_skill": min_skill,
            "max_skill": max_skill,
        }],
        "resources": resources,
        "recipe_cliloc_ids": sorted(recipe_cliloc_ids),
        "additional_skills": [],
        "exceptional_allowed": False,
    }


def _parse_definition_file(path, source_root, disabled_features):
    raw = path.read_text(encoding="utf-8")
    source = _mask_comments(raw)
    main_skill = _main_skill(source)
    blocks = _if_blocks(source)
    events = sorted(
        _iter_calls(
            source,
            ("AddCraft", "AddRes", "AddSkill", "ForceNonExceptional", "AddSpell"),
        ),
        key=lambda event: event["start"],
    )
    recipes = []
    last_assigned = None
    inscription_spell_index = 0

    for event in events:
        conditions = _active_conditions(blocks, event["start"], disabled_features)
        if conditions is None:
            continue
        args = event["args"]
        if event["name"] == "AddCraft":
            recipe = _parse_add_craft(args, main_skill)
            if recipe is None:
                continue
            recipe.update({
                "source": {
                    "file": path.relative_to(source_root).as_posix(),
                    "line": event["line"],
                },
                "conditions": conditions,
                "category_button_id": None,
                "recipe_button_id": None,
                "output_item_id": None,
                "additional_skills": [],
                "exceptional_allowed": True,
            })
            recipes.append(recipe)
            if event["assigned_to_index"]:
                last_assigned = recipe
        elif event["name"] == "AddSpell":
            recipe = _parse_inscription_spell(
                args,
                _latest_integer_assignment(source, "m_Circle", event["start"]),
                inscription_spell_index,
                main_skill,
            )
            if recipe is not None:
                recipe.update({
                    "source": {
                        "file": path.relative_to(source_root).as_posix(),
                        "line": event["line"],
                    },
                    "conditions": conditions,
                    "category_button_id": None,
                    "recipe_button_id": None,
                    "output_item_id": None,
                })
                recipes.append(recipe)
                inscription_spell_index += 1
        elif last_assigned is not None and args and args[0].strip() == "index":
            if event["name"] == "AddRes" and len(args) >= 4:
                resource = _parse_resource(
                    args[1], args[2], args[3], args[4] if len(args) > 4 else None
                )
                last_assigned["resources"].append(resource)
            elif event["name"] == "AddSkill" and len(args) >= 4:
                last_assigned["additional_skills"].append({
                    "skill": args[1].strip().split(".")[-1],
                    "min_skill": _literal(args[2]),
                    "max_skill": _literal(args[3]),
                })
            elif event["name"] == "ForceNonExceptional":
                last_assigned["exceptional_allowed"] = False

    return {"main_skill": main_skill, "recipes": recipes}


def _class_item_ids(source_root):
    """Resolve default item graphics by following constructor delegation."""
    item_ids = {}
    bases = {}
    constructors = {}
    class_pattern = re.compile(
        r"\bclass\s+(\w+)\s*(?:<[^>]+>)?\s*(?::\s*([^\{\n]+))?\s*\{"
    )
    for path in source_root.rglob("*.cs"):
        if any(part in {".git", "obj", "bin"} for part in path.parts):
            continue
        raw = path.read_text(encoding="utf-8", errors="replace")
        source = _mask_comments(raw)
        for match in class_pattern.finditer(source):
            name = match.group(1)
            base_text = (match.group(2) or "").split(",", 1)[0].strip()
            bases.setdefault(name, base_text.split(".")[-1] if base_text else None)
            prefix = source[max(0, match.start() - 300) : match.start()]
            attribute = re.search(r"CraftItemID\s*\(\s*(0x[\da-fA-F]+|\d+)\s*\)", prefix)
            if attribute:
                item_ids.setdefault(name, int(attribute.group(1), 0))

            class_open = source.find("{", match.start(), match.end())
            try:
                class_close = _matching(source, class_open, "{", "}")
            except ValueError as exc:
                line = source.count("\n", 0, match.start()) + 1
                raise ValueError(f"{path}:{line}: {exc}") from exc
            body = source[class_open + 1 : class_close]
            class_constructors = []
            constructor_pattern = re.compile(
                rf"\b(?:public|protected|internal)\s+{re.escape(name)}\s*"
                r"\(([^)]*)\)\s*(?::\s*(base|this)\s*\(([^)]*)\))?\s*\{"
            )
            for ctor in constructor_pattern.finditer(body):
                ctor_open = body.find("{", ctor.start(), ctor.end())
                try:
                    ctor_close = _matching(body, ctor_open, "{", "}")
                except ValueError:
                    continue
                params = []
                for param in _split_arguments(ctor.group(1)):
                    declaration, separator, default = param.partition("=")
                    param_name = re.search(r"([A-Za-z_]\w*)\s*$", declaration.strip())
                    if param_name:
                        params.append({
                            "name": param_name.group(1),
                            "default": default.strip() if separator else None,
                        })
                class_constructors.append({
                    "params": params,
                    "initializer": ctor.group(2),
                    "arguments": _split_arguments(ctor.group(3) or ""),
                    "body": body[ctor_open + 1 : ctor_close],
                })
            constructors.setdefault(name, class_constructors)

    craft_item = source_root / "Scripts/Services/Craft/Core/CraftItem.cs"
    if craft_item.exists():
        source = _mask_comments(craft_item.read_text(encoding="utf-8"))
        for block in _if_blocks(source):
            condition = block["condition"]
            if "typeof(" not in condition:
                continue
            body = source[block["start"] : block["end"]]
            value = re.search(r"\bitemId\s*=\s*(0x[\da-fA-F]+|\d+)", body)
            if not value:
                continue
            item_id = int(value.group(1), 0)
            for name in re.findall(r"type\s*==\s*typeof\s*\(\s*(\w+)\s*\)", condition):
                item_ids[name] = item_id

    def evaluate(value, variables):
        if isinstance(value, (int, float)):
            return value
        if value is None:
            return None
        value = value.strip()
        if value in variables:
            return variables[value]
        literal = _literal(value)
        if literal is not None:
            return literal
        conditional = re.fullmatch(
            r"Core\.\w+\s*\?\s*([^:]+)\s*:\s*(.+)", value
        )
        if conditional:
            return evaluate(conditional.group(1), variables)
        # Preserve enums and other nonnumeric constructor arguments while they
        # pass through base constructors; the eventual itemID argument may still
        # be statically known.
        return value

    def bind_arguments(ctor, args, caller_variables):
        params = ctor["params"]
        required = sum(param["default"] is None for param in params)
        if not required <= len(args) <= len(params):
            return None
        variables = {}
        for index, param in enumerate(params):
            if index < len(args):
                variables[param["name"]] = evaluate(args[index], caller_variables)
            elif param["default"] is not None:
                variables[param["name"]] = evaluate(param["default"], variables)
            else:
                return None
        return variables

    def resolve_constructor(class_name, args=(), seen=None):
        seen = set() if seen is None else seen
        key = (class_name, tuple(args))
        if key in seen:
            return None
        seen.add(key)
        candidates = constructors.get(class_name, [])
        for ctor in candidates:
            variables = bind_arguments(ctor, args, {})
            if variables is None:
                continue
            assignment = re.search(
                r"\b(?:m_ItemID|ItemID)\s*=\s*([^;]+);", ctor["body"]
            )
            if assignment:
                item_id = evaluate(assignment.group(1), variables)
                if isinstance(item_id, int) and item_id > 0:
                    return item_id
            initializer = ctor["initializer"]
            if initializer:
                initializer_args = [
                    evaluate(argument, variables)
                    for argument in ctor["arguments"]
                ]
                if any(argument is None for argument in initializer_args):
                    continue
                if initializer == "this":
                    item_id = resolve_constructor(class_name, initializer_args, seen)
                else:
                    base = bases.get(class_name)
                    item_id = resolve_constructor(base, initializer_args, seen) if base else None
                if isinstance(item_id, int) and item_id > 0:
                    return item_id
            elif class_name != "Item":
                base = bases.get(class_name)
                if base:
                    item_id = resolve_constructor(base, (), seen)
                    if isinstance(item_id, int) and item_id > 0:
                        return item_id
        return None

    def resolve(name):
        if name in item_ids:
            value = item_ids[name]
        else:
            value = resolve_constructor(name)
        # Item art 0x0001 is a generic placeholder in these craft definitions,
        # not a usable output graphic for trainer inventory tracking.
        return value if isinstance(value, int) and value > 1 else None

    resolved = {name: resolve(name) for name in bases.keys() | item_ids.keys()}
    return resolved


def _add_button_ids(recipes):
    group_order = []
    group_key_for = {}
    item_indexes = {}
    for recipe in recipes:
        group_id = recipe["category_cliloc_id"]
        group_text = recipe["category_text"]
        group_key = ("id", group_id) if group_id is not None else ("text", group_text)
        if group_key not in group_key_for:
            group_key_for[group_key] = len(group_order)
            group_order.append(group_key)
        group_index = group_key_for[group_key]
        item_index = item_indexes.get(group_key, 0)
        recipe["category_index"] = group_index
        recipe["recipe_index"] = item_index
        recipe["category_button_id"] = 1 + (group_index * 7)
        recipe["recipe_button_id"] = 2 + (item_index * 7)
        item_indexes[group_key] = item_index + 1
    return [
        {"index": index, "button_id": 1 + (index * 7), "cliloc_id": key[1] if key[0] == "id" else None, "text": key[1] if key[0] == "text" else None}
        for index, key in enumerate(group_order)
    ]


def export_catalog(source_root, disabled_features=()):
    craft_root = source_root / "Scripts/Services/Craft"
    if not craft_root.is_dir():
        raise ValueError(f"No ServUO craft definitions found under {craft_root}.")
    try:
        commit = subprocess.run(
            ["git", "-C", str(source_root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None

    item_ids = _class_item_ids(source_root)
    systems = {}
    all_recipes = []
    for path in sorted(craft_root.glob("Def*.cs")):
        parsed = _parse_definition_file(path, source_root, set(disabled_features))
        recipes = parsed["recipes"]
        for recipe in recipes:
            recipe["output_item_id"] = item_ids.get(recipe["item_class"])
            for resource in recipe["resources"]:
                resource["type_id"] = item_ids.get(resource["item_class"])
            recipe["recipe_cliloc_ids"] = sorted(set(
                recipe["recipe_cliloc_ids"]
                + [
                    resource[key]
                    for resource in recipe["resources"]
                    for key in ("name_cliloc_id", "failure_cliloc_id")
                    if isinstance(resource.get(key), int) and resource[key] > 0
                ]
            ))
        categories = _add_button_ids(recipes)
        systems[path.stem] = {
            "main_skill": parsed["main_skill"],
            "source_file": path.relative_to(source_root).as_posix(),
            "categories": categories,
            "recipes": recipes,
        }
        all_recipes.extend(recipes)

    cliloc_ids = sorted({
        cliloc_id
        for recipe in all_recipes
        for cliloc_id in recipe["recipe_cliloc_ids"]
    })
    unresolved = sorted({
        recipe["item_class"]
        for recipe in all_recipes
        if recipe["output_item_id"] is None
    })
    unresolved_resources = sorted({
        resource.get("item_class") or "<unknown>"
        for recipe in all_recipes
        for resource in recipe["resources"]
        if resource.get("type_id") is None
    })
    return {
        "source": {
            "repository": "https://github.com/ServUO/ServUO",
            "revision": commit,
            "definitions_path": "Scripts/Services/Craft",
            "feature_assumption": "all Core.* feature flags enabled except disabled_features",
            "disabled_features": sorted(disabled_features),
        },
        "systems": systems,
        "cliloc_ids": cliloc_ids,
        "unresolved_item_classes": unresolved,
        "unresolved_resource_classes": unresolved_resources,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="ServUO checkout root")
    parser.add_argument("--output", type=Path, help="Write JSON to a new file instead of stdout")
    parser.add_argument(
        "--force", action="store_true",
        help="Overwrite the output file if it already exists.",
    )
    parser.add_argument(
        "--disable-feature", action="append", default=[], metavar="NAME",
        help="Treat a Core feature flag as disabled, e.g. --disable-feature ML.",
    )
    args = parser.parse_args(argv)
    disabled_features = {name.upper() for name in args.disable_feature}
    try:
        catalog = export_catalog(args.source.resolve(), disabled_features)
        rendered = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            if args.output.exists() and not args.force:
                parser.error(f"Output already exists: {args.output}")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
            print(f"Saved {sum(len(system['recipes']) for system in catalog['systems'].values())} recipes to {args.output}")
        else:
            print(rendered, end="")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not export ServUO crafting data: {exc}\n")


if __name__ == "__main__":
    main()
