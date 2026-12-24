"""Graphic IDs, unit weights and carrying limits for crafting."""

# Both graphics of each axe, in order of preference. War axes cannot chop.
LOG_CUTTER_TYPES = (
    0x0F43, 0x0F44,  # Hatchet
    0x0F49, 0x0F4A,  # Axe
    0x0F4B, 0x0F4C,  # Double axe
    0x13FA, 0x13FB,  # Large battle axe
    0x1443, 0x1442,  # Two-handed axe
    0x0F45, 0x0F46,  # Executioner's axe
    0x0F47, 0x0F48,  # Battle axe
    0x2D28, 0x2D34,  # Ornate axe
)
LOG_TYPES = (0x1BDD, 0x1BE0)
BOARD_TYPES = (0x1BD7, 0x1BDA)
INGOT_TYPE = 0x1BF2
RAW_FISH_STEAK_TYPE = 0x097A
LEATHER_TYPE = 0x1081
HIDE_TYPES = (0x1079, 0x1078)
CLOTH_TYPES = (0x1766, 0x1767)
# Turned art of the same ServUO classes. Refills do not move these, but the
# check before a craft counts them because the server consumes them.
FLIPPED_MATERIAL_TYPES = {0x1766: 0x1768, 0x1767: 0x1765, LEATHER_TYPE: 0x1082}
# ServUO consumes these by class, and coloured variants are separate classes
# sharing the graphic, so ordinary recipes accept only the uncoloured stack.
# Cloth is a single class in every hue and therefore is not listed.
FISH_TYPES = (0x09CC, 0x09CD, 0x09CE, 0x09CF)
PLAIN_MATERIAL_HUES = dict.fromkeys(
    (
        INGOT_TYPE,
        *BOARD_TYPES,
        *LOG_TYPES,
        LEATHER_TYPE,
        *HIDE_TYPES,
        *FISH_TYPES,
    ),
    0,
)
FISH_CUTTER_TYPES = (
    0x0F51, 0x0F52,  # Dagger
    0x0EC2, 0x0EC3,  # Cleaver
    0x0EC4, 0x0EC5,  # Skinning knife
    0x13F6, 0x13F7,  # Butcher knife
)
SCROLL_SUPPLIES = {
    0x0F7A: (1044361, "black pearl"),
    0x0F7B: (1044362, "blood moss"),
    0x0F84: (1044363, "garlic"),
    0x0F85: (1044364, "ginseng"),
    0x0F86: (1044365, "mandrake root"),
    0x0F88: (1044366, "nightshade"),
    0x0F8C: (1044367, "sulfurous ash"),
    0x0F8D: (1044368, "spiders' silk"),
    0x0EF3: (1044378, "blank scrolls"),
}
# Skills that use every listed ingredient, so refills must stay balanced.
INGREDIENT_NAMES = {
    INGOT_TYPE: "ingots",
    BOARD_TYPES[0]: "boards or logs",
    LOG_TYPES[0]: "logs",
    LEATHER_TYPE: "leather or hides",
    CLOTH_TYPES[0]: "cloth",
    0x0F0E: "empty bottles",
    0x2DB1: "magical residue",
    0x2DB2: "enchanted essence",
    0x0F15: "citrines",
    0x0F25: "amber",
    0x5746: "slith tongues",
    0x5749: "reflective wolf eyes",
    **{graphic: name for graphic, (_, name) in SCROLL_SUPPLIES.items()},
}
RESOURCE_WEIGHT_PER_UNIT = {
    RAW_FISH_STEAK_TYPE: 0.1,  # Raw fish steak
    **{graphic: 1.0 for graphic in FISH_TYPES},
    0x0EF3: 1.0,  # Blank scroll
    0x0F0E: 1.0,  # Bottle
    0x0F15: 0.1,  # Citrine
    0x0F25: 0.1,  # Amber
    0x0F7A: 0.1,  # Reagents
    0x0F7B: 0.1,
    0x0F84: 0.1,
    0x0F85: 0.1,
    0x0F86: 0.1,
    0x0F88: 0.1,
    0x0F8C: 0.1,
    0x0F8D: 0.1,
    0x1059: 2.0,  # Sextant parts
    0x1078: 5.0,  # Flipped hides
    0x1079: 5.0,  # Hides
    0x1081: 1.0,  # Leather
    0x14EC: 1.0,  # Blank map
    0x1766: 0.1,  # Cloth
    0x1767: 0.1,  # Uncut cloth
    LOG_TYPES[0]: 2.0,  # Log
    LOG_TYPES[1]: 2.0,  # Log
    BOARD_TYPES[0]: 0.1,  # Board
    BOARD_TYPES[1]: 0.1,  # Board
    INGOT_TYPE: 0.1,
    0x4B80: 1.0,  # Workable glass
    0x2DB1: 1.0,  # Magical residue
    0x5746: 1.0,  # Slith tongue
    0x5749: 1.0,  # Reflective wolf eye
}
DEFAULT_RESOURCE_WEIGHT = 2.0

# Material units and backpack slots are independent limits.
RESOURCE_REFILL_LIMIT = 100
RESOURCE_REFILL_TARGET_RATIO = 0.60
REFILL_LIMIT_RATIO = 0.75
WEIGHT_LIMIT_RATIO = 0.8
BACKPACK_ITEM_LIMIT = 100


def unit_weight(graphic: int) -> float:
    """Return the estimated carrying weight of one material unit."""
    return RESOURCE_WEIGHT_PER_UNIT.get(graphic, DEFAULT_RESOURCE_WEIGHT)
