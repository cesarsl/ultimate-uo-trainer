"""Skill-specific crafting plans read by the ServUO exporter."""

from packages.servuo_data import (
    CraftRecipe,
    servuo_craft_plan,
    servuo_craft_resource_types,
    servuo_craft_tool_types,
)

from .imbuing import ItemRotation
from .materials import BOARD_TYPES, FISH_TYPES, LOG_TYPES, RAW_FISH_STEAK_TYPE
from .trainer import make_crafting_trainer

# ServUO board recipes also accept flipped boards and both log graphics.
_WOOD_ALTERNATIVES = (*BOARD_TYPES[1:], *LOG_TYPES)

# Recipe ranges, button IDs, output graphics, and material graphics are loaded
# from the pinned ServUO catalog. The item classes here define the trainer plan.
Alchemy = make_crafting_trainer(
    "Alchemy",
    tool_types=servuo_craft_tool_types("Alchemy", [0x0E9B]),
    resource_types=servuo_craft_resource_types("Alchemy"),
    recipes=servuo_craft_plan(
        "Alchemy",
        (
            ("RefreshPotion", "refresh"),
            ("LesserCurePotion", "Lesser Cure"),
            ("AgilityPotion", "Agility"),
            ("GreaterAgilityPotion", "Greater Agility"),
            ("GreaterHealPotion", "Greater Heal"),
            ("DeadlyPoisonPotion", "Deadly Poison"),
        ),
    ),
)
Blacksmithy = make_crafting_trainer(
    "Blacksmithy",
    tool_types=servuo_craft_tool_types(
        "Blacksmithy", [0x13E3, 0x13E4, 0x0FBB, 0x0FBC, 0x0FB4, 0x0FB5]
    ),
    resource_types=servuo_craft_resource_types("Blacksmithy"),
    recipes=servuo_craft_plan(
        "Blacksmithy",
        (
            ("Buckler", "Buckler"),
            ("Dagger", "Dagger"),
            ("Mace", "Mace"),
            ("Katana", "Katana"),
            ("PlateGorget", "platemail gorget"),
            ("PlateGloves", "platemail gloves"),
            ("GargishTalwar", "Gargish Talwar"),
        ),
    ),
)
BowcraftFletching = make_crafting_trainer(
    "Bowcraft/Fletching",
    tool_types=servuo_craft_tool_types("Bowcraft/Fletching", [0x1022, 0x1023]),
    resource_types=(
        *servuo_craft_resource_types("Bowcraft/Fletching"),
        *_WOOD_ALTERNATIVES,
    ),
    resource_aliases={BOARD_TYPES[0]: _WOOD_ALTERNATIVES},
    convert_logs_to_boards=True,
    recipes=servuo_craft_plan(
        "Bowcraft/Fletching",
        (
            ("Shaft", "Shaft"),
            ("Bow", "Bow"),
            ("Crossbow", "Crossbow"),
            ("HeavyCrossbow", "Heavy Crossbow"),
            ("ElvenCompositeLongbow", "Elven Composite Longbow"),
        ),
    ),
)
Carpentry = make_crafting_trainer(
    "Carpentry",
    tool_types=servuo_craft_tool_types(
        "Carpentry",
        [
            0x1034,
            0x1035,
            0x1032,
            0x1033,
            0x102C,
            0x102D,
            0x1028,
            0x1029,
            0x1030,
            0x1031,
        ],
    ),
    resource_types=(*servuo_craft_resource_types("Carpentry"), *_WOOD_ALTERNATIVES),
    resource_aliases={BOARD_TYPES[0]: _WOOD_ALTERNATIVES},
    convert_logs_to_boards=True,
    recipes=servuo_craft_plan(
        "Carpentry",
        (
            ("BarrelStaves", "Barrel Staves"),
            ("FootStool", "Foot Stool"),
            ("BambooChair", "straw chair"),
            ("MediumCrate", "Medium Crate"),
            ("FancyWoodenChairCushion", "Vesper-style chair"),
            ("LargeCrate", "Large Crate"),
            ("Bokuto", "Bokuto"),
            ("GnarledStaff", "Gnarled Staff"),
            ("PentagramDeed", "pentagram"),
        ),
    ),
)
# World Maps stop checking at 99.5; treasure map decoding is inserted below.
Cartography = make_crafting_trainer(
    "Cartography",
    tool_types=servuo_craft_tool_types("Cartography", [0x0FBF, 0x0FC0]),
    resource_types=servuo_craft_resource_types("Cartography"),
    recipes=servuo_craft_plan(
        "Cartography",
        (
            ("LocalMap", "Local Map"),
            ("CityMap", "City Map"),
            ("SeaChart", "Sea Chart"),
            ("WorldMap", "World Map"),
        ),
    ),
)
Cartography._RECIPES = (
    *Cartography._RECIPES,
    CraftRecipe(99.5, 121.0, 0, 0, "Decode Treasure Map", (), ()),
)
Cooking = make_crafting_trainer(
    "Cooking",
    tool_types=servuo_craft_tool_types("Cooking", [0x097F, 0x103E, 0x1043]),
    resource_types=(*servuo_craft_resource_types("Cooking"), *FISH_TYPES),
    resource_aliases={RAW_FISH_STEAK_TYPE: FISH_TYPES},
    recipes=servuo_craft_plan("Cooking", (("FishSteak", "Fish Steak"),)),
)
_ImbuingBase = make_crafting_trainer(
    "Imbuing",
    [],
    wait_time=3.0,
    make_last_button=10006,
    use_skill_to_open=True,
    resource_types=(0x2DB1, 0x2DB2, 0x0F15, 0x0F25, 0x5746, 0x5749),
    resource_hues={
        0x2DB1: 0,  # Magical Residue
        0x2DB2: 0,  # Enchanted Essence
        0x0F15: 0,  # Citrine
        0x0F25: 0,  # Amber
        0x5746: 0,  # Slith Tongue
        0x5749: 0,  # Reflective Wolf Eye
    },
)


