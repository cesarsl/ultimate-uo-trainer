"""Recipe materials, refill capacity and log conversion."""

from __future__ import annotations

from stealth import (
    Backpack,
    CancelTarget,
    GetColor,
    GetParent,
    GetQuantity,
    GetType,
    IsContainer,
    TargetToObject,
    UseObject,
    WaitForTarget,
)

from logger import log_event, logger
from packages.client import character, inventory, poll_until, wood
from packages.client.inventory import (
    count_units,
    equipped,
    find_ids,
    matches,
    move_stack,
    stacks,
)

from . import materials
from .materials import (
    BOARD_TYPES,
    FISH_CUTTER_TYPES,
    FISH_TYPES,
    LOG_CUTTER_TYPES,
    LOG_TYPES,
    RAW_FISH_STEAK_TYPE,
)


def _units_that_fit(room: float, unit_weight: float) -> int:
    """Allow for rounding when decimal weights fill the remaining space."""
    return int((max(0.0, room) + 1e-9) / unit_weight)


class ResourceRefill:
    """Plan and retrieve materials for the active recipe."""

    def _resource_hue(self, item_type: int) -> int | None:
        """Return the only hue a recipe accepts, or None when any hue works."""
        return self._RESOURCE_HUES.get(
            item_type, materials.PLAIN_MATERIAL_HUES.get(item_type)
        )

    def _resource_stacks(self, container, resource_types):
        """Find usable stacks of each material, filtering hue where it matters."""
        any_hue = []
        for item_type in resource_types:
            hue = self._RESOURCE_HUES.get(item_type)
            if hue is None:
                any_hue.append(item_type)
            else:
                # Stealth filters by hue only one graphic at a time.
                yield from stacks(container, (item_type,), hue=hue)
        for stack in stacks(container, any_hue):
            hue = materials.PLAIN_MATERIAL_HUES.get(stack.graphic)
            if hue is None or GetColor(stack.serial) == hue:
                yield stack

    def _count_units(self, container: int, item_type: int) -> int:
        """Count the units of one material that a recipe can consume."""
        hue = self._resource_hue(item_type)
        if hue is None:
            return count_units(container, item_type)
        return count_units(container, item_type, hue=hue)

    def _short_of_materials(self, recipe) -> bool:
        """Whether the backpack lacks a material for one craft of the recipe."""
        needs = {}
        for graphic, amount in recipe.resource_amounts:
            accepted = (graphic, *self._RESOURCE_ALIASES.get(graphic, ()))
            needs[accepted] = needs.get(accepted, 0) + amount
        return any(
            self._usable_units(Backpack(), accepted, amount) < amount
            for accepted, amount in needs.items()
        )

    def _usable_units(self, container: int, accepted, amount: int) -> int:
        """Count what the server can combine towards one requirement.

        ServUO adds up the interchangeable forms in CraftItem.ItemTypesTable,
        but only within one hue (CraftItem.CheckHueGrouping). Only cloth is
        accepted in several hues; the other materials count a single hue.
        """
        flipped = materials.FLIPPED_MATERIAL_TYPES
        if not set(accepted).isdisjoint(materials.CLOTH_TYPES):
            graphics = (*accepted, *(flipped[g] for g in accepted if g in flipped))
            by_hue = {}
            for stack in self._resource_stacks(container, graphics):
                hue = GetColor(stack.serial)
                by_hue[hue] = by_hue.get(hue, 0) + stack.quantity
            return max(by_hue.values(), default=0)

        total = sum(self._count_units(container, graphic) for graphic in accepted)
        for graphic in accepted:
            if total >= amount or graphic not in flipped:
                continue
            total += count_units(
                container, flipped[graphic], hue=self._resource_hue(graphic)
            )
        return total

    def _source_container(self) -> int:
        """Return the selected supply container, or 0 when it cannot be searched."""
        source = self._resource_container_id
        if not source or source == Backpack() or not IsContainer(source):
            return 0
        return source

    def _search_source(self, find):
        """Search the supply container, opening it once if nothing is visible.

        Stealth may not have received the contents yet. Callers must recheck
        the session after an empty result, since Stop also ends the search.
        """
        source = self._source_container()
        if not source:
            return None
        found = find(source)
        if found or not self._can_act():
            return found
        UseObject(source)
        for _ in range(4):
            if self._stop_event.wait(0.25) or not self._can_act():
                return None
            found = find(source)
            if found:
                break
        return found

    def _has_fetch_room(self, label: str) -> bool:
        """Apply the deposit limits before adding one more item to the backpack."""
        for retry in (False, True):
            weight_limit = character.max_weight() * materials.WEIGHT_LIMIT_RATIO
            if (
                self._backpack_item_count() < materials.BACKPACK_ITEM_LIMIT
                and (weight_limit <= 0 or character.weight() < weight_limit)
            ):
                return True
            if retry or not (self._pending_outputs and self._output_container_id):
                break
            if not self._deposit_if_needed(force=True):
                return False
        self._stop_crafting(f"clear backpack space before fetching a {label}")
        return False

    def _fetch_item(self, find, label: str) -> int:
        """Use a backpack item first, then move one from the supply container."""
        backpack = Backpack()
        serial = find(backpack)
        if serial:
            return serial
        serial = self._search_source(find)
        if (
            not serial
            or self._stop_event.is_set()
            or not self._has_fetch_room(label)
        ):
            return 0
        if inventory.move_stack(
            serial,
            max(1, int(GetQuantity(serial))),
            backpack,
            stop_event=self._stop_event,
            can_act=self._can_act,
        ):
            return serial
        if not self._stop_event.is_set():
            self._stop_crafting(f"could not confirm {label} transfer 0x{serial:X}")
        return 0

    @staticmethod
    def _inside_backpack(container_id: int) -> bool:
        """Whether a selected source is the backpack or one of its bags."""
        backpack = Backpack()
        current = container_id
        seen = set()
        while current and current not in seen:
            if current == backpack:
                return True
            seen.add(current)
            try:
                current = int(GetParent(current))
            except ConnectionError:
                raise
            except (
                AttributeError,
                KeyError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
            ):
                return False
        return False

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
        """Count usable items without changing or adopting them."""
        return sum(
            stack.quantity
            for stack in self._resource_stacks(Backpack(), tuple(item_types))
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
        return wood.convert_logs(
            log_types,
            axe_id,
            skill=self._skill,
            stop_event=self._stop_event,
            can_act=self._can_act,
            count=self._count_backpack_resources,
            use_object=UseObject,
            wait_for_target=WaitForTarget,
        )

    def _find_fish_cutting_tool(self) -> int:
        """Find a ServUO bladed item in hand or in the backpack."""
        held = equipped(FISH_CUTTER_TYPES)
        if held:
            return held
        candidates = find_ids(Backpack(), FISH_CUTTER_TYPES, include_first=True)
        return next(
            (item for item in candidates if matches(item, FISH_CUTTER_TYPES)), 0
        )

    def _cut_backpack_fish(self, max_fish: int | None = None) -> bool:
        """Carve a safely sized whole-fish stack into raw fish steaks."""
        fish_stacks = list(stacks(Backpack(), FISH_TYPES, hue=0))
        if not fish_stacks:
            return True
        if (
            max_fish is not None
            and sum(stack.quantity for stack in fish_stacks) > max_fish
        ):
            self._stop_crafting(
                "whole fish stack is too large to carve safely; select a bank "
                "or resource container so the trainer can split it"
            )
            return False
        cutter = self._find_fish_cutting_tool()
        if not cutter:
            self._stop_crafting(
                "whole fish found; put a dagger or knife in the backpack"
            )
            return False

        for stack in fish_stacks:
            if self._stop_event.is_set():
                return False
            fish_before = self._count_units(Backpack(), stack.graphic)
            steaks_before = count_units(Backpack(), RAW_FISH_STEAK_TYPE)
            if not self._can_act():
                return False
            CancelTarget()
            UseObject(cutter)
            if not WaitForTarget(2000):
                CancelTarget()
                self._stop_crafting("dagger did not offer a fish-cutting target")
                return False
            if not self._can_act():
                CancelTarget()
                return False
            TargetToObject(stack.serial)

            def carved(
                graphic=stack.graphic,
                fish_before=fish_before,
                steaks_before=steaks_before,
            ):
                """Return (consumed, steaks_gained) once carving updates pack."""
                fish_after = self._count_units(Backpack(), graphic)
                steaks_after = count_units(Backpack(), RAW_FISH_STEAK_TYPE)
                consumed = fish_before - fish_after
                steaks_gained = steaks_after - steaks_before
                if consumed > 0 and steaks_gained >= consumed * 4:
                    return consumed, steaks_gained
                return None

            result = poll_until(
                carved,
                polls=10,
                interval=0.2,
                stop_event=self._stop_event,
                can_act=self._can_act,
            )
            if result is None:
                if not self._stop_event.is_set() and self._can_act():
                    fish_after = self._count_units(Backpack(), stack.graphic)
                    steaks_after = count_units(Backpack(), RAW_FISH_STEAK_TYPE)
                    logger.warning(
                        "%s: could not verify fish carving (%d fish, %d steaks)",
                        self._skill,
                        fish_before - fish_after,
                        steaks_after - steaks_before,
                    )
                    self._stop_crafting(
                        "fish cutting was not confirmed; check the backpack"
                    )
                return False
            consumed, steaks_gained = result
            log_event(
                "craft.fish_cut",
                "%s: carved %d fish into %d raw fish steaks",
                self._skill,
                consumed,
                steaks_gained,
                fish=consumed,
                raw_fish_steaks=steaks_gained,
            )
        return True

    def _cooking_resource_room(
        self,
        unit_weight: float,
        ratio: float = materials.REFILL_LIMIT_RATIO,
    ) -> int:
        """Return a safe batch size, depositing tracked outputs if needed."""
        max_weight = character.max_weight()
        if max_weight <= 0:
            return materials.RESOURCE_REFILL_LIMIT
        room = max_weight * ratio - character.weight()
        amount = _units_that_fit(room, unit_weight)
        if amount <= 0 and self._pending_outputs and self._output_container_id:
            if not self._deposit_if_needed(force=True):
                return 0
            room = max_weight * ratio - character.weight()
            amount = _units_that_fit(room, unit_weight)
        return amount

    def _clear_cooking_output_backlog(self, recipe) -> bool:
        """Move pre-existing Cooking products out when they block refill room."""
        session_start = self._time_start
        if getattr(self, "_cooking_backlog_session", None) == session_start:
            return True

        outputs = tuple(recipe.output_types)
        existing = list(stacks(Backpack(), outputs))
        if not existing:
            self._cooking_backlog_session = session_start
            return True

        max_weight = character.max_weight()
        if (
            max_weight <= 0
            or character.weight() < max_weight * materials.RESOURCE_REFILL_TARGET_RATIO
        ):
            return True

        destination = self._output_container_id
        if not destination or destination == Backpack():
            return True
        if not IsContainer(destination):
            self._stop_crafting("output container is no longer valid")
            return False

        quantity = sum(stack.quantity for stack in existing)
        log_event(
            "craft.output_backlog",
            "%s: moving %d existing products out of the backpack before refill",
            self._skill,
            quantity,
            quantity=quantity,
            graphics=[hex(stack.graphic) for stack in existing],
            container=hex(destination),
            weight=character.weight(),
            max_weight=max_weight,
        )
        for stack in existing:
            if not move_stack(
                stack.serial,
                stack.quantity,
                destination,
                graphic=stack.graphic,
                stop_event=self._stop_event,
                can_act=self._can_act,
            ):
                if not self._stop_event.is_set():
                    self._stop_crafting(
                        "could not move old Cooking products to the output container"
                    )
                return False
        self._cooking_backlog_session = session_start
        return True

    def _prepare_cooking_resources(self, recipe) -> bool:
        """Keep Cooking supplied with steaks, carving whole fish when needed."""
        if not self._clear_cooking_output_backlog(recipe):
            return False

        required = sum(
            amount
            for graphic, amount in recipe.resource_amounts
            if graphic == RAW_FISH_STEAK_TYPE
        )
        if required <= 0:
            return True

        steaks = count_units(Backpack(), RAW_FISH_STEAK_TYPE)
        if steaks >= required:
            return True

        source = self._resource_container_id
        backpack = Backpack()
        source_is_external = bool(source and not self._inside_backpack(source))
        if source_is_external and IsContainer(source):
            # Isolate a small batch in the backpack before carving. ServUO's
            # fish carve consumes whole fish stacks and can yield up to 60,000
            # steaks at once, so a large stack must be split in storage first.
            for stack in list(stacks(backpack, FISH_TYPES, hue=0)):
                if not move_stack(
                    stack.serial,
                    stack.quantity,
                    source,
                    graphic=stack.graphic,
                    stop_event=self._stop_event,
                    can_act=self._can_act,
                ):
                    if not self._stop_event.is_set():
                        self._stop_crafting(
                            "could not stage whole fish in the selected resource "
                            "container; check the bank and backpack"
                        )
                    return False

        max_weight = character.max_weight()
        if max_weight > 0:
            target_room = max_weight * materials.RESOURCE_REFILL_TARGET_RATIO
            room = target_room - character.weight()
            if room <= 0:
                room = max_weight * materials.REFILL_LIMIT_RATIO - character.weight()
            if room <= 0 and self._pending_outputs and self._output_container_id:
                if not self._deposit_if_needed(force=True):
                    return False
                room = max_weight * materials.REFILL_LIMIT_RATIO - character.weight()
            target_steaks = max(
                required,
                _units_that_fit(
                    max(0.0, room), materials.unit_weight(RAW_FISH_STEAK_TYPE)
                ),
            )
        else:
            target_steaks = max(required, materials.RESOURCE_REFILL_LIMIT)
        target_steaks = min(60000, target_steaks)
        log_event(
            "craft.cooking_capacity",
            "%s: weight %.1f/%.1f; targeting %d raw fish steaks",
            self._skill,
            character.weight(),
            max_weight,
            target_steaks,
            weight=character.weight(),
            max_weight=max_weight,
            target_steaks=target_steaks,
        )

        if source_is_external and IsContainer(source):
            source_items = self._search_source(
                lambda container: [
                    *stacks(container, (RAW_FISH_STEAK_TYPE,)),
                    *stacks(container, FISH_TYPES, hue=0),
                ]
            )
            if not source_items and (self._stop_event.is_set() or not self._can_act()):
                return False
            source_items = source_items or []
            if source_items:
                quantities = {}
                for stack in source_items:
                    quantities[stack.graphic] = (
                        quantities.get(stack.graphic, 0) + stack.quantity
                    )
                log_event(
                    "craft.stock",
                    "%s: cooking supplies in 0x%X: %s",
                    self._skill,
                    source,
                    {hex(graphic): amount for graphic, amount in quantities.items()},
                    container=hex(source),
                    quantities={
                        hex(graphic): amount for graphic, amount in quantities.items()
                    },
                )

            if (
                any(stack.graphic in FISH_TYPES for stack in source_items)
                and not self._find_fish_cutting_tool()
            ):
                self._stop_crafting(
                    "whole fish found; put a dagger or knife in the backpack"
                )
                return False

            steak_need = max(
                0, target_steaks - count_units(backpack, RAW_FISH_STEAK_TYPE)
            )
            steak_room = self._cooking_resource_room(
                materials.unit_weight(RAW_FISH_STEAK_TYPE)
            )
            for stack in list(stacks(source, (RAW_FISH_STEAK_TYPE,))):
                if steak_need <= 0 or steak_room <= 0:
                    break
                amount = min(stack.quantity, steak_need, steak_room)
                if not move_stack(
                    stack.serial,
                    amount,
                    backpack,
                    graphic=RAW_FISH_STEAK_TYPE,
                    stop_event=self._stop_event,
                    can_act=self._can_act,
                ):
                    if not self._stop_event.is_set():
                        self._stop_crafting(
                            "could not move raw fish steaks to the backpack"
                        )
                    return False
                steak_need -= amount
                steak_room -= amount

            remaining_steaks = target_steaks - count_units(
                backpack, RAW_FISH_STEAK_TYPE
            )
            for fish_type in FISH_TYPES:
                while remaining_steaks > 0 and not self._stop_event.is_set():
                    fish_room = self._cooking_resource_room(
                        1.0, materials.WEIGHT_LIMIT_RATIO
                    )
                    fish_needed = (remaining_steaks + 3) // 4
                    stack = next(stacks(source, (fish_type,), hue=0), None)
                    if stack is None or fish_room <= 0:
                        break
                    amount = min(stack.quantity, fish_needed, fish_room)
                    if not move_stack(
                        stack.serial,
                        amount,
                        backpack,
                        graphic=fish_type,
                        stop_event=self._stop_event,
                        can_act=self._can_act,
                    ):
                        if not self._stop_event.is_set():
                            self._stop_crafting(
                                "could not move whole fish to the backpack"
                            )
                        return False
                    if not self._cut_backpack_fish(min(15000, amount)):
                        return False
                    remaining_steaks = target_steaks - count_units(
                        backpack, RAW_FISH_STEAK_TYPE
                    )

        elif count_units(backpack, RAW_FISH_STEAK_TYPE) < required:
            # A small fish stack already in the backpack can be carved directly.
            safe_fish = min(
                15000,
                self._cooking_resource_room(1.0, materials.WEIGHT_LIMIT_RATIO),
            )
            if self._count_backpack_resources(
                FISH_TYPES
            ) and not self._cut_backpack_fish(safe_fish):
                return False

        steaks = count_units(backpack, RAW_FISH_STEAK_TYPE)
        if steaks < required:
            remaining_fish = 0
            if source_is_external and IsContainer(source):
                for stack in (
                    *stacks(source, (RAW_FISH_STEAK_TYPE,)),
                    *stacks(source, FISH_TYPES, hue=0),
                ):
                    remaining_fish += (
                        stack.quantity
                        if stack.graphic == RAW_FISH_STEAK_TYPE
                        else stack.quantity * 4
                    )
            if steaks + remaining_fish >= required:
                self._stop_crafting(
                    "not enough backpack room for the next fish batch; deposit "
                    "crafted items or clear backpack space"
                )
                return False
            self._stop_crafting(
                "out of raw fish steaks or whole fish; check the selected resource "
                "container and backpack"
            )
            return False
        if steaks < target_steaks and source_is_external:
            logger.info(
                "%s: loaded %d raw fish steaks; next refill will continue from storage",
                self._skill,
                steaks,
            )
        return True

    def _refill_capacity(self, max_weight: float, weight_per_craft: float) -> int:
        """Clear tracked products before sizing the next batch."""
        if weight_per_craft <= 0:
            return 0
        target = max_weight * materials.RESOURCE_REFILL_TARGET_RATIO
        current = character.weight()
        crafts = _units_that_fit(target - current, weight_per_craft)
        if self._pending_outputs and (self._output_container_id or not crafts):
            if not self._deposit_if_needed(force=True):
                return 0
            current = character.weight()
            crafts = _units_that_fit(target - current, weight_per_craft)
        if not crafts:
            # A heavy backpack can still hold a batch below the deposit threshold.
            target = max_weight * materials.REFILL_LIMIT_RATIO
            crafts = _units_that_fit(target - current, weight_per_craft)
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
                f"free to {materials.REFILL_LIMIT_RATIO:.0%} limit; "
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

        source_items = self._search_source(
            lambda container: list(self._resource_stacks(container, resource_types))
        )
        if self._stop_event.is_set() or (not source_items and not self._can_act()):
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
        primary = {}
        weight = 0.0
        for graphic, amount in requirements:
            accepted = frozenset((graphic, *self._RESOURCE_ALIASES.get(graphic, ())))
            needs[accepted] = needs.get(accepted, 0) + amount
            primary.setdefault(accepted, graphic)
            candidates = accepted.intersection(stock) or accepted
            weight += amount * max(
                materials.unit_weight(BOARD_TYPES[0] if item in convertible else item)
                for item in candidates
            )
        crafts = self._refill_capacity(max_weight, weight) if max_weight > 0 else 10
        if (
            self._skill in ("Alchemy", "Imbuing", "Inscription") or len(needs) > 1
        ) and crafts:
            # Account for returned bottles and unused materials across recipes.
            # Limit the batch to the scarcest ingredient before moving stacks.
            backpack = Backpack()
            held = {}
            for accepted, amount in needs.items():
                backpack_units = sum(
                    self._count_units(backpack, g) for g in accepted
                )
                held[accepted] = backpack_units
                available = backpack_units + sum(stock.get(g, 0) for g in accepted)
                if available < amount:
                    graphic = primary[accepted]
                    name = materials.INGREDIENT_NAMES.get(
                        graphic, f"material 0x{graphic:04X}"
                    )
                    self._stop_crafting(f"out of {name}; check resource container")
                    return {}
                crafts = min(crafts, available // amount)
            return {
                accepted: amount * crafts - held[accepted]
                for accepted, amount in needs.items()
                if amount * crafts > held[accepted]
            }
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
            else:
                remaining_limit = max(remaining_limit, sum(needs.values()))

        moved = 0
        attempted_types = set()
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
                stack = next(
                    self._resource_stacks(self._resource_container_id, (item_type,)),
                    None,
                )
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
                        ratio = materials.REFILL_LIMIT_RATIO
                    room = max_weight * ratio - character.weight()
                    amount = min(amount, _units_that_fit(room, unit_weight))
                if amount <= 0:
                    break

                attempted_types.add(item_type)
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
                    break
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
        if attempted_types:
            # Refill materials may share graphics with a recipe product. Take a
            # baseline-only snapshot, even after an unconfirmed move, so their
            # arrival cannot become output.
            overlap = tuple(
                item_type
                for item_type in attempted_types
                if item_type in self._OUTPUT_TYPES
                or item_type in self._last_output_types
            )
            if overlap:
                self._refresh_outputs(
                    (),
                    baseline_types=tuple(
                        dict.fromkeys((*self._last_output_types, *overlap))
                    ),
                )
        return moved
