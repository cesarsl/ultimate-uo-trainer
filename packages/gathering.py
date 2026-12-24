"""Gathering skill trainer module."""

from collections import Counter
from time import monotonic
from typing import ClassVar

from stealth import (
    Backpack,
    CancelTarget,
    Equip,
    GetColor,
    GetParent,
    GetStaticTilesArray,
    GetType,
    GetX,
    GetY,
    GetZ,
    IsContainer,
    LhandLayer,
    ObjAtLayer,
    RhandLayer,
    Self,
    TargetToTile,
    TargetToXYZ,
    UseObject,
    WorldNum,
)

from logger import log_event, logger
from packages.base import BaseSkillTrainer, _format_duration
from packages.client import character, inventory, journal, movement, wood
from packages.client.gumps import localized_text
from packages.client.inventory import equipped, find_first
from packages.crafting import materials

# Chopping outcomes in priority order, with cliloc IDs and English fallbacks.
_OUTCOMES = (
    ("full", ((500497, "can't place any wood into your backpack"),)),
    ("broke", ((500499, "you broke your axe"),)),
    ("empty", ((500493, "not enough wood"),)),
    ("too_far", ((500446, "that is too far away"),)),
    ("cannot", ((500489, "can't use an axe on that"),)),
    ("unequipped", ((500487, "axe must be equipped"),)),
    (
        "success",
        (
            (500498, "you put some"),
            *(
                (cliloc, "put them into your backpack")
                for cliloc in range(1072540, 1072547)
            ),
        ),
    ),
    ("fail", ((500495, "fail to produce any useable wood"),)),
)
# Session counter for each harvest outcome; any other outcome counts as refused.
_ATTEMPT_COUNTS = {
    "success": "successes",
    "serpent": "successes",  # Fishing hooked a sea serpent.
    "fail": "failures",
    "empty": "empty",
    None: "unconfirmed",
}
# Log hues and the Carpentry or Lumberjacking skill needed to cut them.
_CUT_SKILL = {
    0x0000: 0.0,  # Plain
    0x07DA: 65.0,  # Oak
    0x04A7: 80.0,  # Ash
    0x04A8: 95.0,  # Yew
    0x04A9: 100.0,  # Heartwood
    0x04AA: 100.0,  # Bloodwood
    0x047F: 100.0,  # Frostwood
}
# Extra drops that trees give from 100 Lumberjacking.
_BONUS_TYPES = (
    0x318F,  # Bark fragment
    0x3191,  # Luminescent fungi
    0x2F5F,  # Switch
    0x3190,  # Parasitic plant
    0x3199,  # Brilliant amber
    0x5738,  # Crystal shards (Ter Mur)
)


def tiles(*ranges) -> tuple:
    """Expand inclusive ``(first, last)`` pairs into tile IDs."""
    return tuple(tile for first, last in ranges for tile in range(first, last + 1))


