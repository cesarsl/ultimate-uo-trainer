"""Session haul accounting, baseline tracking and container unloading."""

from collections import Counter
from time import monotonic

from stealth import Backpack, GetColor, GetParent, GetX, GetY, GetZ, IsContainer, Self

from logger import logger
from packages.client import character, inventory, journal, movement
from packages.crafting import materials

# Session counter for each harvest outcome; any other outcome counts as refused.
_ATTEMPT_COUNTS = {
    "success": "successes",
    "serpent": "successes",  # Fishing hooked a sea serpent.
    "fail": "failures",
    "empty": "empty",
    None: "unconfirmed",
}


class HaulMixin:
    """Track gathered totals against starting items and unload safely."""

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

    def _over_limit(self) -> bool:
        weight_limit = character.max_weight() * materials.WEIGHT_LIMIT_RATIO
        return (weight_limit > 0 and character.weight() >= weight_limit) or len(
            inventory.find_ids(Backpack())
        ) >= materials.BACKPACK_ITEM_LIMIT

    def _needs_unload(self) -> bool:
        return self._pack_full or self._over_limit()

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
            if self._close_event.is_set():
                return False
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
        return (
            not self._close_event.is_set()
            and character.identity() == self.character_id
            and not character.dead()
        )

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
            or self._in_danger()
            or position is None
            or not self._can_finalize()
            or movement.distance(*position[:2]) > self._REACH
            or not IsContainer(self._output_container_id)
        ):
            return
        if not self._deposit(allow_after_stop=True) and not self._close_event.is_set():
            logger.warning("%s: could not confirm the final deposit.", self._skill)
            self._set_status("Stopped; could not confirm the final deposit.")
