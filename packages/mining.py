"""Mining trainer: walk between rock tiles, dig ore and smelt it at a forge."""

from __future__ import annotations

from time import monotonic
from typing import ClassVar, NamedTuple

from stealth import (
    CancelTarget,
    GetLandTilesArray,
    GetStaticTilesArray,
    GetX,
    GetY,
    GetZ,
    Ground,
    SetFindDistance,
    TargetToObject,
    TargetToTile,
    UseObject,
)

from logger import log_event, logger
from packages.client import character, inventory, movement
from packages.crafting.materials import INGOT_TYPE
from packages.gathering import WalkingGatherer, tiles

# Outcomes in priority order, with cliloc IDs and English fallbacks.
_OUTCOMES = (
    ("full", ((1010481, "the ore you mined is lost"),)),
    ("broke", ((1044038, "you have worn out your tool"),)),
    (
        "empty",
        (
            (503040, "there is no metal here to mine"),
            (503042, "someone has gotten to the metal before you"),
        ),
    ),
    ("mounted", ((501864, "while riding"),)),
    ("polymorphed", ((501865, "while polymorphed"),)),
    ("too_far", ((500446, "that is too far away"),)),
    (
        "cannot",
        (
            (501862, "you can't mine there"),
            (501863, "you can't mine that"),
            (500237, "target can not be seen"),
            (500237, "target cannot be seen"),
        ),
    ),
    (
        "success",
        tuple(
            (cliloc, "put it in your backpack") for cliloc in range(1007072, 1007081)
        ),
    ),
    (
        "fail",
        (
            (503043, "fail to find any useable ore"),
            (503041, "you have moved too far away"),
        ),
    ),
)
_SMALL_ORE = 0x19B7  # Two of these make one ingot.
_ORE_TYPES = (0x19B9, 0x19B8, 0x19BA, _SMALL_ORE)
# Ore hues and the Mining skill from which they are smelted. ServUO refuses
# coloured ore below it (a 50% chance) and a failure burns half the pile. Iron
# starts at a 10% chance: it is plentiful and the attempts can raise Mining.
_SMELT_SKILL = {
    0x0000: 30.0,  # Iron
    0x0973: 65.0,  # Dull copper
    0x0966: 70.0,  # Shadow iron
    0x096D: 75.0,  # Copper
    0x0972: 80.0,  # Bronze
    0x08A5: 85.0,  # Gold
    0x0979: 90.0,  # Agapite
    0x089F: 95.0,  # Verite
    0x08AB: 99.0,  # Valorite
}
# Extra drops that rock gives from 100 Mining.
_BONUS_TYPES = (
    0x3192,  # Dark sapphire
    0x3193,  # Turquoise
    0x3194,  # Perfect emerald
    0x3195,  # Ecru citrine
    0x3197,  # Fire ruby
    0x3198,  # Blue diamond
    0x0F28,  # Small piece of blackrock
    0x5732,  # Crystalline blackrock (Ter Mur)
    0x1779,  # Granite
)
_MAP_FORGE_TYPES = (0x0FB1, *range(0x197A, 0x19AA))
_FORGE_TYPES = (*_MAP_FORGE_TYPES, 0x2DD8, 0x44C7)  # Elven and small soul forges.


class Forge(NamedTuple):
    """A forge placed as an item, or part of the map when serial is 0."""

    serial: int
    tile: int
    x: int
    y: int
    z: int