class WalkingGatherer(BaseSkillTrainer):
    """Walk between harvest spots near the start and unload what was gathered.

    A spot is ``(tile, x, y, z)``; tile 0 stands for the land itself.
    """

    _USES_OUTPUT_CONTAINER = True
    _USES_WALK_RADIUS = True
    _TOOL_TYPES = ()
    _REQUIRES_EQUIPPED_TOOL = False
    _SPOT_NAME = "spot"
    _HARVEST_STATUS = "gathering"
    _BANK_SIZE = (1, 1)
    _OUTCOMES = ()
    _FATAL_OUTCOMES: ClassVar[dict] = {}
    _GATHERED_TYPES = ()
    # Skip the walk to the container when processing already made enough room.
    _STAY_AFTER_PROCESS = False
    _REACH = 2  # Containers and forges.
    _HARVEST_REACH = 2
    _PATH_ACCURACY_Z = movement.ACCURACY_Z
    _DEPLETED_SECONDS = 1800
    _BLACKLIST_SECONDS = 600
    _RETRY_SECONDS = 120  # Shortest rest of an empty bank.
    _MAX_UNREACHABLE = 3
    _RESULT_POLLS = 20  # 0.2 s each
    _EQUIP_POLLS = 7  # 0.3 s each
    _EQUIP_RETRY_SECONDS = 60
    _MAX_SILENT_TICKS = 3

    def __init__(self, window, skill_name: str, wait_time: float = 2.0) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=wait_time)
        self._tool_id = 0
        self._equip_retry_at = 0.0
        self._output_container_id = 0
        self._walk_radius = 20
        self._home = None
        self._world = 0
        self._container_position = None
        self._baseline = {}
        self._baseline_lower_scans = {}
        self._depleted = {}
        self._blacklist = {}
        self._current_spot = None
        self._bank_successes = {}
        self._first_harvest = {}  # Bank: when its respawn can have started.
        self._unreachable = {}
        self._silent_ticks = 0
        self._pack_full = False
        self._attempted_moves = set()
        self._no_spare = False  # A trip for a spare tool failed.
        self._activity_text = ""
        self._last_warning = ""
        self._reset_gather_counts()

    def _reset_clock(self) -> None:
        super()._reset_clock()
        self._reset_gather_counts()

    def _reset_gather_counts(self) -> None:
        self._attempt_counts = Counter()
        self._gathered = Counter()  # Units that arrived, by graphic.
        self._last_totals = None  # Backpack totals read before harvesting.
        self._yield_before = None  # Totals before a success not yet counted.

    def _session_fields(self, now: float) -> dict:
        counts = self._attempt_counts
        outcomes = ("successes", "failures", "empty", "refused", "unconfirmed")
        return {
            **super()._session_fields(now),
            "gather_attempts": sum(counts.values()),
            **{f"gather_{name}": counts[name] for name in outcomes},
            "gathered_items": {
                f"0x{graphic:04X}": amount
                for graphic, amount in sorted(self._gathered.items())
            },
        }

    def _count_attempt(self, outcome, start) -> str:
        """Count one harvest action under exactly one outcome and return it.

        gather_attempts is the sum of these counters, so it always equals
        successes + failures + empty + refused + unconfirmed.
        """
        if outcome == "broke" and self._reported_success(start):
            outcome = "success"  # ServUO breaks the tool after giving the haul.
        kind = _ATTEMPT_COUNTS.get(outcome, "refused")
        self._attempt_counts[kind] += 1
        if kind == "successes":
            self._yield_before = self._last_totals
        return kind

    def _reported_success(self, start) -> bool:
        try:
            lines = [line.lower() for line in journal.lines_since(start)]
            return any(
                self._mentions(lines, messages)
                for outcome, messages in self._OUTCOMES
                if outcome == "success"
            )
        except Exception:  # noqa: BLE001 - logging must not stop gathering
            return False

    def _count_yield(self, totals: dict) -> None:
        """Add what arrived since the last successful harvest.

        Totals are compared before any processing or deposit can change them.
        """
        before, self._yield_before = self._yield_before, None
        if before is None:
            return
        for key, total in totals.items():
            gained = total - before.get(key, 0)
            if gained > 0:
                self._gathered[key[0]] += gained

    def _flush_yield(self) -> None:
        """Count a pending success when no further tick will read the backpack."""
        if self._yield_before is None:
            return
        try:
            if self._can_finalize():
                self._count_yield(self._gathered_quantities())
        except Exception:  # noqa: BLE001 - logging must not stop gathering
            logger.debug("%s: could not count the last haul.", self._skill)

    def _find_tool(self) -> int:
        return equipped(self._TOOL_TYPES) or find_first(self._TOOL_TYPES)

    def _send_target(self, target) -> None:
        if target[0]:
            TargetToTile(*target)
        else:
            TargetToXYZ(*target[1:])

    def _activity(self) -> str:
        if not self._activity_text:
            return super()._activity()
        return f"{self._skill}: {self._activity_text}"

    def _show(self, text: str) -> None:
        self._activity_text = text
        self._set_running_status(self._activity())

    def _warn_once(self, message: str, status: str = "") -> None:
        """Log a lasting problem once, not every tick, and keep it visible."""
        if message != self._last_warning:
            self._last_warning = message
            logger.warning("%s: %s.", self._skill, message)
        self._show(status or message)

    def _fail(self, reason: str, message: str) -> None:
        if not self._stop_event.is_set():
            logger.warning("%s: %s.", self._skill, message)
            self._stop_with_status(reason, f"{self._skill}: {message}")

    def _can_walk(self) -> bool:
        return self._can_act() and not character.dead()

    def perform_skill(self) -> None:
        """Run one tick: unload if needed, otherwise harvest the nearest spot."""
        if not self._can_act():
            return
        if self._home is None:
            self._record_start()
        else:
            self._trim_baseline()
        if int(WorldNum()) != self._world:
            self._fail("left_area", "left the map where training started")
            return
        if not self._ensure_tool():
            if not self._fetch_spare_tool() and self._can_act():
                self._warn_once("no gathering tool found", "no tool found")
            return
        self._no_spare = False
        if self._needs_unload():
            self._unload()
            # Our own processing and deposits are not losses to confirm.
            self._last_totals = None
            self._baseline_lower_scans.clear()
            return
        if not self._equip_tool():
            return
        spot = self._next_spot()
        if spot is not None and self._approach(spot):
            self._harvest(spot)

    def _record_start(self) -> None:
        self._home = movement.position()
        self._world = int(WorldNum())
        self._baseline = self._gathered_quantities()
        self._baseline_lower_scans = {}
        self._last_totals = dict(self._baseline)
        self._locate_container()

    def _trim_baseline(self) -> None:
        """Forget starting items the player has since taken out of the backpack."""
        totals = self._gathered_quantities()
        stable_totals = dict(totals)
        now = monotonic()
        previous_totals = self._last_totals or {}
        for key in self._baseline.keys() | previous_totals.keys():
            kept = self._baseline.get(key, 0)
            current = totals.get(key, 0)
            previous = previous_totals.get(key, kept)
            if current < previous:
                first = self._baseline_lower_scans.setdefault(key, now)
                if now - first < inventory.SCAN_CONFIRM_SECONDS:
                    stable_totals[key] = previous
                else:
                    self._baseline_lower_scans.pop(key, None)
                    if key in self._baseline:
                        self._baseline[key] = min(kept, current)
            else:
                self._baseline_lower_scans.pop(key, None)
        self._count_yield(stable_totals)
        self._last_totals = stable_totals

    def _ensure_tool(self) -> int:
        tool = self._tool_id
        if tool and not (
            equipped(self._TOOL_TYPES) == tool
            or tool
            in inventory.find_ids(Backpack(), self._TOOL_TYPES, include_first=True)
        ):
            tool = 0
        self._tool_id = tool or self._find_tool()
        return self._tool_id

    def _equip_tool(self) -> bool:
        """Have the tool in hand if this skill needs it, preferring one held."""
        if not self._REQUIRES_EQUIPPED_TOOL:
            return True
        held = equipped(self._TOOL_TYPES)
        if held:
            self._tool_id = held
            self._equip_retry_at = 0.0
            return True
        if monotonic() >= self._equip_retry_at:
            self._show("equipping the axe")
            result = self._wear_tool(self._tool_id)
            # None means it was interrupted, so it may be tried again.
            if result is not False:
                return bool(result)
            self._equip_retry_at = monotonic() + self._EQUIP_RETRY_SECONDS
        self._warn_once(
            "could not equip the axe; equip it by hand", "axe not equipped"
        )
        return False

    def _wear_tool(self, tool: int):
        """Stow what the hands hold, then equip the tool and confirm it."""
        for layer in (RhandLayer(), LhandLayer()):
            item = ObjAtLayer(layer)
            if not item:
                continue
            if not inventory.move_stack(
                item,
                1,
                Backpack(),
                stop_event=self._stop_event,
                can_act=self._can_walk,
            ):
                return False if self._can_walk() else None
            # ServUO refuses another item lift for half a second.
            if self._stop_event.wait(0.5):
                return None
        if not self._can_walk():
            return None
        # ServUO picks the layer from the item, not from this request.
        if not Equip(RhandLayer(), tool):
            return False
        for _ in range(self._EQUIP_POLLS):
            if self._stop_event.wait(0.3) or not self._can_walk():
                return None
            if equipped(self._TOOL_TYPES) == tool:
                log_event(
                    "gather.tool_equipped",
                    "%s: equipped the axe",
                    self._skill,
                    serial=hex(tool),
                )
                # Let the lift delay pass before the tool is used.
                return None if self._stop_event.wait(0.5) else True
        return False

    def _fetch_spare_tool(self) -> bool:
        """Take a tool from the output container, giving up after one failed trip."""
        if not self._output_container_id or self._no_spare:
            return False
        taken = self._take_spare_tool()
        # None means the trip was interrupted, so it may be made again.
        self._no_spare = taken is False
        return bool(taken)

    def _take_spare_tool(self):
        """Walk to the output container and move one tool to the backpack."""
        if not self._can_walk():
            return None
        position = self._locate_container()
        if position is None:
            return False
        x, y, z = position
        self._show("getting a spare tool")
        if movement.distance(x, y) > self._REACH:
            result = movement.walk_to(x, y, z, self._REACH, self._can_walk)
            if result == movement.STOPPED:
                return None
            if result != movement.ARRIVED:
                return False
        if not self._can_walk():
            return None
        container = self._output_container_id
        if movement.distance(x, y) > self._REACH or not IsContainer(container):
            return False
        tool = self._search_for_tool(container)
        if not self._can_walk():
            return None
        if not tool:
            return False
        self._attempted_moves.add(tool)
        if not inventory.move_stack(
            tool,
            1,
            Backpack(),
            stop_event=self._stop_event,
            can_act=self._can_walk,
        ):
            return False if self._can_walk() else None
        self._attempted_moves.discard(tool)
        log_event(
            "gather.tool_taken",
            "%s: took a spare tool from the output container",
            self._skill,
            serial=hex(tool),
        )
        return True

    def _search_for_tool(self, container: int) -> int:
        """Open the container and wait briefly for a tool to show up in it."""
        UseObject(container)
        for _ in range(4):
            if self._stop_event.wait(0.25) or not self._can_walk():
                return 0
            tool = find_first(
                self._TOOL_TYPES, container=container, exclude=self._attempted_moves
            )
            if tool:
                return tool
        return 0

    def _over_limit(self) -> bool:
        weight_limit = character.max_weight() * materials.WEIGHT_LIMIT_RATIO
        return (weight_limit > 0 and character.weight() >= weight_limit) or len(
            inventory.find_ids(Backpack())
        ) >= materials.BACKPACK_ITEM_LIMIT

    def _needs_unload(self) -> bool:
        return self._pack_full or self._over_limit()

    def _next_spot(self):
        """Pick the closest available spot inside the radius around the start."""
        here_x, here_y, _ = movement.position()
        available, waits = self._available_spots()
        if available:
            return min(
                available,
                key=lambda spot: self._closeness(spot, here_x, here_y),
            )
        self._show_no_spot(waits)
        return None

    @staticmethod
    def _closeness(spot, here_x: int, here_y: int) -> tuple:
        tile, x, y, z = spot
        dx, dy = abs(x - here_x), abs(y - here_y)
        return max(dx, dy), dx + dy, x, y, z, tile

    def _available_spots(self) -> tuple:
        """Return the spots to use now and the seconds until each other one."""
        home_x, home_y, _ = self._home
        now = monotonic()
        available, waits = [], []
        for spot in self._find_spots():
            tile, x, y, z = (int(value) for value in spot)
            if max(abs(x - home_x), abs(y - home_y)) > self._walk_radius:
                continue
            until = max(
                self._depleted.get(self._bank(x, y), 0),
                self._blacklist.get((x, y, z), 0),
            )
            if until > now:
                waits.append(until - now)
            else:
                available.append((tile, x, y, z))
        return available, waits

    def _show_no_spot(self, waits) -> None:
        """Explain why there is nothing to harvest right now."""
        if waits:
            self._show(f"waiting for respawn ({_format_duration(min(waits))})")
            return
        message = f"no {self._SPOT_NAME} within {self._walk_radius} tiles"
        self._warn_once(message, f"{message} of the start")

    def _search_area(self) -> tuple:
        """Return the map bounds and world for the tile searches."""
        x, y, _ = self._home
        radius = self._walk_radius
        return (
            max(0, x - radius),
            max(0, y - radius),
            min(0xFFFF, x + radius),
            min(0xFFFF, y + radius),
            self._world,
        )

    def _find_spots(self):
        """List every harvestable ``(tile, x, y, z)`` in the search area."""
        raise NotImplementedError

    def _process(self) -> bool:
        """Refine the haul before unloading; return whether that saved weight."""
        return False

    def _bank(self, x: int, y: int) -> tuple:
        """Return the ServUO resource bank shared by neighbouring spots."""
        width, height = self._BANK_SIZE
        return self._world, x // width, y // height

    def _record_harvest(self, bank) -> None:
        """Remember the first haul from a bank, when ServUO starts its respawn."""
        now = monotonic()
        first = self._first_harvest.get(bank)
        if first is None or now > first + self._DEPLETED_SECONDS:
            self._first_harvest[bank] = now

    def _rest_until(self, bank) -> float:
        """Return when to try an empty bank again."""
        now = monotonic()
        first = self._first_harvest.pop(bank, now)
        return max(now + self._RETRY_SECONDS, first + self._DEPLETED_SECONDS)

    def _skip_spot(self, spot) -> None:
        self._blacklist[spot[1:]] = monotonic() + self._BLACKLIST_SECONDS
        self._silent_ticks = 0

    def _approach(self, spot) -> bool:
        _, x, y, z = spot
        reach = self._HARVEST_REACH
        if movement.distance(x, y) > reach:
            self._show(f"walking to a {self._SPOT_NAME}")
            result = movement.walk_to(
                x, y, z, reach, self._can_walk, self._PATH_ACCURACY_Z
            )
            if result == movement.STOPPED:
                return False
            if result != movement.ARRIVED or movement.distance(x, y) > reach:
                log_event(
                    "gather.spot_skipped",
                    "%s: could not reach the %s at %d, %d (%s)",
                    self._skill,
                    self._SPOT_NAME,
                    x,
                    y,
                    result,
                )
                self._skip_spot(spot)
                self._count_unreachable(self._bank(x, y))
                return False
        self._unreachable.pop(self._bank(x, y), None)
        return True

    def _count_unreachable(self, bank) -> None:
        """Skip a whole bank after several failures, as inside a mountain."""
        self._unreachable[bank] = self._unreachable.get(bank, 0) + 1
        if self._unreachable[bank] >= self._MAX_UNREACHABLE:
            del self._unreachable[bank]
            self._depleted[bank] = monotonic() + self._BLACKLIST_SECONDS

    def _harvest(self, spot) -> None:
        _, x, y, _ = spot
        self._last_warning = ""
        self._show(self._HARVEST_STATUS)
        self._log_spot_change(spot)
        start = journal.high_index()
        if not self._can_walk() or movement.distance(x, y) > self._HARVEST_REACH:
            return
        CancelTarget()
        UseObject(self._tool_id)
        if self._wait_for_target():
            if movement.distance(x, y) > self._HARVEST_REACH:
                CancelTarget()
                return
            self._send_target(spot)
            outcome = self._await_outcome(start)
        elif self._stop_event.is_set():
            return
        else:
            CancelTarget()
            outcome = self._outcome(journal.lines_since(start))
        if self._count_attempt(outcome, start) == "successes":
            self._record_harvest(self._bank(*spot[1:3]))
        if not self._stop_event.is_set():
            self._apply_outcome(outcome, spot)

    def _log_spot_change(self, spot) -> None:
        """Record each move to another spot, not every attempt."""
        if spot == self._current_spot:
            return
        self._current_spot = spot
        _, x, y, z = spot
        log_event(
            "gather.spot_started",
            "%s: %s at %d, %d",
            self._skill,
            self._HARVEST_STATUS,
            x,
            y,
            spot=(x, y, z),
            bank=self._bank(x, y),
        )

    def _await_outcome(self, start):
        for _ in range(self._RESULT_POLLS):
            if self._stop_event.wait(0.2) or not self._can_act():
                return None
            outcome = self._outcome(journal.lines_since(start))
            if outcome:
                return outcome
        return None

    def _outcome(self, lines):
        lines = [line.lower() for line in lines]
        if not lines:
            return None
        for outcome, messages in self._OUTCOMES:
            if self._mentions(lines, messages):
                return outcome
        return None

    @staticmethod
    def _mentions(lines, messages) -> bool:
        """Return whether any lowercase journal line holds one of the messages."""
        for cliloc, fallback in messages:
            text = localized_text(cliloc) if cliloc else ""
            if text and any(text.lower() in line for line in lines):
                return True
            if fallback and any(fallback.lower() in line for line in lines):
                return True
        return False

    def _apply_outcome(self, outcome, spot) -> None:
        if outcome is None:
            self._silent_ticks += 1
            if self._silent_ticks >= self._MAX_SILENT_TICKS:
                self._skip_spot(spot)
            return
        self._silent_ticks = 0
        _, x, y, z = spot
        bank = self._bank(x, y)
        if outcome == "success":
            self._bank_successes[bank] = self._bank_successes.get(bank, 0) + 1
        elif outcome == "empty":
            self._depleted[bank] = self._rest_until(bank)
            successes = self._bank_successes.pop(bank, 0)
            log_event(
                "gather.spot_empty",
                "%s: nothing left at %d, %d after %d successful attempts",
                self._skill,
                x,
                y,
                successes,
                spot=(x, y, z),
                bank=bank,
                successes=successes,
            )
        elif outcome in ("too_far", "cannot"):
            self._skip_spot(spot)
        elif outcome == "full":
            self._pack_full = True
        elif outcome == "broke":
            self._tool_id = 0
        elif outcome in self._FATAL_OUTCOMES:
            self._fail(outcome, self._FATAL_OUTCOMES[outcome])

    def _gathered_stacks(self):
        for stack in inventory.stacks(Backpack(), self._GATHERED_TYPES):
            yield stack, int(GetColor(stack.serial))

    def _gathered_quantities(self) -> dict:
        totals = {}
        for stack, hue in self._gathered_stacks():
            key = stack.graphic, hue
            totals[key] = totals.get(key, 0) + stack.quantity
        return totals

    def _surplus(self) -> list:
        """List (stack, amount) gathered above the starting quantities."""
        spare = {
            key: total - self._baseline.get(key, 0)
            for key, total in self._gathered_quantities().items()
        }
        moves = []
        for stack, hue in self._gathered_stacks():
            key = stack.graphic, hue
            amount = min(stack.quantity, spare.get(key, 0))
            if amount > 0:
                moves.append((stack, amount))
                spare[key] -= amount
        return moves

    def _locate_container(self):
        """Remember where the output container stands while it is still in view."""
        serial = self._output_container_id
        if not serial or self._container_position:
            return self._container_position
        visited = set()
        while serial not in visited:
            visited.add(serial)
            parent = GetParent(serial)
            if parent == Self():
                return None  # Bank box or carried container.
            if not parent:
                break
            serial = parent
        x, y = int(GetX(serial)), int(GetY(serial))
        if x or y:
            self._container_position = x, y, int(GetZ(serial))
        return self._container_position

    def _unload(self, *, final: bool = False) -> None:
        """Refine the haul, walk to the output container and deposit it.

        ``final`` marks the last unload, which always deposits.
        """
        made_room = self._process() and not self._over_limit()
        if not self._can_walk():
            return
        stay = self._STAY_AFTER_PROCESS and not final
        if made_room and (stay or not self._output_container_id):
            self._pack_full = False
            return
        if not self._output_container_id:
            self._fail("unload", "backpack is full; select an output container")
            return
        position = self._locate_container()
        if position is None:
            self._fail("unload", "output must be a container standing near the start")
            return
        if not self._surplus():
            self._fail("unload", "nothing gathered to deposit; clear space manually")
            return
        x, y, z = position
        self._show("unloading")
        if movement.distance(x, y) > self._REACH:
            result = movement.walk_to(x, y, z, self._REACH, self._can_walk)
            if result == movement.STOPPED:
                return
            if result != movement.ARRIVED:
                self._fail("unload", f"output container is {result}")
                return
        if movement.distance(x, y) > self._REACH:
            self._fail("unload", "output container is out of reach")
            return
        if not IsContainer(self._output_container_id):
            self._fail("unload", "output container is no longer valid")
            return
        if not self._deposit():
            self._fail("unload", "could not confirm a deposit; check the container")
            return
        self._pack_full = False
        if self._over_limit():
            self._fail("unload", "backpack is still full after depositing")

    def _deposit(self, *, allow_after_stop: bool = False) -> bool:
        """Move gathered items once per stack, stopping at the first doubt."""
        for stack, amount in self._surplus():
            if stack.serial in self._attempted_moves:
                return False
            self._attempted_moves.add(stack.serial)
            if not inventory.move_stack(
                stack.serial,
                amount,
                self._output_container_id,
                graphic=stack.graphic,
                stop_event=self._stop_event,
                can_act=self._can_finalize if allow_after_stop else self._can_walk,
                allow_after_stop=allow_after_stop,
            ):
                return False
            self._attempted_moves.discard(stack.serial)
        return True

    def _can_finalize(self) -> bool:
        return character.identity() == self.character_id and not character.dead()

    def _on_skill_cap(self) -> None:
        self._flush_yield()
        if (
            self._home is None
            or not self._can_walk()
            or not self._surplus()
            or not self._output_container_id
        ):
            return
        self._ensure_tool()
        self._unload(final=True)

    def _finish_session(self) -> None:
        """After a manual Stop, deposit only if the container is already in reach."""
        self._flush_yield()
        position = self._container_position
        if (
            self._stop_reason != "manual"
            or position is None
            or not self._can_finalize()
            or movement.distance(*position[:2]) > self._REACH
            or not IsContainer(self._output_container_id)
        ):
            return
        if not self._deposit(allow_after_stop=True):
            logger.warning("%s: could not confirm the final deposit.", self._skill)
            self._set_status("Stopped; could not confirm the final deposit.")