class Imbuing(ItemRotation, _ImbuingBase):
    """Imbuing Skill Trainer Thread."""

    # The below-23.4 legacy property uses Essence and Citrine.
    _RESOURCE_AMOUNTS = ((0x2DB2, 1), (0x0F15, 1))


# Daggers replace missing plates, so the plate rows never block training.
Imbuing._TRAINING_PLAN = (
    (23.4, "Unravel or repeat last imbue"),
    (80.0, "Dagger or Butcher Knife · Hit Dispel"),
    (110.0, "Plate Jingasa +15 resist · Reflect Physical"),
    (120.0, "Plate Jingasa +15/+15 resists · Reflect Physical"),
)
Imbuing._TRAINING_PLAN_KIND = "imbuing_tiers"
Inscription = make_crafting_trainer(
    "Inscription",
    tool_types=servuo_craft_tool_types("Inscription", [0x0FBF, 0x0FC0]),
    resource_types=servuo_craft_resource_types("Inscription"),
    recipes=servuo_craft_plan(
        "Inscription",
        (
            ("ClumsyScroll", "Clumsy"),
            ("RecallScroll", "Recall"),
            ("MarkScroll", "Mark"),
            ("FlamestrikeScroll", "Flamestrike"),
            ("ResurrectionScroll", "Resurrection"),
        ),
    ),
    wait_time=3.0,
)
Tailoring = make_crafting_trainer(
    "Tailoring",
    tool_types=servuo_craft_tool_types("Tailoring", [0x0F9D]),
    resource_types=(*servuo_craft_resource_types("Tailoring"), 0x1767, 0x1079, 0x1078),
    resource_aliases={
        0x1766: (0x1767,),  # Cloth or uncut cloth
        0x1081: (0x1079, 0x1078),  # Leather or either orientation of hides
    },
    recipes=servuo_craft_plan(
        "Tailoring",
        (
            ("SkullCap", "Skullcap"),
            ("FancyShirt", "Fancy Shirt"),
            ("FancyDress", "Fancy Dress"),
            ("LeatherGorget", "Leather Gorget"),
            ("StuddedGorget", "Studded Gorget"),
            ("GargishClothChestArmor", "gargish cloth chest"),
        ),
    ),
)
Tinkering = make_crafting_trainer(
    "Tinkering",
    tool_types=servuo_craft_tool_types("Tinkering", [0x1EB8, 0x1EB9, 0x1EBC]),
    resource_types=servuo_craft_resource_types("Tinkering"),
    recipes=servuo_craft_plan(
        "Tinkering",
        (
            ("BarrelHoops", "Barrel Hoops"),
            ("Scissors", "Scissors"),
            ("ScribesPen", "Scribe's Pen"),
            ("Lockpick", "Lockpick"),
            ("Spyglass", "Spyglass"),
            ("WindChimes", "Wind Chimes"),
        ),
    ),
)