class Mining(WalkingGatherer):
    """Walk between rock tiles near the start, dig, smelt and unload."""

    _TOOL_TYPES = (0x0E86, 0x0E85, 0x0F39, 0x0F3A)
    _SPOT_NAME = "rock tile"
    _HARVEST_STATUS = "digging"
    _BANK_SIZE = (8, 8)
    _DEPLETED_SECONDS = 1200
    _PATH_ACCURACY_Z = 60  # Mountain tiles rise well above their foot.
    _OUTCOMES = _OUTCOMES
    _FATAL_OUTCOMES: ClassVar[dict] = {
        "mounted": "dismount before mining",
        "polymorphed": "cannot mine while polymorphed",
    }
    _GATHERED_TYPES = (*_ORE_TYPES, INGOT_TYPE, *_BONUS_TYPES)
    _FORGE_SEARCH_DISTANCE = 24
    _FORGE_RETRY_SECONDS = 120.0
    _SMELT_POLLS = 15  # 0.2 s each
    # ServUO's mountain and cave tiles (Mining.cs): land, then static art.
    _LAND_TILES = tiles(
        (220, 231), (236, 247), (252, 263), (268, 279), (286, 294), (296, 297),
        (321, 324), (467, 474), (476, 487), (492, 495), (543, 579), (581, 601),
        (610, 613), (1010, 1010), (1741, 1757), (1771, 1790), (1801, 1809),
        (1811, 1824), (1831, 1854), (1861, 1884), (1981, 2004), (2028, 2033),
        (2100, 2105),
    )
    _STATIC_TILES = tiles((0x053B, 0x054F))

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Mining")
        self._spots = None
        self._forges = set()
        self._forge_cooldowns = {}

    def _record_start(self) -> None:
        super()._record_start()
        self._find_forges(statics=True)

    def _find_spots(self):
        """Read the rock tiles once; the map does not change."""
        if not self._spots:
            area = self._search_area()
            land = GetLandTilesArray(*area, list(self._LAND_TILES)) or ()
            statics = GetStaticTilesArray(*area, list(self._STATIC_TILES)) or ()
            self._spots = [(0, *spot[1:]) for spot in land]
            self._spots.extend(tuple(spot) for spot in statics)
        return self._spots

    def _log_spot_change(self, spot) -> None:
        if spot != self._current_spot:
            self._locate_container()
            if not self._forges:
                self._find_forges()
        super()._log_spot_change(spot)

    def _find_forges(self, *, statics: bool = False) -> None:
        """Remember forges in the walk radius; items only show when nearby."""
        found = []
        if statics:
            forges = GetStaticTilesArray(*self._search_area(), list(_MAP_FORGE_TYPES))
            found.extend(
                Forge(0, *(int(value) for value in tile)) for tile in forges or ()
            )
        SetFindDistance(self._FORGE_SEARCH_DISTANCE)
        for serial in inventory.find_ids(Ground(), _FORGE_TYPES, include_first=True):
            if inventory.matches(serial, _FORGE_TYPES):
                x, y, z = (int(read(serial)) for read in (GetX, GetY, GetZ))
                found.append(Forge(serial, 0, x, y, z))
        home_x, home_y, _ = self._home
        self._forges.update(
            forge
            for forge in found
            if max(abs(forge.x - home_x), abs(forge.y - home_y)) <= self._walk_radius
        )

    def _smeltable(self) -> list:
        """List (stack, hue) piles dug this session that are worth smelting."""
        skill = character.effective_skill("Mining")
        totals = self._gathered_quantities()
        return [
            (stack, hue)
            for stack, hue in self._gathered_stacks()
            if stack.graphic in _ORE_TYPES
            and skill >= _SMELT_SKILL.get(hue, float("inf"))
            and stack.quantity >= (2 if stack.graphic == _SMALL_ORE else 1)
            and totals[stack.graphic, hue]
            > self._baseline.get((stack.graphic, hue), 0)
        ]

    def _process(self) -> bool:
        """Smelt the ore at a forge in the radius, if there is one."""
        if not self._smeltable():
            self._explain_unsmelted()
            return False
        self._find_forges()
        forge = self._walk_to_forge()
        if forge is None:
            if self._can_walk():
                logger.warning(
                    "%s: no reachable forge in the walk radius; keeping the ore",
                    self._skill,
                )
            return False
        self._show("smelting ore")
        smelted = False
        while self._can_walk() and (piles := self._smeltable()):
            if not self._smelt(*piles[0], forge):
                if not self._stop_event.is_set():
                    logger.warning(
                        "%s: could not smelt; keeping the ore", self._skill
                    )
                    self._forge_cooldowns[forge] = (
                        monotonic() + self._FORGE_RETRY_SECONDS
                    )
                break
            smelted = True
        return smelted

    def _explain_unsmelted(self) -> None:
        """Say which skill the ore needs when it is unloaded unsmelted."""
        skill = character.effective_skill("Mining")
        surplus = {stack.serial for stack, _ in self._surplus()}
        needed = [
            _SMELT_SKILL[hue]
            for stack, hue in self._gathered_stacks()
            if stack.serial in surplus
            and stack.graphic in _ORE_TYPES
            and _SMELT_SKILL.get(hue, 0) > skill
        ]
        if needed:
            logger.info(
                "%s: not smelting; this ore needs %.0f skill (now %.1f)",
                self._skill,
                min(needed),
                skill,
            )

    def _walk_to_forge(self):
        """Go to the closest reachable forge, or return None."""
        now = monotonic()
        for forge in sorted(
            self._forges, key=lambda forge: movement.distance(forge.x, forge.y)
        ):
            retry_at = self._forge_cooldowns.get(forge, 0.0)
            if retry_at > now:
                continue
            self._forge_cooldowns.pop(forge, None)
            if movement.distance(forge.x, forge.y) <= self._REACH:
                return forge
            self._show("walking to a forge")
            result = movement.walk_to(
                forge.x, forge.y, forge.z, self._REACH, self._can_walk
            )
            if result == movement.ARRIVED:
                return forge
            if result == movement.STOPPED:
                return None
            logger.warning("%s: forge is %s", self._skill, result)
            self._forge_cooldowns[forge] = monotonic() + self._FORGE_RETRY_SECONDS
        return None

    def _smelt(self, stack, hue, forge) -> bool:
        """Smelt one pile once; return whether the server changed it."""
        ore, ingots = (stack.graphic, hue), (INGOT_TYPE, hue)
        before = self._gathered_quantities()
        CancelTarget()
        UseObject(stack.serial)
        if not self._wait_for_target():
            CancelTarget()
            return False
        if forge.serial:
            TargetToObject(forge.serial)
        else:
            TargetToTile(*forge[1:])
        for _ in range(self._SMELT_POLLS):
            if self._stop_event.wait(0.2) or not self._can_act():
                return False
            if self._gathered_quantities().get(ore, 0) != before[ore]:
                break
        else:
            return False
        if self._stop_event.wait(0.2):  # The ingots arrive after the ore changes.
            return False
        after = self._gathered_quantities()
        gained = after.get(ingots, 0) - before.get(ingots, 0)
        self._keep_starting_share(stack, ore, ingots, max(0, gained), after)
        log_event(
            "gather.ore_smelted",
            "%s: smelted %d ore into %d ingots",
            self._skill,
            before[ore] - after.get(ore, 0),
            gained,
            hue=hue,
            ore=before[ore] - after.get(ore, 0),
            ingots_gained=gained,
        )
        return True

    def _keep_starting_share(self, stack, ore, ingots, gained, after) -> None:
        """Carry starting ore over to the ingots, or to what a failure left."""
        kept = min(stack.quantity, self._baseline.get(ore, 0))
        if not kept:
            return
        self._baseline[ore] -= kept
        if gained:
            share = gained * kept // stack.quantity
            self._baseline[ingots] = self._baseline.get(ingots, 0) + share
        else:
            left = min(stack.quantity // 2, after.get(ore, 0))
            self._baseline[ore] += left * kept // stack.quantity
