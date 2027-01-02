"""Crafted output accounting and deposits."""

from time import monotonic

from stealth import (
    Backpack,
    CancelTarget,
    GetParent,
    GetQuantity,
    GetTooltipRec,
    GetType,
    IsContainer,
    TargetToObject,
    UseObject,
    WaitForTarget,
)

from logger import logger
from packages.client import character, inventory
from packages.client.inventory import (
    SCAN_CONFIRM_SECONDS,
    count_units,
    find_first,
    find_ids,
    move_stack,
)

from . import materials

_CRAFTED_MAP_CLILOCS = frozenset((1015230, 1015231, 1015232, 1015233))
_MAP_GRAPHIC = 0x14EC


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
        except ConnectionError:
            raise
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
            wildcard = f"error={exc}"
        return f"expected={self._OUTPUT_TYPES}; exact=[{exact}]; wildcard=[{wildcard}]"

    def _refresh_outputs(self, crafted_types, *, baseline_types=()) -> None:
        """Credit growth only for possible products and retire missing serials."""
        tracked = (self._observed_outputs[key][0] for key in self._pending_outputs)
        scanned_types = frozenset(
            item_type
            for item_type in (*crafted_types, *baseline_types, *tracked)
            if item_type in self._OUTPUT_TYPES
        )
        snapshot = self._inventory_snapshot((*crafted_types, *baseline_types))
        pending = {}
        now = monotonic()
        next_lower_scans = {}

        def confirmed(serial):
            """Require a second lower scan, separated in time from the first."""
            first = self._lower_output_scans.get(serial, now)
            if now - first >= SCAN_CONFIRM_SECONDS:
                return True
            next_lower_scans[serial] = first
            return False

        for serial, (graphic, quantity) in list(snapshot.items()):
            returned = self._retired_outputs.pop(serial, (graphic, 0))
            old_graphic, previous = self._observed_outputs.get(serial, returned)
            amount = self._pending_outputs.get(serial, 0)
            if old_graphic != graphic:
                previous = amount = 0

            if quantity < previous and not confirmed(serial):
                quantity = previous
                snapshot[serial] = (graphic, previous)

            # Count losses against our production first to protect existing stock.
            delta = quantity - previous
            is_non_product = self._is_non_product_input(serial, graphic)
            if delta > 0 and graphic in crafted_types and not is_non_product:
                self._craft_stats.observe_product(graphic)
            if delta < 0 or (graphic in crafted_types and not is_non_product):
                amount += delta
            if amount > 0:
                pending[serial] = amount

        # Missing serials need two separated scans before they are retired.
        for serial, previous in self._observed_outputs.items():
            if serial in snapshot or previous[0] not in scanned_types:
                continue
            if confirmed(serial):
                self._retired_outputs[serial] = previous
            else:
                snapshot[serial] = previous
                if self._pending_outputs.get(serial, 0) > 0:
                    pending[serial] = self._pending_outputs[serial]

        self._observed_outputs = snapshot
        self._pending_outputs = pending
        self._lower_output_scans = next_lower_scans

    def _is_non_product_input(self, serial: int, graphic: int) -> bool:
        """Exclude non-crafted items that share an output graphic (e.g. blank maps)."""
        if self._skill != "Cartography" or graphic != _MAP_GRAPHIC:
            return False
        try:
            records = GetTooltipRec(serial) or ()
        except ConnectionError:
            raise
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            return False
        if not records:
            return False
        for row in records:
            try:
                cliloc_id = int(
                    row.get("Cliloc_ID", 0)
                    if isinstance(row, dict)
                    else getattr(row, "Cliloc_ID", 0)
                )
            except (TypeError, ValueError):
                continue
            if cliloc_id in _CRAFTED_MAP_CLILOCS:
                return False
        return True

    def _record_crafted_outputs(self, output_types) -> None:
        """Allow the previous recipe's last product through the first new craft."""
        self._refresh_outputs((*self._last_output_types, *output_types))
        self._last_output_types = tuple(output_types)
        self._deposit_if_needed()

    def _on_skill_cap(self) -> None:
        """Include the final craft even if its inventory update follows the gain."""
        if (
            not self._pending_outputs
            and not self._last_output_types
            and self._submitted_at is None
        ):
            return
        self._set_running_status(
            f"{self._skill} reached cap; checking final output"
        )
        if self._stop_event.wait(1.5) or not self._can_act():
            return
        self._observe_final_craft()
        if not self._recycle_tailoring():
            return
        if self._output_container_id and self._pending_outputs:
            self._set_running_status(
                f"{self._skill} reached cap; depositing crafted items"
            )
            self._deposit_pending_outputs()

    def _recycle_tailoring(self) -> bool:
        """Cut tracked garments when scissors are present, preserving other items."""
        if self._skill != "Tailoring" or not self._pending_outputs:
            return True
        scissors = find_first((0x0F9F, 0x0F9E))
        if not scissors:
            return True
        for serial, amount in list(self._pending_outputs.items()):
            graphic, quantity = self._observed_outputs[serial]
            if amount != 1 or quantity != 1:
                continue
            recipe = next(r for r in self._RECIPES if graphic in r.output_types)
            material, cost = recipe.resource_amounts[0]
            if not self._cut_garment(scissors, serial, graphic, material, cost // 2):
                if not self._stop_event.is_set():
                    self._stop_crafting(f"could not verify recycling 0x{serial:X}")
                return False
            del self._pending_outputs[serial]
            del self._observed_outputs[serial]
            self._lower_output_scans.pop(serial, None)
            self._craft_stats.recycled[hex(graphic)] += 1
        return True

    def _cut_garment(self, scissors, serial, graphic, material, expected):
        """Verify both garment removal and the returned material before continuing."""
        if not self._can_act():
            return False
        backpack = Backpack()
        before = count_units(backpack, material)
        CancelTarget()
        UseObject(scissors)
        ready = WaitForTarget(2000)
        if not self._can_act():
            return False
        if (
            not ready
            or GetParent(serial) != backpack
            or GetType(serial) != graphic
            or GetQuantity(serial) != 1
        ):
            CancelTarget()
            return False
        TargetToObject(serial)
        for _ in range(15):
            if self._stop_event.wait(0.1) or not self._can_act():
                return False
            if GetParent(serial) == backpack:
                continue
            recovered = count_units(backpack, material) - before
            if recovered >= expected:
                self._craft_stats.recovered[hex(material)] += recovered
                return True
        return False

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

        had_pending = bool(self._pending_outputs)
        if self._output_container_id or self._skill == "Tailoring":
            self._refresh_outputs(self._last_output_types)
            if self._lower_output_scans:
                # Settle a doubtful scan before moving items or giving up.
                if (
                    self._stop_event.wait(SCAN_CONFIRM_SECONDS)
                    or not self._can_act()
                ):
                    return False
                self._refresh_outputs(self._last_output_types)
        if self._pending_outputs and self._skill == "Tailoring":
            if not self._recycle_tailoring():
                return False
            if not self._pending_outputs:
                return True

        if not self._output_container_id:
            self._stop_crafting(
                "backpack needs space; clear it and select an output container"
            )
            return False
        if not self._pending_outputs:
            overweight = weight_limit > 0 and character.weight() >= weight_limit
            if had_pending and not overweight and (
                self._backpack_item_count() < item_limit
            ):
                return True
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
            self._set_running_status(
                f"{self._skill}: deposited products. Weight is still at or above "
                f"{materials.WEIGHT_LIMIT_RATIO:.0%} of capacity."
            )
        elif check_items and self._backpack_item_count() >= item_limit:
            self._set_running_status(
                f"{self._skill}: deposited products. Backpack still holds "
                f"at least {item_limit} items."
            )
        return True

    def _store_item(
        self, serial: int, destination: int, label: str, *, allow_after_stop=False
    ) -> bool:
        """Move one used item out of the backpack, including to a trash barrel."""
        if self._close_event.is_set():
            return False
        if self._stop_event.is_set() and not allow_after_stop:
            return False
        backpack = Backpack()
        if not serial or not destination or destination == backpack:
            return True
        graphic = int(GetType(serial))
        if not graphic or serial not in inventory.find_ids(backpack, (graphic,)):
            return True
        unconfirmed = f"could not confirm storage of {label} 0x{serial:X}"
        if serial in self._attempted_stores:
            problem = unconfirmed
        elif not IsContainer(destination):
            problem = f"container 0x{destination:X} for the {label} is unavailable"
        else:
            self._attempted_stores.add(serial)
            if inventory.move_stack(
                serial,
                1,
                destination,
                graphic=graphic,
                stop_event=self._stop_event,
                can_act=(
                    self._can_finalize_action if allow_after_stop else self._can_act
                ),
                allow_after_stop=allow_after_stop,
            ):
                self._attempted_stores.discard(serial)
                return True
            problem = unconfirmed
        if not self._stop_event.is_set():
            self._stop_crafting(problem)
        elif allow_after_stop and not self._close_event.is_set():
            logger.warning("%s: %s", self._skill, problem)
            self._set_status(f"Stopped; {problem}.")
        return False

    def _deposit_pending_outputs(self, *, allow_after_stop: bool = False) -> bool:
        """Move only confirmed production, stopping on the first uncertain move."""
        if self._close_event.is_set():
            return False
        if not IsContainer(self._output_container_id):
            self._stop_crafting("output container is no longer valid")
            return False
        split_types = []
        for item_id, amount in list(self._pending_outputs.items()):
            if self._close_event.is_set():
                return False
            if self._stop_event.is_set() and not allow_after_stop:
                return False
            if item_id in self._uncertain_output_ids:
                return False
            graphic, quantity = self._observed_outputs[item_id]
            if not move_stack(
                item_id,
                amount,
                self._output_container_id,
                graphic=graphic,
                stop_event=self._stop_event,
                can_act=(
                    self._can_finalize_action if allow_after_stop else self._can_act
                ),
                allow_after_stop=allow_after_stop,
            ):
                self._uncertain_output_ids.add(item_id)
                if not self._stop_event.is_set():
                    self._stop_crafting(
                        f"could not confirm deposit of crafted item 0x{item_id:X}"
                    )
                return False
            self._craft_stats.deposited[hex(graphic)] += amount
            del self._pending_outputs[item_id]
            self._lower_output_scans.pop(item_id, None)
            if amount >= quantity:
                self._retired_outputs[item_id] = self._observed_outputs.pop(item_id)
            else:
                self._observed_outputs[item_id] = (graphic, quantity - amount)
                split_types.append(graphic)

        # ServUO can assign the remainder a new serial. Treat it as existing
        # stock before crediting any more products of the active recipe.
        if split_types:
            self._refresh_outputs(
                (),
                baseline_types=tuple(
                    dict.fromkeys((*self._last_output_types, *split_types))
                ),
            )
        return True
