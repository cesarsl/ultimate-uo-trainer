"""Crafted output accounting and deposits."""

from stealth import (
    Backpack,
    GetQuantity,
    GetType,
    IsContainer,
)

from logger import logger
from packages.client import character
from packages.client.inventory import find_ids, move_stack

from .materials import WEIGHT_LIMIT_RATIO


class OutputTracking:
    """Track only increases in active recipe products during this run."""

    def _inventory_snapshot(self, output_types=None):
        """Snapshot exact output graphics in the backpack."""
        requested_types = list(
            self._OUTPUT_TYPES if output_types is None else output_types
        )
        requested_types.extend(
            item_type for item_type, _ in self._observed_outputs.values()
        )
        item_types = tuple(
            dict.fromkeys(
                item_type
                for item_type in requested_types
                if item_type in self._OUTPUT_TYPES
            )
        )
        if not item_types:
            return {}

        snapshot = {}
        scan_results = []
        for item_type in item_types:
            found_items = []
            for item_id in find_ids(Backpack(), (item_type,)):
                found_type = int(GetType(item_id))
                found_items.append((int(item_id), found_type))
                if found_type == item_type:
                    snapshot[int(item_id)] = (
                        found_type,
                        int(GetQuantity(item_id)),
                    )
            scan_results.append((item_type, tuple(found_items)))
        self._last_output_scan = tuple(scan_results)
        return snapshot

    def _output_scan_diagnostic(self) -> str:
        """Summarize output-specific and wildcard backpack searches."""

        def describe(items):
            """Format serial and graphic pairs for the scan log."""
            return (
                ",".join(
                    f"0x{item_id:08X}/0x{found_type:04X}"
                    for item_id, found_type in items
                )
                or "none"
            )

        exact = (
            "; ".join(
                f"0x{item_type:04X}={describe(found_items)}"
                for item_type, found_items in self._last_output_scan
            )
            or "no exact searches"
        )
        try:
            item_ids = find_ids(Backpack())
            output_items = []
            for item_id in item_ids:
                if not item_id:
                    continue
                item_type = int(GetType(item_id))
                if item_type in self._OUTPUT_TYPES:
                    output_items.append((item_id, item_type))
            wildcard = f"items={len(item_ids)}; outputs={describe(output_items)}"
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
            wildcard = f"error={exc}"
        return f"expected={self._OUTPUT_TYPES}; exact=[{exact}]; wildcard=[{wildcard}]"

    def _reconcile_outputs(self, snapshot) -> None:
        """Discard any tracked quantities that may have left the backpack."""
        for item_id, pending in list(self._pending_outputs.items()):
            old_type, old_quantity = self._observed_outputs.get(item_id, (0, 0))
            item_type, quantity = snapshot.get(item_id, (0, 0))
            pending -= max(0, old_quantity - quantity)
            if item_type == old_type and quantity > 0 and pending > 0:
                self._pending_outputs[item_id] = min(pending, quantity)
            else:
                del self._pending_outputs[item_id]
        self._observed_outputs = snapshot

    def _observe_output_snapshot(self, snapshot, crafted_types=()) -> None:
        """Track output changes, including items reported after the craft scan."""
        previous = self._observed_outputs
        self._reconcile_outputs(snapshot)
        for item_id, (item_type, quantity) in snapshot.items():
            if item_type not in crafted_types:
                continue
            old_type, old_quantity = previous.get(item_id, (item_type, 0))
            increase = quantity - old_quantity if old_type == item_type else quantity
            if increase > 0:
                self._pending_outputs[item_id] = (
                    self._pending_outputs.get(item_id, 0) + increase
                )

    def _record_crafted_outputs(self, before, output_types):
        """Track observed increases only for the active recipe's products."""
        self._observe_output_snapshot(before, self._last_output_types)
        after = self._inventory_snapshot(output_types)
        self._observe_output_snapshot(after, output_types)
        self._last_output_types = tuple(output_types)
        self._deposit_outputs_if_overweight()

    def _on_skill_cap(self) -> None:
        """Include the final craft even if its inventory update follows the gain."""
        if not self._output_container_id or not (
            self._pending_outputs or self._last_output_types
        ):
            return
        self._set_status(f"{self._skill} reached cap; checking final output")
        if self._stop_event.wait(1.5):
            return
        self._observe_output_snapshot(
            self._inventory_snapshot(self._last_output_types), self._last_output_types
        )
        if self._pending_outputs:
            self._set_status(f"{self._skill} reached cap; depositing crafted items")
            self._deposit_pending_outputs()

    def _deposit_outputs_if_overweight(self, force: bool = False) -> bool:
        """Deposit tracked crafted quantities at the weight or capacity limit."""
        if self._stop_event.is_set():
            return False
        max_weight = character.max_weight()
        if not force and (
            max_weight <= 0 or character.weight() < max_weight * WEIGHT_LIMIT_RATIO
        ):
            return False

        if not self._output_container_id:
            self._stop_crafting(
                "backpack needs space; clear it and select an output container"
            )
            return False
        tracked_types = tuple(
            item_type for item_type, _ in self._observed_outputs.values()
        )
        self._observe_output_snapshot(
            self._inventory_snapshot(tracked_types),
            self._last_output_types,
        )
        if not self._pending_outputs:
            logger.warning(
                "%s: output scan diagnostic: %s",
                self._skill,
                self._output_scan_diagnostic(),
            )
            self._stop_crafting(
                "no tracked crafted items to deposit; clear space manually"
            )
            return False

        if not self._deposit_pending_outputs():
            return False
        if max_weight > 0 and character.weight() >= max_weight * WEIGHT_LIMIT_RATIO:
            self._set_status(
                f"{self._skill}: crafted items deposited; backpack remains at 80%"
            )
        return True

    def _deposit_pending_outputs(self) -> bool:
        """Move only confirmed production, stopping on the first uncertain move."""
        if not IsContainer(self._output_container_id):
            self._stop_crafting("output container is no longer valid")
            return False
        for item_id, amount in list(self._pending_outputs.items()):
            if self._stop_event.is_set():
                return False
            graphic, _ = self._observed_outputs[item_id]
            if not move_stack(
                item_id,
                amount,
                self._output_container_id,
                graphic=graphic,
                stop_event=self._stop_event,
            ):
                if not self._stop_event.is_set():
                    self._stop_crafting(
                        f"could not confirm deposit of crafted item 0x{item_id:X}"
                    )
                return False
            self._pending_outputs.pop(item_id, None)

        return True
