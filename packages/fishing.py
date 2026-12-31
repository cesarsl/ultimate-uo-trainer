"""Fishing trainer: walk along the water and cast where the skill can rise."""

from __future__ import annotations

from time import monotonic
from typing import ClassVar

from stealth import (
    Backpack,
    CancelTarget,
    GetLandTilesArray,
    GetStaticTilesArray,
    TargetToObject,
    UseObject,
)

from logger import log_event, logger
from packages.client import character, inventory, movement
from packages.client.sight import MapView
from packages.crafting.materials import FISH_CUTTER_TYPES, RAW_FISH_STEAK_TYPE
from packages.gathering import WalkingGatherer, tiles

# Outcomes in priority order, with cliloc IDs and English fallbacks.
_OUTCOMES = (
    ("full", ((503176, "you do not have room in your backpack for a fish"),)),
    (
        "broke",
        (
            (503174, "you broke your fishing pole"),
            (1044038, "you have worn out your tool"),
        ),
    ),
    ("serpent", ((503170, "that doesn't look like a fish"),)),
    ("empty", ((503172, "the fish don't seem to be biting here"),)),
    ("mounted", ((500971, "you can't fish while riding or flying"),)),
    ("busy", ((500972, "you are already fishing"),)),
    (
        "too_far",
        (
            (500976, "you need to be closer to the water to fish"),
            (500446, "that is too far away"),
        ),
    ),
    (
        "cannot",
        (
            (500978, "you need water to fish in"),
            (500979, "you cannot see that location"),
            (500237, "target can not be seen"),
            (500237, "target cannot be seen"),
        ),
    ),
    (
        "success",
        (
            # Shared start of every catch message; the clilocs embed the item name.
            (None, "you pull out"),
            (1042635, "your fishing pole bends as you pull a big fish"),
            (503175, "you pull up a heavy chest"),
        ),
    ),
    ("fail", ((503171, "you fish a while, but fail to catch anything"),)),
)
_FISH_TYPES = (
    *range(0x09CC, 0x09D0),  # Fish, big fish and some High Seas fish
    *range(0x4302, 0x4308),  # High Seas fish
    *range(0x44C3, 0x44C7),  # High Seas fish
    *(0x44E5, 0x44E6),  # Dragonfish
)
_STEAKS_PER_FISH = 4
_CATCH_TYPES = (
    *_FISH_TYPES,
    RAW_FISH_STEAK_TYPE,
    0x0DD6,  # Prized, wondrous, truly rare and peculiar fish
    *range(0x170B, 0x1713),  # Shoes, boots and sandals
    0x573A,  # Delicate scales
    0x3196,  # White pearl
)
# ServUO gives no gains in shallow water from this skill, nor in deep water below.
_DEEP_WATER_SKILL = 75.0
_DEEP_WATER_WORLDS = (0, 1, 4)  # Felucca, Trammel and Tokuno


