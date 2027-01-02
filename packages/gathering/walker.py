"""Base walking gatherer loop, spot selection and outcome handling."""

from time import monotonic
from typing import ClassVar

from stealth import CancelTarget, TargetToTile, TargetToXYZ, UseObject, WorldNum

from logger import log_event, logger
from packages.base import BaseSkillTrainer, format_duration
from packages.base.options import ResumeState, RunOptions
from packages.client import character, journal, movement
from packages.client.gumps import localized_text
from packages.gathering.danger import DangerMixin
from packages.gathering.haul import HaulMixin
from packages.gathering.tools import ToolMixin


def tiles(*ranges) -> tuple:
    """Expand inclusive ``(first, last)`` pairs into tile IDs."""
    return tuple(tile for first, last in ranges for tile in range(first, last + 1))


class WalkingGatherer(DangerMixin, ToolMixin, HaulMixin, BaseSkillTrainer):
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

    def __init__(self, emit, skill_name: str, wait_time: float = 2.0) -> None:
        super().__init__(emit, skill_name=skill_name, wait_time=wait_time)
        self._tool_id = 0
        self._equip_retry_at = 0.0
        self._output_container_id = 0
        self._walk_radius = RunOptions.walk_radius
        self._health_limit = RunOptions.health_limit
        self._threat = ""  # An attacker the journal announced.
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

    def configure(self, options: RunOptions) -> None:
        """Also apply the walking limits and the unload container."""
        super().configure(options)
        self._output_container_id = options.output_container_id
        self._walk_radius = options.walk_radius
        self._health_limit = options.health_limit

    def resume_from(self, previous) -> None:
        """Keep the start, the haul still carried and the resting spots."""
        super().resume_from(previous)
        self._threat = previous._threat
        if previous._home is None:
            return
        for name in (
            "_home",
            "_world",
            "_container_position",
            "_baseline",
            "_depleted",
            "_blacklist",
            "_bank_successes",
            "_first_harvest",
        ):
            setattr(self, name, getattr(previous, name))

    def resume_state(self) -> ResumeState:
        """Include whether the unload container's position is already known."""
        return ResumeState(
            target_id=self._custom_target_id,
            has_container_position=self._container_position is not None,
        )

    def _reset_clock(self) -> None:
        super()._reset_clock()
        self._reset_gather_counts()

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
        # Danger interrupts walks and deposits; the next poll reports it instead.
        if not self._stop_event.is_set() and not self._in_danger():
            logger.warning("%s: %s.", self._skill, message)
            self._stop_with_status(reason, f"{self._skill}: {message}")

    def _can_walk(self) -> bool:
        return (
            self._can_act() and not character.dead() and not self._in_danger()
        )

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
            self._show(f"waiting for respawn ({format_duration(min(waits))})")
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
            if self._in_danger():
                return None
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
