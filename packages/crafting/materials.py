"""Graphic IDs, unit weights and carrying limits for crafting."""

LOG_CUTTER_TYPES = (0x0F43, 0x0F44, 0x0F49, 0x0F4B, 0x13FA, 0x1443)
LOG_TYPES = (0x1BDD, 0x1BE0)
BOARD_TYPES = (0x1BD7, 0x1BDA)
INGOT_TYPE = 0x1BF2
RESOURCE_WEIGHT_PER_UNIT = {
    0x097A: 0.1,  # Raw fish steak
    0x0EF3: 1.0,  # Blank scroll
    0x0F0E: 1.0,  # Bottle
    0x0F7A: 0.1,  # Reagents
    0x0F7B: 0.1,
    0x0F84: 0.1,
    0x0F85: 0.1,
    0x0F86: 0.1,
    0x0F88: 0.1,
    0x0F8C: 0.1,
    0x0F8D: 0.1,
    0x1059: 2.0,  # Sextant parts
    0x1081: 1.0,  # Leather
    0x14EC: 1.0,  # Blank map
    0x1766: 0.1,  # Cloth
    LOG_TYPES[0]: 2.0,  # Log
    LOG_TYPES[1]: 2.0,  # Log
    BOARD_TYPES[0]: 0.1,  # Board
    BOARD_TYPES[1]: 0.1,  # Board
    INGOT_TYPE: 0.1,
    0x4B80: 1.0,  # Workable glass
}
DEFAULT_RESOURCE_WEIGHT = 2.0

# Material units and backpack slots are independent limits.
RESOURCE_REFILL_LIMIT = 100
RESOURCE_REFILL_TARGET_RATIO = 0.60
SINGLE_CRAFT_LIMIT_RATIO = 0.75
WEIGHT_LIMIT_RATIO = 0.8
BACKPACK_ITEM_LIMIT = 100


def unit_weight(graphic: int) -> float:
    """Return the estimated carrying weight of one material unit."""
    return RESOURCE_WEIGHT_PER_UNIT.get(graphic, DEFAULT_RESOURCE_WEIGHT)