class Lumberjacking(WalkingGatherer):
    """Walk between trees near the start, chop them and unload the wood."""

    _TOOL_TYPES = materials.LOG_CUTTER_TYPES
    _REQUIRES_EQUIPPED_TOOL = True
    _SPOT_NAME = "tree"
    _HARVEST_STATUS = "chopping"
    _BANK_SIZE = (4, 3)
    _OUTCOMES = _OUTCOMES
    _GATHERED_TYPES = materials.LOG_TYPES + materials.BOARD_TYPES + _BONUS_TYPES
    # ServUO lumberjacking IDs normalized to static-art tile IDs.
    _TREE_TILE_TYPES = (
        0x0CCA, 0x0CCB, 0x0CCC, 0x0CCD, 0x0CCE, 0x0CCF, 0x0CD0, 0x0CD1,
        0x0CD2, 0x0CD3, 0x0CD4, 0x0CD5, 0x0CD6, 0x0CD7, 0x0CD8, 0x0CD9,
        0x0CDA, 0x0CDB, 0x0CDC, 0x0CDD, 0x0CDE, 0x0CDF, 0x0CE0, 0x0CE1,
        0x0CE2, 0x0CE3, 0x0CE4, 0x0CE5, 0x0CE6, 0x0CE7, 0x0CE8, 0x0CF8,
        0x0CF9, 0x0CFA, 0x0CFB, 0x0CFC, 0x0CFD, 0x0CFE, 0x0CFF, 0x0D00,
        0x0D01, 0x0D02, 0x0D03, 0x0D41, 0x0D42, 0x0D43, 0x0D44, 0x0D45,
        0x0D46, 0x0D47, 0x0D48, 0x0D49, 0x0D4A, 0x0D4B, 0x0D4C, 0x0D4D,
        0x0D4E, 0x0D4F, 0x0D50, 0x0D51, 0x0D52, 0x0D53, 0x0D57, 0x0D58,
        0x0D59, 0x0D5A, 0x0D5B, 0x0D5C, 0x0D5D, 0x0D5E, 0x0D5F, 0x0D60,
        0x0D61, 0x0D62, 0x0D63, 0x0D64, 0x0D65, 0x0D66, 0x0D67, 0x0D68,
        0x0D69, 0x0D6E, 0x0D6F, 0x0D70, 0x0D71, 0x0D72, 0x0D73, 0x0D74,
        0x0D75, 0x0D76, 0x0D77, 0x0D78, 0x0D79, 0x0D7A, 0x0D7B, 0x0D7C,
        0x0D7D, 0x0D7E, 0x0D7F, 0x0D84, 0x0D85, 0x0D86, 0x0D87, 0x0D88,
        0x0D89, 0x0D8A, 0x0D8B, 0x0D8C, 0x0D8D, 0x0D8E, 0x0D8F, 0x0D90,
        0x0D95, 0x0D96, 0x0D97, 0x0D99, 0x0D9A, 0x0D9B, 0x0D9D, 0x0D9E,
        0x0D9F, 0x0DA1, 0x0DA2, 0x0DA3, 0x0DA5, 0x0DA6, 0x0DA7, 0x0DA9,
        0x0DAA, 0x0DAB, 0x12B5, 0x12B6, 0x12B7, 0x12B8, 0x12B9, 0x12BA,
        0x12BB, 0x12BC, 0x12BD, 0x12BE, 0x12BF, 0x12C0, 0x12C1, 0x12C2,
        0x12C3, 0x12C4, 0x12C5, 0x12C6, 0x12C7,
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Lumberjacking")

    def _find_spots(self):
        return (
            GetStaticTilesArray(*self._search_area(), list(self._TREE_TILE_TYPES))
            or ()
        )

    def _process(self) -> bool:
        if self._tool_id:
            self._cut_logs()
        return False

    def _cut_logs(self) -> None:
        """Cut stacks holding gathered logs that the character is able to cut."""
        skill = max(
            character.skill_value("Carpentry"),
            character.skill_value("Lumberjacking"),
        )
        totals = self._gathered_quantities()
        hues = {}

        def wanted(serial):
            """Accept only cuttable hues with more logs than at the start."""
            hue = hues[serial] = int(GetColor(serial))
            key = int(GetType(serial)), hue
            return (
                hue in _CUT_SKILL
                and skill >= _CUT_SKILL[hue]
                and totals.get(key, 0) > self._baseline.get(key, 0)
            )

        def converted(serial, graphic, amount):
            """Keep starting logs in the backpack once they become boards."""
            key = graphic, hues[serial]
            kept = min(amount, self._baseline.get(key, 0))
            if kept:
                self._baseline[key] -= kept
                board = materials.BOARD_TYPES[0], hues[serial]
                self._baseline[board] = self._baseline.get(board, 0) + kept

        self._show("cutting logs")
        wood.convert_logs(
            materials.LOG_TYPES,
            self._tool_id,
            skill=self._skill,
            stop_event=self._stop_event,
            can_act=self._can_walk,
            count=self._count_wood,
            use_object=UseObject,
            wait_for_target=self._wait_for_target,
            wanted=wanted,
            on_converted=converted,
            event="gather.logs_converted",
        )

    def _count_wood(self, graphics) -> int:
        return sum(stack.quantity for stack in inventory.stacks(Backpack(), graphics))