class Fishing(WalkingGatherer):
    """Walk between water tiles near the start, fish and unload the catch."""

    _TOOL_TYPES = (0x0DBF, 0x0DC0)
    _SPOT_NAME = "water tile"
    _HARVEST_STATUS = "fishing"
    _BANK_SIZE = (8, 8)
    _HARVEST_REACH = 4
    # ServUO refills an area 10 to 20 minutes after the first catch in it, and
    # answers at once when it is still empty, so trying again is cheap.
    _RESPAWN_SECONDS = 600
    _RESULT_POLLS = 60  # A cast takes about 8 seconds.
    _OUTCOMES = _OUTCOMES
    _FATAL_OUTCOMES: ClassVar[dict] = {"mounted": "dismount before fishing"}
    _GATHERED_TYPES = _CATCH_TYPES
    _STAY_AFTER_PROCESS = True
    _CARVE_POLLS = 10  # 0.2 s each
    _STAND_ACCURACY_Z = 5  # Keeps the walk on the right deck or floor.
    _MAX_REFUSALS = 3
    # ServUO's water tiles (Fishing.cs): land, then static art.
    _LAND_TILES = tiles((0x00A8, 0x00AB), (0x0136, 0x0137))
    _STATIC_TILES = tiles(
        (0x1797, 0x179C), (0x346E, 0x3485), (0x3490, 0x34AB), (0x34B5, 0x35D5)
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Fishing", wait_time=1.0)
        self._deep = []
        self._shallow = []
        self._first_catch = {}
        self._map = None
        self._water_mapped = False
        self._water = {}
        self._castable = {}  # Place to stand: the water in view from there.
        self._hidden = set()  # Depths with water, but none of it in view.
        self._stand = None  # Where to cast at the chosen water from.
        self._resting_stands = {}
        self._refused = {}  # (place, water): when to try the pair again.
        self._refusals = 0  # In a row, from the current place.

    def _read_water(self) -> None:
        """Read the water once; the map does not change."""
        area = self._search_area()
        land = GetLandTilesArray(*area, list(self._LAND_TILES)) or ()
        statics = GetStaticTilesArray(*area, list(self._STATIC_TILES)) or ()
        open_water = {
            (int(x), int(y)): (0, int(x), int(y), int(z)) for _, x, y, z in land
        }
        # ServUO judges depth by the land tile, even below a water static.
        coast = {
            (int(spot[1]), int(spot[2])): tuple(int(value) for value in spot)
            for spot in statics
            if (int(spot[1]), int(spot[2])) not in open_water
        }
        self._deep, self._shallow = list(open_water.values()), list(coast.values())
        if self._world not in _DEEP_WATER_WORLDS:
            self._shallow += self._deep
            self._deep = []
        self._find_castable()

    def _find_castable(self) -> None:
        """Work out which water ServUO lets the character see, and from where."""
        self._show("looking for water in view")
        self._map = MapView(self._world)
        self._castable = {}
        self._water = {}
        for spot in (*self._deep, *self._shallow):
            self._water.setdefault(spot[1:3], []).append(spot)
        next_poll = monotonic() + self._poll_interval
        for _, place in self._places(self._home):
            if self._stop_event.is_set():
                return
            if monotonic() >= next_poll:
                if not self._poll_session():
                    return
                next_poll = monotonic() + self._poll_interval
            self._water_in_view(place)
        in_view = set().union(*self._castable.values())
        log_event(
            "gather.water_mapped",
            "%s: %d of %d water tiles can be fished from the walkable ground",
            self._skill,
            len(in_view),
            len(self._deep) + len(self._shallow),
            places=sum(map(bool, self._castable.values())),
        )
        self._hidden = {
            depth
            for depth, spots in (("deep", self._deep), ("shallow", self._shallow))
            if spots and in_view.isdisjoint(spots)
        }
        self._deep = [spot for spot in self._deep if spot in in_view]
        self._shallow = [spot for spot in self._shallow if spot in in_view]
        self._water_mapped = True

    def _water_in_view(self, place) -> set:
        """Return the water that can be fished from one place."""
        if place not in self._castable:
            x, y, _ = place
            reach = range(-self._HARVEST_REACH, self._HARVEST_REACH + 1)
            self._castable[place] = {
                spot
                for dx in reach
                for dy in reach
                for spot in self._water.get((x + dx, y + dy), ())
                if self._map.can_see(place, spot)
            }
        return self._castable[place]

    def _places(self, start):
        """Yield the reachable places inside the radius, nearest first."""
        home_x, home_y, _ = self._home
        limit = max(
            self._walk_radius, abs(start[0] - home_x), abs(start[1] - home_y)
        )
        return self._map.walkable_from(
            start, lambda x, y: max(abs(x - home_x), abs(y - home_y)) <= limit
        )

    def _find_spots(self):
        """List the water in view that can raise the current skill."""
        if not self._water_mapped:
            self._read_water()
        if character.effective_skill("Fishing") >= _DEEP_WATER_SKILL:
            return self._deep
        return self._shallow

    def _choose(self, available):
        """Pick the nearest place with useful water in view, then that water."""
        now, wanted = monotonic(), set(available)
        for _, place in self._places(movement.position()):
            if self._resting_stands.get(place, 0) > now:
                continue
            in_view = [
                spot
                for spot in self._water_in_view(place)
                if spot in wanted and self._refused.get((place, spot), 0) <= now
            ]
            if in_view:
                self._stand = place
                return min(
                    in_view, key=lambda spot: self._closeness(spot, *place[:2])
                )
        return None

    def _approach(self, spot) -> bool:
        """Walk to the exact place that has the water in view."""
        x, y, z = self._stand
        if movement.position() == self._stand:
            return True
        self._show("walking to water in view")
        self._refusals = 0
        result = movement.walk_to(
            x, y, z, 0, self._can_walk, self._STAND_ACCURACY_Z
        )
        if result == movement.STOPPED:
            return False
        if result == movement.ARRIVED and self._map.can_see(
            movement.position(), spot
        ):
            return True
        log_event(
            "gather.spot_skipped",
            "%s: could not stand at %d, %d to fish (%s)",
            self._skill,
            x,
            y,
            result,
        )
        self._rest_stand()
        return False

    def _rest_stand(self) -> None:
        """Fish from other places for a while."""
        self._resting_stands[self._stand] = monotonic() + self._BLACKLIST_SECONDS
        self._refusals = 0

    def _skip_refused(self, spot, reason: str) -> None:
        """Remember what the map did not show, such as a door in the way."""
        x, y = spot[1:3]
        log_event(
            "gather.spot_refused",
            "%s: the server refused the water at %d, %d (%s)",
            self._skill,
            x,
            y,
            reason,
            position=movement.position(),
        )
        self._silent_ticks = 0
        self._refused[self._stand, spot] = monotonic() + self._BLACKLIST_SECONDS
        self._refusals += 1
        if self._refusals >= self._MAX_REFUSALS:
            self._rest_stand()

    def _rest_until(self, bank) -> float:
        soonest = monotonic() + self._RETRY_SECONDS
        return max(
            soonest, self._first_catch.pop(bank, 0) + self._RESPAWN_SECONDS
        )

    def _next_spot(self):
        useful = self._find_spots()
        if self._stop_event.is_set():
            return None
        if not useful and (self._deep or self._shallow or self._hidden):
            self._stop_without_gains()
            return None
        available, waits = self._available_spots()
        spot = self._choose(available) if available else None
        if spot is None:
            now = monotonic()
            if available:  # Every place for it is resting or was refused.
                blocked = (*self._resting_stands.values(), *self._refused.values())
                waits += [until - now for until in blocked if until > now]
                if not waits:
                    self._warn_once("cannot reach the fishable water from here")
                    return None
            self._show_no_spot(waits)
        return spot

    def _stop_without_gains(self) -> None:
        """Explain why the water in the radius cannot raise the skill."""
        deep_needed = character.effective_skill("Fishing") >= _DEEP_WATER_SKILL
        depth = "deep" if deep_needed else "shallow"
        if depth in self._hidden:
            message = (
                f"the {depth} water within {self._walk_radius} tiles is out of "
                "sight or reach; start elsewhere"
            )
        elif not deep_needed:
            message = "deep water gives no gains below 75; start near a shallow shore"
        elif self._world in _DEEP_WATER_WORLDS:
            message = "shallow water gives no gains from 75; start near deep water"
        else:
            message = (
                "no gains from 75 on this map; use Felucca, Trammel or Tokuno"
            )
        if self._output_container_id and self._surplus():
            self._unload(final=True)
        self._fail("no_gains", message)

    def _log_spot_change(self, spot) -> None:
        if spot != self._current_spot:
            self._locate_container()
        super()._log_spot_change(spot)

    def _apply_outcome(self, outcome, spot) -> None:
        if outcome == "serpent":
            logger.warning("%s: a sea serpent surfaced nearby!", self._skill)
            if self._health_limit > 0:
                self._threat = "a sea serpent surfaced"
            outcome = "success"
        if outcome in ("too_far", "cannot"):
            self._skip_refused(spot, outcome)
            return
        if outcome in ("success", "fail"):
            self._refusals = 0
        if outcome == "success":
            self._first_catch.setdefault(self._bank(*spot[1:3]), monotonic())
        super()._apply_outcome(outcome, spot)

    def _carvable(self) -> list:
        """List (stack, starting fish in it) for the ordinary fish caught.

        Trophies and rare fish share these graphics, but ServUO always hues them.
        """
        hues = {stack.serial: hue for stack, hue in self._gathered_stacks()}
        return [
            (stack, stack.quantity - amount)
            for stack, amount in self._surplus()
            if stack.graphic in _FISH_TYPES and hues.get(stack.serial) == 0
        ]

    def _process(self) -> bool:
        """Carve the ordinary fish into steaks, which weigh far less."""
        if not self._carvable():
            return False
        blade = inventory.equipped(FISH_CUTTER_TYPES) or next(
            iter(
                inventory.find_ids(Backpack(), FISH_CUTTER_TYPES, include_first=True)
            ),
            0,
        )
        if not blade:
            logger.warning(
                "%s: no dagger or knife in the backpack; keeping the fish whole",
                self._skill,
            )
            return False
        self._show("carving fish")
        carved = False
        while self._can_walk() and (piles := self._carvable()):
            if not self._carve(*piles[0], blade):
                if not self._stop_event.is_set():
                    logger.warning(
                        "%s: could not confirm the carving; keeping the fish whole",
                        self._skill,
                    )
                break
            carved = True
        return carved

    def _carve(self, stack, kept: int, blade: int) -> bool:
        """Carve one stack; return whether the steaks arrived."""
        fish, steaks = (stack.graphic, 0), (RAW_FISH_STEAK_TYPE, 0)
        before = self._gathered_quantities()
        expected = stack.quantity * _STEAKS_PER_FISH
        CancelTarget()
        UseObject(blade)
        if not self._wait_for_target():
            CancelTarget()
            return False
        TargetToObject(stack.serial)
        for _ in range(self._CARVE_POLLS):
            if self._stop_event.wait(0.2) or not self._can_act():
                return False
            after = self._gathered_quantities()
            gained = after.get(steaks, 0) - before.get(steaks, 0)
            if after.get(fish, 0) < before[fish] and gained >= expected:
                break
        else:
            return False
        if kept:  # Starting fish stay in the backpack as steaks.
            self._baseline[fish] -= kept
            self._baseline[steaks] = (
                self._baseline.get(steaks, 0) + kept * _STEAKS_PER_FISH
            )
        log_event(
            "gather.fish_carved",
            "%s: carved %d fish into %d raw fish steaks",
            self._skill,
            stack.quantity,
            gained,
            fish=stack.quantity,
            raw_fish_steaks=gained,
        )
        return True
