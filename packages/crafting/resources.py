"""Recipe materials, refill capacity and log conversion."""

from stealth import (
    Backpack,
    CancelTarget,
    GetQuantity,
    GetType,
    IsContainer,
    TargetToObject,
    UseObject,
    WaitForTarget,
)

from logger import log_event, logger
from packages.client import character
from packages.client.inventory import equipped, find_ids, matches, move_stack, stacks

from . import materials
from .materials import BOARD_TYPES, LOG_CUTTER_TYPES, LOG_TYPES


def _units_that_fit(room: float, unit_weight: float) -> int:
    """Allow for rounding when decimal weights fill the remaining space."""
    return int((max(0.0, room) + 1e-9) / unit_weight)


class ResourceRefill:
    """Plan and retrieve materials for the active recipe."""

    def _recipe_resource_types(self, recipe) -> tuple:
        """Return only this recipe's materials, including valid substitutes."""
        if recipe is None:
            return tuple(self._RESOURCE_TYPES)

        required = set(recipe.resource_types)
        for resource_type in tuple(required):
            required.update(self._RESOURCE_ALIASES.get(resource_type, ()))
        ordered = [
            item_type for item_type in self._RESOURCE_TYPES if item_type in required
        ]
        ordered.extend(
            item_type for item_type in required if item_type not in self._RESOURCE_TYPES
        )
        return tuple(ordered)

    def _count_backpack_resources(self, item_types) -> int:
        """Count matching items without changing or adopting them."""
        item_types = tuple(item_types)
        if not item_types:
            return 0
        return sum(
            max(0, int(GetQuantity(item_id)))
            for item_id in find_ids(Backpack(), item_types)
            if int(GetType(item_id)) in item_types
        )

    def _find_log_cutting_tool(self) -> int:
        """Find an axe already in hand or the backpack; never pull one from storage."""
        held = equipped(LOG_CUTTER_TYPES)
        if held:
            return held
        candidates = find_ids(Backpack(), LOG_CUTTER_TYPES, include_first=True)
        return next((item for item in candidates if matches(item, LOG_CUTTER_TYPES)), 0)

    def _convert_retrieved_logs(self, log_types, axe_id: int) -> bool:
        """Convert newly retrieved log stacks and verify each board result."""
        for log_type in log_types:
            for log_id in find_ids(Backpack(), (log_type,)):
                if self._stop_event.is_set():
                    return False
                if int(GetType(log_id)) != log_type:
                    continue
                log_amount = max(0, int(GetQuantity(log_id)))
                if not log_amount:
                    continue

                logs_before = self._count_backpack_resources((log_type,))
                boards_before = self._count_backpack_resources(BOARD_TYPES)
                if not self._can_act():
                    return False
                CancelTarget()
                UseObject(axe_id)
                ready = WaitForTarget(2000)
                if not self._can_act():
                    return False
                if not ready:
                    CancelTarget()
                    logger.warning(
                        "%s: axe did not offer a log-conversion target",
                        self._skill,
                    )
                    return False
                TargetToObject(log_id)
                if self._stop_event.wait(0.3):
                    return False

                logs_after = self._count_backpack_resources((log_type,))
                boards_after = self._count_backpack_resources(BOARD_TYPES)
                if (
                    logs_before - logs_after < log_amount
                    or boards_after - boards_before < log_amount
                ):
                    logger.warning(
                        "%s: could not verify conversion of %d logs",
                        self._skill,
                        log_amount,
                    )
                    return False
                log_event(
                    "craft.logs_converted",
                    "%s: converted %d logs to boards",
                    self._skill,
                    log_amount,
                    logs=log_amount,
                    boards_gained=boards_after - boards_before,
                )
        return True

    def _refill_capacity(self, max_weight: float, weight_per_craft: float) -> int:
        """Free tracked output early if even one craft would exceed the target."""
        if weight_per_craft <= 0:
            return 0
        target = max_weight * materials.RESOURCE_REFILL_TARGET_RATIO
        current = character.weight()
        crafts = _units_that_fit(target - current, weight_per_craft)
        if not crafts and self._pending_outputs:
            if not self._deposit_if_needed(force=True):
                return 0
            current = character.weight()
            crafts = _units_that_fit(target - current, weight_per_craft)
        if not crafts:
            # A heavy base load can still support one recipe, never a full batch.
            target = max_weight * materials.SINGLE_CRAFT_LIMIT_RATIO
            crafts = min(1, _units_that_fit(target - current, weight_per_craft))
        log_event(
            "craft.capacity",
            "%s: weight %.1f/%.1f, room for %d crafts",
            self._skill,
            current,
            max_weight,
            crafts,
            weight=current,
            maximum=max_weight,
            target=target,
            weight_per_craft=weight_per_craft,
            crafts=crafts,
        )
        if not crafts:
            room = max(0.0, target - current)
            self._stop_crafting(
                f"refill needs {weight_per_craft:.1f} weight; only {room:.1f} "
                f"free to {materials.SINGLE_CRAFT_LIMIT_RATIO:.0%} limit; "
                "clear backpack space"
            )
        return crafts

    def _source_quantities(self, resource_types):
        """Bound withdrawals by the initial stock even if stack IDs change."""
        if not self._resource_container_id or not resource_types:
            return {}
        if not IsContainer(self._resource_container_id):
            self._stop_crafting(
                f"resource container 0x{self._resource_container_id:X} unavailable; "
                "open it and select it again"
            )
            return {}

        source_items = list(stacks(self._resource_container_id, resource_types))
        if not source_items and self._can_act():
            # Stealth may not have received the container contents yet.
            UseObject(self._resource_container_id)
            for _ in range(4):
                if self._stop_event.wait(0.25) or not self._can_act():
                    return {}
                source_items = list(stacks(self._resource_container_id, resource_types))
                if source_items:
                    break
        if self._stop_event.is_set():
            return {}
        if not source_items:
            logger.warning(
                "%s: no visible stacks in 0x%X for types %s",
                self._skill,
                self._resource_container_id,
                ", ".join(f"0x{t:04X}" for t in resource_types),
            )
            self._stop_crafting(
                "no matching materials visible; open the resource container "
                "and any bags inside it"
            )
            return {}
        quantities = {}
        for stack in source_items:
            quantities[stack.graphic] = (
                quantities.get(stack.graphic, 0) + stack.quantity
            )
        stock = {hex(graphic): amount for graphic, amount in quantities.items()}
        log_event(
            "craft.stock",
            "%s: materials in 0x%X: %s",
            self._skill,
            self._resource_container_id,
            stock,
            container=hex(self._resource_container_id),
            quantities=stock,
        )
        return quantities

    def _log_conversion(self, source_types):
        """Exclude logs that could merge with a preexisting backpack stack."""
        logs = set(LOG_TYPES).intersection(source_types)
        if not self._CONVERT_LOGS_TO_BOARDS or not logs:
            return 0, set()
        existing = {
            int(GetType(serial))
            for serial in find_ids(Backpack(), LOG_TYPES)
            if int(GetQuantity(serial)) > 0
        }
        axe = self._find_log_cutting_tool()
        return axe, logs - existing if axe else set()

    def _batch_requirements(self, requirements, stock, convertible, max_weight):
        """Share a single remaining quantity across each material's substitutes."""
        needs = {}
        weight = 0.0
        for graphic, amount in requirements:
            accepted = frozenset((graphic, *self._RESOURCE_ALIASES.get(graphic, ())))
            needs[accepted] = needs.get(accepted, 0) + amount
            candidates = accepted.intersection(stock) or accepted
            weight += amount * max(
                materials.unit_weight(BOARD_TYPES[0] if item in convertible else item)
                for item in candidates
            )
        crafts = self._refill_capacity(max_weight, weight) if max_weight > 0 else 10
        return {types: amount * crafts for types, amount in needs.items() if crafts}

    def _refill_resources(self, resource_types=None, required_resources=None) -> int:
        """Move a weight-bounded batch of the active recipe's materials."""
        if resource_types is None:
            resource_types = self._RESOURCE_TYPES
        stock = self._source_quantities(tuple(resource_types))
        if not stock:
            return 0
        max_weight = character.max_weight()
        remaining_limit = materials.RESOURCE_REFILL_LIMIT
        conversion_axe, convertible_log_types = 0, set()
        needs = {}
        if required_resources:
            conversion_axe, convertible_log_types = self._log_conversion(stock)
            needs = self._batch_requirements(
                required_resources, stock, convertible_log_types, max_weight
            )
            if not needs:
                return 0
            if max_weight > 0:
                remaining_limit = sum(needs.values())

        moved = 0
        for item_type, available in stock.items():
            needed_resource = next(
                (types for types, left in needs.items() if item_type in types and left),
                None,
            )
            if required_resources and needed_resource is None:
                continue
            unit_weight = materials.unit_weight(item_type)
            if needed_resource is not None:
                available = min(available, needs[needed_resource])
            while available and not self._stop_event.is_set():
                # Stealth can assign a new serial after splitting a stack.
                stack = next(stacks(self._resource_container_id, (item_type,)), None)
                if stack is None:
                    break
                amount = min(stack.quantity, available, remaining_limit)

                if max_weight > 0:
                    # Planned quantities already enforce the batch target. Logs
                    # temporarily weigh more than the boards they become.
                    ratio = materials.RESOURCE_REFILL_TARGET_RATIO
                    if item_type in convertible_log_types:
                        ratio = materials.WEIGHT_LIMIT_RATIO
                    elif required_resources:
                        ratio = materials.SINGLE_CRAFT_LIMIT_RATIO
                    room = max_weight * ratio - character.weight()
                    amount = min(amount, _units_that_fit(room, unit_weight))
                if amount <= 0:
                    break

                if not move_stack(
                    stack.serial,
                    amount,
                    Backpack(),
                    graphic=item_type,
                    stop_event=self._stop_event,
                    can_act=self._can_act,
                ):
                    if not self._stop_event.is_set():
                        self._stop_crafting(
                            f"could not confirm receipt of {amount} of type "
                            f"0x{item_type:04X}; check backpack and container"
                        )
                    return moved
                moved += amount
                available -= amount
                remaining_limit -= amount
                if needed_resource is not None:
                    needs[needed_resource] -= amount
                if (
                    item_type in convertible_log_types
                    and not self._convert_retrieved_logs((item_type,), conversion_axe)
                ):
                    # Leave unconverted logs usable.
                    convertible_log_types.remove(item_type)
                    break
                if not remaining_limit:
                    break
            if self._stop_event.is_set() or not remaining_limit:
                break
        return moved
