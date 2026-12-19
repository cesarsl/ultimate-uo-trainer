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

from . import materials


class OutputTracking:
    """Track only increases in active recipe products during this run."""

    def _inventory_snapshot(self, output_types):
        """Scan each requested or still-pending graphic once."""
        tracked = (self._observed_outputs[key][0] for key in self._pending_outputs)
        item_types = dict.fromkeys((*output_types, *tracked))
        snapshot = {}
        scan_results = []
        backpack = Backpack()
        for item_type in item_types:
            if item_type not in self._OUTPUT_TYPES:
                continue
            found_items = []
            for item_id in find_ids(backpack, (item_type,)):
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

    def _refresh_outputs(self, crafted_types, *, baseline_types=()) -> None:
        """Credit growth only for possible products and retire missing serials."""
        snapshot = self._inventory_snapshot((*crafted_types, *baseline_types))
        pending = {}
        for serial, (graphic, quantity) in snapshot.items():
            old_graphic, previous = self._observed_outputs.get(serial, (graphic, 0))
            amount = self._pending_outputs.get(serial, 0)
            if old_graphic != graphic:
                previous = amount = 0

            # Count losses against our production first to protect existing stock.
            delta = quantity - previous
            if delta < 0 or graphic in crafted_types:
                amount += delta
            if amount > 0:
                pending[serial] = amount

        self._observed_outputs = snapshot
        self._pending_outputs = pending

    def _record_crafted_outputs(self, output_types) -> None:
        """Allow the previous recipe's last product through the first new craft."""
        self._refresh_outputs((*self._last_output_types, *output_types))
        self._last_output_types = tuple(output_types)
        self._deposit_if_needed()

    def _on_skill_cap(self) -> None:
        """Include the final craft even if its inventory update follows the gain."""
        if not self._output_container_id or not (
            self._pending_outputs or self._last_output_types
        ):
            return
        self._set_status(f"{self._skill} reached cap; checking final output")
        if self._stop_event.wait(1.5) or not self._can_act():
            return
        self._refresh_outputs(self._last_output_types)
        if self._pending_outputs:
            self._set_status(f"{self._skill} reached cap; depositing crafted items")
            self._deposit_pending_outputs()

    def _backpack_item_count(self) -> int:
        """Count distinct items in the backpack, including nested containers."""
        return len(find_ids(Backpack()))

    def _deposit_if_needed(self, force: bool = False) -> bool:
        """Deposit tracked crafted quantities at the weight or item-count limit."""
        if self._stop_event.is_set():
            return False
        weight_limit = character.max_weight() * materials.WEIGHT_LIMIT_RATIO
        item_limit = materials.BACKPACK_ITEM_LIMIT
        overweight = weight_limit > 0 and character.weight() >= weight_limit
        check_items = not force and not overweight
        if check_items and (
            not self._pending_outputs or self._backpack_item_count() < item_limit
        ):
            return False

        if not self._output_container_id:
            self._stop_crafting(
                "backpack needs space; clear it and select an output container"
            )
            return False
        self._refresh_outputs(self._last_output_types)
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
        if weight_limit > 0 and character.weight() >= weight_limit:
            self._set_status(
                f"{self._skill}: deposited products. Weight is still at or above "
                f"{materials.WEIGHT_LIMIT_RATIO:.0%} of capacity."
            )
        elif check_items and self._backpack_item_count() >= item_limit:
            self._set_status(
                f"{self._skill}: deposited products. Backpack still holds "
                f"at least {item_limit} items."
            )
        return True

    def _deposit_pending_outputs(self) -> bool:
        """Move only confirmed production, stopping on the first uncertain move."""
        if not IsContainer(self._output_container_id):
            self._stop_crafting("output container is no longer valid")
            return False
        split_stack = False
        for item_id, amount in list(self._pending_outputs.items()):
            if self._stop_event.is_set():
                return False
            graphic, quantity = self._observed_outputs[item_id]
            if not move_stack(
                item_id,
                amount,
                self._output_container_id,
                graphic=graphic,
                stop_event=self._stop_event,
                can_act=self._can_act,
            ):
                if not self._stop_event.is_set():
                    self._stop_crafting(
                        f"could not confirm deposit of crafted item 0x{item_id:X}"
                    )
                return False
            del self._pending_outputs[item_id]
            if amount < quantity:
                split_stack = True

        # ServUO can assign the remainder a new serial. Treat it as existing
        # stock before crediting any more products of the active recipe.
        if split_stack:
            self._refresh_outputs((), baseline_types=self._last_output_types)
        return True
