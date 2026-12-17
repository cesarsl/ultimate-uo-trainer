"""Recipe materials, refill capacity and log conversion."""

from stealth import (
    Backpack,
    CancelTarget,
    FindTypesArrayEx,
    GetFindedList,
    GetQuantity,
    GetType,
    IsContainer,
    LhandLayer,
    MaxWeight,
    ObjAtLayer,
    RhandLayer,
    TargetToObject,
    UseObject,
    WaitForTarget,
    Weight,
)

from logger import logger

from .inventory import find_ids, move_stack, stacks
from .materials import (
    BOARD_TYPES,
    DEFAULT_RESOURCE_WEIGHT,
    LOG_CONVERSION_TEMP_RATIO,
    LOG_CUTTER_TYPES,
    LOG_TYPES,
    RESOURCE_REFILL_LIMIT,
    RESOURCE_REFILL_TARGET_RATIO,
    RESOURCE_WEIGHT_PER_UNIT,
)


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
        for layer in (RhandLayer(), LhandLayer()):
            item_id = ObjAtLayer(layer)
            if not item_id:
                continue
            try:
                if int(GetType(item_id)) in LOG_CUTTER_TYPES:
                    return int(item_id)
            except (
                AttributeError,
                KeyError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
            ):
                continue

        found = FindTypesArrayEx(list(LOG_CUTTER_TYPES), [0xFFFF], [Backpack()], True)
        candidates = ([int(found)] if found else []) + [
            int(item) for item in GetFindedList() or [] if item
        ]
        for item_id in dict.fromkeys(candidates):
            try:
                if int(GetType(item_id)) in LOG_CUTTER_TYPES:
                    return item_id
            except (
                AttributeError,
                KeyError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
            ):
                continue
        return 0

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
                CancelTarget()
                UseObject(axe_id)
                if not WaitForTarget(2000):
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
        return True

    def _refill_capacity(self, max_weight: float, weight_per_craft: float) -> int:
        """Free tracked output early if even one craft would exceed the target."""
        if weight_per_craft <= 0:
            return 0
        target = max_weight * RESOURCE_REFILL_TARGET_RATIO
        room = max(0.0, target - float(Weight()))
        if room + 1e-9 < weight_per_craft and self._pending_outputs:
            if not self._deposit_outputs_if_overweight(force=True):
                return 0
            room = max(0.0, target - float(Weight()))
        crafts = int((room + 1e-9) / weight_per_craft)
        if not crafts:
            self._stop_crafting(
                f"refill needs {weight_per_craft:.1f} weight; only {room:.1f} "
                f"free to {RESOURCE_REFILL_TARGET_RATIO:.0%} target; "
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
        if not source_items and not self._stop_event.is_set():
            # Stealth may not have received the container contents yet.
            UseObject(self._resource_container_id)
            for _ in range(4):
                if self._stop_event.wait(0.25):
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
        for _, graphic, amount in source_items:
            quantities[graphic] = quantities.get(graphic, 0) + amount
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
                RESOURCE_WEIGHT_PER_UNIT.get(
                    BOARD_TYPES[0] if item in convertible else item,
                    DEFAULT_RESOURCE_WEIGHT,
                )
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
        max_weight = float(MaxWeight())
        remaining_limit = RESOURCE_REFILL_LIMIT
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
            unit_weight = RESOURCE_WEIGHT_PER_UNIT.get(
                item_type, DEFAULT_RESOURCE_WEIGHT
            )
            if needed_resource is not None:
                available = min(available, needs[needed_resource])
            while available and not self._stop_event.is_set():
                # Stealth can assign a new serial after splitting a stack.
                stack = next(stacks(self._resource_container_id, (item_type,)), None)
                if stack is None:
                    break
                source_stack, _, quantity = stack
                amount = min(quantity, available, remaining_limit)

                if max_weight > 0:
                    ratio = (
                        LOG_CONVERSION_TEMP_RATIO
                        if item_type in convertible_log_types
                        else RESOURCE_REFILL_TARGET_RATIO
                    )
                    room = max(0.0, max_weight * ratio - float(Weight()))
                    amount = min(amount, int((room + 1e-9) / unit_weight))
                if amount <= 0:
                    break

                if not move_stack(source_stack, amount, Backpack()):
                    self._stop_crafting(
                        f"could not move {amount} of type 0x{item_type:04X} "
                        f"from 0x{self._resource_container_id:X}; "
                        "check access and space"
                    )
                    return moved
                moved += amount
                available -= amount
                remaining_limit -= amount
                if needed_resource is not None:
                    needs[needed_resource] -= amount
                if self._stop_event.wait(0.3):
                    break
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
