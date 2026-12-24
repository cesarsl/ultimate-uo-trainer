"""Crafting session lifecycle, tool selection and menu actions."""

from __future__ import annotations

import logging
from time import monotonic, sleep
from typing import ClassVar

from stealth import (
    Backpack,
    UseObject,
    UseSkill,
)

from logger import log_event, logger
from packages.base import BaseSkillTrainer
from packages.client import character, gumps, inventory, journal
from packages.servuo_data import CraftRecipe

from . import materials
from .cartography import (
    TATTERED_BASE_MAPS,
    TATTERED_COMPLETED_MAPS,
    TREASURE_MAP_GRAPHIC,
    level_four_map_state,
    treasure_map_info,
)
from .diagnostics import CraftStats, CraftWatchdog
from .gumps import CraftGump
from .outputs import OutputTracking
from .resources import ResourceRefill

# DefInscription.AddSpell sets these costs by spell circle.
_SCROLL_MANA = {
    "Clumsy": 4,
    "Recall": 11,
    "Mark": 20,
    "Flamestrike": 40,
    "Resurrection": 50,
}

# Skills that check or prepare their own materials before crafting.
_OWN_MATERIAL_CHECKS = ("Cartography", "Cooking", "Imbuing", "Inscription")

# Wait added to the skill's cooldown before a silent craft is given up on.
_RESULT_GRACE = 0.5
# Pause after a finished craft, and the least time between two tool uses.
_SETTLE_SECONDS = 0.3
_TOOL_USE_SPACING = 1.1
# Consecutive times a tool may fail to open its gump before it is retired.
_TOOL_MISS_LIMIT = 3


class CraftingTrainer(ResourceRefill, OutputTracking, BaseSkillTrainer):
    """Base trainer for craft-gump skills with skill-bracket recipe selection."""

    _TOOL_TYPES = ()
    _RESOURCE_TYPES = ()
    _RESOURCE_ALIASES: ClassVar[dict] = {}
    _RESOURCE_HUES: ClassVar[dict] = {}
    _RESOURCE_AMOUNTS = ()
    _OUTPUT_TYPES = ()
    _CONVERT_LOGS_TO_BOARDS = False
    _MIN_TRAINING_SKILL = 0.0
    _MAKE_LAST_BUTTON = 21
    _FINAL_RESULT_SECONDS = 1.6
    _USE_SKILL_TO_OPEN = False
    # Start the next craft as soon as the previous result is known.
    _EARLY_RESULT = True
    _RECIPES: tuple[CraftRecipe, ...] = ()

    def __init__(self, window, skill_name: str, wait_time: float = 2.5) -> None:
        super().__init__(window, skill_name=skill_name, wait_time=wait_time)
        self._recovering_mana = False
        self._next_meditation = 0.0
        self._tool_id = 0
        self._unusable_tool_ids = set()
        self._missed_tool_id = 0
        self._tool_misses = 0
        self._next_cooldown = None
        self._last_bracket = None
        self._resource_container_id = 0
        self._output_container_id = 0
        self._pending_outputs = {}
        self._observed_outputs = {}
        self._uncertain_output_ids = set()
        self._attempted_stores = set()
        self._decoding_map = 0
        self._last_output_types = ()
        self._last_output_scan = ()
        self._cooking_backlog_session = None
        self._gump = CraftGump()
        self._craft_stats = CraftStats()
        self._watchdog = CraftWatchdog()
        self._pending_feedback = None
        self._submitted_at = None

    def _activity(self) -> str:
        if self._recovering_mana:
            return "Recovering mana"
        if self._craft_stats.recipe:
            return f"Crafting {self._craft_stats.recipe}"
        return super()._activity()

    def _update_stats(self) -> None:
        super()._update_stats()
        self._show_craft_summary(self._rate_time)

    def _show_craft_summary(self, now):
        summary = self._craft_stats.summary(now - self._time_start)
        self._window.Element("craft_summary").Update(summary)

    def _session_fields(self, now: float) -> dict:
        return {**super()._session_fields(now), **self._craft_stats.fields()}

    def _find_tool(self) -> int:
        """Find a tool in hand, backpack, or the selected supply container."""
        excluded = self._unusable_tool_ids
        tool_id = inventory.equipped(self._TOOL_TYPES, exclude=excluded)
        if tool_id:
            return tool_id
        return self._fetch_item(
            lambda container: inventory.find_first(
                self._TOOL_TYPES, container=container, exclude=excluded
            ),
            "tool",
        )

    def _replace_tool(self, item_id: int, reason: str) -> bool:
        """Retire a depleted/unresponsive tool and select another one."""
        if item_id:
            self._unusable_tool_ids.add(item_id)
        self._tool_id = self._find_tool()
        if not self._tool_id:
            return False
        logger.info(
            "%s: %s; switching to crafting tool 0x%X",
            self._skill,
            reason,
            self._tool_id,
        )
        self._set_status(f"{self._skill}: switching to replacement crafting tool")
        return True

    def _record_tool_miss(self) -> None:
        """Retire a tool only after it repeatedly fails to open its gump."""
        if self._missed_tool_id != self._tool_id:
            self._missed_tool_id = self._tool_id
            self._tool_misses = 0
        self._tool_misses += 1
        logger.warning(
            "%s: tool 0x%X did not open a crafting gump (%d/%d)",
            self._skill,
            self._tool_id,
            self._tool_misses,
            _TOOL_MISS_LIMIT,
        )
        if self._tool_misses >= _TOOL_MISS_LIMIT:
            self._tool_misses = 0
            self._replace_tool(self._tool_id, "tool did not open a crafting gump")

    def _stop_crafting(self, message: str) -> None:
        logger.warning("%s: %s", self._skill, message)
        self._stop_with_status("crafting", f"{self._skill}: {message}")

    def _can_finalize_action(self) -> bool:
        """Allow stop cleanup only while the original character is selected."""
        current = character.identity()
        return bool(current and current == self.character_id)

    def _select_recipe(self) -> CraftRecipe | None:
        for bracket in self._RECIPES:
            if self._effective < bracket.max_skill:
                if self._effective < bracket.min_skill:
                    self._stop_crafting(
                        f"{bracket.name} needs {bracket.min_skill:.1f} effective skill"
                    )
                    return None
                return bracket
        if self._RECIPES and self._current < self._cap:
            final = self._RECIPES[-1]
            self._stop_crafting(
                f"configured recipes stop checking skill at {final.max_skill:.1f} "
                f"({final.name}); a higher-skill recipe is needed"
            )
            return None
        return None

    def _decode_treasure_map(self):
        """Decode only identifiable fresh maps and store maps decoded by this run."""
        if not self._output_container_id or self._output_container_id == Backpack():
            self._stop_crafting("select an output container for decoded treasure maps")
            return
        if self._last_output_types:
            self._refresh_outputs(self._last_output_types)
            if self._pending_outputs and not self._deposit_pending_outputs():
                return
            self._last_output_types = ()

        def fresh(container):
            """Return the first fresh level 4 map in a container."""
            return next(
                (
                    item
                    for item in inventory.find_ids(container, (TREASURE_MAP_GRAPHIC,))
                    if level_four_map_state(item) == "fresh"
                ),
                0,
            )

        item = self._fetch_item(fresh, "treasure map")
        if self._stop_event.is_set() or not self._can_act():
            return
        if not item:
            self._stop_crafting(
                "no fresh level 4 treasure maps visible in backpack or resources"
            )
            return
        self._set_status("Cartography: decoding treasure map")
        index = journal.high_index()
        self._decoding_map = item
        UseObject(item)
        self._craft_stats.begin("Decode Treasure Map", {})
        if self._stop_event.wait(1.0) or not self._can_act():
            return
        feedback = self._gump._normalize_message(" ".join(journal.lines_since(index)))
        state = level_four_map_state(item)
        if state == "decoded":
            self._craft_stats.record_result("success", ())
            self._store_item(item, self._output_container_id, "decoded map")
        elif state == "fresh" and self._gump._matches(
            feedback, ((503018, "You fail to make anything of the map."),)
        ):
            self._craft_stats.record_result("failed", ())
        else:
            self._stop_crafting("could not confirm treasure map decoding result")
        self._decoding_map = 0

    def _finish_decoding(self) -> None:
        """Store a map whose decoding completed around a manual Stop."""
        serial, self._decoding_map = self._decoding_map, 0
        if not serial:
            return
        sleep(1.0)
        if not self._can_finalize_action():
            return
        if level_four_map_state(serial) == "decoded":
            self._craft_stats.record_result("success", ())
            self._store_item(
                serial,
                self._output_container_id,
                "decoded map",
                allow_after_stop=True,
            )

    def _tattered_map_stock(self, container: int):
        owner = character.name()
        completed = {level: 0 for level in TATTERED_COMPLETED_MAPS}
        other = 0
        unknown = 0
        for item_id in inventory.find_ids(container, (TREASURE_MAP_GRAPHIC,)):
            info = treasure_map_info(item_id, owner)
            if info is False:
                unknown += 1
            elif info is None:
                continue
            else:
                level, completed_by_character = info
                if completed_by_character and level in completed:
                    completed[level] += 1
                else:
                    other += 1
        return completed, other, unknown

    def _prepare_tattered_wall_map(self) -> bool:
        """Stage only one ServUO-valid map batch before crafting a Tattered Wall Map."""
        if TREASURE_MAP_GRAPHIC in self._last_output_types:
            # Treasure maps share an art graphic with crafted Cartography maps.
            # Finish tracking the old products before moving recipe inputs.
            self._refresh_outputs(self._last_output_types)
            if self._pending_outputs:
                if not self._output_container_id:
                    self._stop_crafting(
                        "select an output container before switching to Tattered "
                        "Wall Maps so existing crafted maps can be stored"
                    )
                    return False
                if not self._deposit_pending_outputs():
                    return False
            self._last_output_types = ()

        backpack = Backpack()
        completed, other, unknown = self._tattered_map_stock(backpack)
        if unknown:
            self._stop_crafting(
                "could not identify every map in your backpack; move unrecognized "
                "maps out before Tattered Wall Map training"
            )
            return False
        if any(
            completed[level] > required
            for level, required in TATTERED_COMPLETED_MAPS.items()
        ):
            self._stop_crafting(
                "ServUO consumes every completed level 1, 3, 4 and 5 treasure map "
                "in the backpack; move extra completed maps out before training"
            )
            return False

        missing = {
            level: required - completed[level]
            for level, required in TATTERED_COMPLETED_MAPS.items()
        }
        other_needed = max(0, TATTERED_BASE_MAPS - other)
        if not any(missing.values()) and not other_needed:
            return True

        source = self._resource_container_id
        if not source or source == backpack:
            self._stop_crafting(
                "Tattered Wall Map needs 10 level 1, 5 level 3, 3 level 4 and "
                "1 level 5 treasure map completed by you, plus 19 other treasure "
                "maps; select a resource container with a complete batch"
            )
            return False

        selected = []
        owner = character.name()
        for item_id in inventory.find_ids(source, (TREASURE_MAP_GRAPHIC,)):
            info = treasure_map_info(item_id, owner)
            if info is False or info is None:
                continue
            level, completed_by_character = info
            if completed_by_character and level in missing:
                if missing[level] > 0:
                    selected.append(item_id)
                    missing[level] -= 1
            elif other_needed > 0:
                selected.append(item_id)
                other_needed -= 1
            if not any(missing.values()) and not other_needed:
                break

        if any(missing.values()) or other_needed:
            self._stop_crafting(
                "resource container lacks a full Tattered Wall Map batch: "
                "10 level 1, 5 level 3, 3 level 4 and 1 level 5 treasure map "
                "completed by you, plus 19 other treasure maps"
            )
            return False

        if (
            self._backpack_item_count() + len(selected)
            > materials.BACKPACK_ITEM_LIMIT
        ):
            self._stop_crafting(
                "clear backpack space for one Tattered Wall Map batch "
                "(38 treasure maps)"
            )
            return False
        max_weight = character.max_weight()
        if (
            max_weight > 0
            and character.weight() + len(selected) * materials.unit_weight(
                TREASURE_MAP_GRAPHIC
            )
            > max_weight * materials.REFILL_LIMIT_RATIO
        ):
            self._stop_crafting(
                "clear backpack weight for one Tattered Wall Map batch "
                "(38 treasure maps)"
            )
            return False

        self._set_status("Cartography: preparing one Tattered Wall Map batch")
        for item_id in selected:
            if not inventory.move_stack(
                item_id,
                1,
                backpack,
                graphic=TREASURE_MAP_GRAPHIC,
                stop_event=self._stop_event,
                can_act=self._can_act,
            ):
                if not self._stop_event.is_set():
                    self._stop_crafting(
                        f"could not verify receipt of treasure map 0x{item_id:X}"
                    )
                return False

        completed, other, unknown = self._tattered_map_stock(backpack)
        if (
            unknown
            or completed != TATTERED_COMPLETED_MAPS
            or other < TATTERED_BASE_MAPS
        ):
            self._stop_crafting(
                "the prepared Tattered Wall Map batch did not verify; check the "
                "completed map levels and ownership in the backpack"
            )
            return False
        return True

    def _open_craft_gump(self) -> bool:
        if self._stop_event.is_set():
            return False
        if self._USE_SKILL_TO_OPEN:
            UseSkill(self._skill)
            return True

        if self._tool_id and not inventory.matches(self._tool_id, self._TOOL_TYPES):
            self._unusable_tool_ids.add(self._tool_id)
            self._tool_id = 0
        if not self._tool_id:
            self._tool_id = self._find_tool()
        if self._stop_event.is_set():
            return False
        if not self._tool_id:
            self._stop_crafting("no crafting tool found in backpack or container")
            return False

        if not self._can_act():
            return False
        UseObject(self._tool_id)
        return True

    def _repeat_button(self) -> int:
        """Return the menu button that repeats the last craft."""
        return self._MAKE_LAST_BUTTON

    def _after_craft_click(self) -> None:
        """Complete a craft that needs more than its menu button."""

    def _handle_feedback(self, text: str) -> bool:
        """Return whether skill-specific feedback settled this attempt."""
        return False

    def _request_materials(self, recipe: CraftRecipe | None) -> None:
        """Refill once, then recheck the recipe on the next training tick."""
        name = recipe.name if recipe else self._skill
        log_event(
            "craft.shortage",
            "%s: requesting materials for %s",
            self._skill,
            name,
            recipe=name,
            container=hex(self._resource_container_id),
        )
        if self._skill == "Cooking" and recipe:
            if self._prepare_cooking_resources(recipe):
                self._set_status(f"Cooking: fish supplies ready; retrying {name}")
            return
        if not self._resource_container_id:
            self._stop_crafting(
                f"no source for {name}; click Pick Resources or Use Bank"
            )
            return
        types = self._recipe_resource_types(recipe)
        if self._skill == "Tailoring" and recipe:
            # Tailoring recipes use a single material with interchangeable forms.
            required = recipe.resource_amounts[0][1]
            if not self._short_of_materials(recipe):
                self._stop_crafting(
                    f"{name} rejected available supplies; check skill and material"
                )
                return
            # Prefer lightweight leather when both forms are stocked.
            if 0x1081 in types and inventory.count_units(
                self._resource_container_id, 0x1081, hue=self._resource_hue(0x1081)
            ) >= required:
                types = (0x1081,)
        # Preflight shortages can precede the next normal product scan.
        if self._output_container_id and self._last_output_types:
            self._refresh_outputs(self._last_output_types)
        moved = self._refill_resources(
            types,
            recipe.resource_amounts if recipe else self._RESOURCE_AMOUNTS,
        )
        if self._stop_event.is_set():
            return
        if moved:
            self._set_status(f"{self._skill}: resources retrieved; retrying {name}")
        else:
            self._stop_crafting(f"out of resources for {name}; trainer stopped")

    def _preflights(self, recipe: CraftRecipe) -> bool:
        """Whether stack quantities can tell if this recipe has its materials."""
        # Weighted materials are the known stackable ones; a drink or container
        # ingredient would need more than a stack quantity.
        return (
            self._skill not in _OWN_MATERIAL_CHECKS
            and bool(recipe.resource_amounts)
            and all(
                graphic in materials.RESOURCE_WEIGHT_PER_UNIT
                for graphic, _ in recipe.resource_amounts
            )
        )

    def _prepare_scroll(self, recipe: CraftRecipe) -> bool:
        """Recover mana and check each ingredient before using a pen."""
        cost = _SCROLL_MANA[recipe.name]
        mana = character.mana()
        maximum = character.max_mana()
        if maximum < cost:
            self._stop_crafting(
                f"{recipe.name} needs {cost} mana; maximum is {maximum}"
            )
            return False

        active = mana < maximum and character.meditating()
        if mana < maximum and (self._recovering_mana or mana < cost or active):
            self._recovering_mana = True
            self._set_status(f"Inscription: recovering mana ({mana}/{maximum})")
            now = monotonic()
            if not active and now >= self._next_meditation and self._can_act():
                UseSkill("Meditation")
                self._next_meditation = now + 10
            return False

        self._recovering_mana = False
        backpack = Backpack()
        if any(
            inventory.count_units(backpack, graphic) < amount
            for graphic, amount in recipe.resource_amounts
        ):
            self._request_materials(recipe)
            return False
        return True

    def _resolve_feedback(self):
        """Read delayed results once, including when cap interrupts cooldown."""
        pending, self._pending_feedback = self._pending_feedback, None
        if pending is None:
            return ""
        index, journal_index, outputs, before = pending
        if outputs and not self._craft_stats.awaiting_output(outputs):
            return ""
        unidentified = (index,) if gumps.count() > index else ()
        feedback = self._craft_feedback(before, journal_index, unidentified)
        self._craft_stats.record_result(self._gump.outcome(feedback), outputs)
        return feedback

    def _craft_feedback(self, before, journal_index, unidentified) -> str:
        """Join journal lines and gump text that appeared after the craft click.

        ``unidentified`` lists the gumps to read when serials are unavailable,
        where the old gump cannot be told from the new one.
        """
        indices = gumps.new_since(before)
        if indices is None:
            indices = unidentified
        return self._gump._normalize_message(
            " ".join(
                (
                    *(self._gump.craft_gump_text(i) for i in indices),
                    *journal.lines_since(journal_index),
                )
            )
        )

    def _await_craft_result(self, index, before, journal_index, deadline):
        """Return the craft feedback, or None if the wait was interrupted."""
        early = self._EARLY_RESULT
        interval = gumps.POLL_SECONDS if early else _RESULT_GRACE
        window = _RESULT_GRACE + self._wait_time
        polls = round(window / interval) if early else 1
        for poll in range(1, polls + 1):
            if self._stop_event.wait(interval) or not self._can_act():
                return None
            last = poll == polls or monotonic() >= deadline
            # An unidentified gump is only trusted once the wait is over.
            feedback = self._craft_feedback(
                before, journal_index, (index,) if last or not early else ()
            )
            if (
                last
                or self._gump.outcome(feedback) != "unconfirmed"
                or self._gump.has_no_last_item(feedback)
            ):
                break
        return feedback

    def _cooldown_seconds(self) -> float:
        if self._next_cooldown is None:
            return super()._cooldown_seconds()
        return self._next_cooldown

    def _wait_cooldown(self) -> bool:
        if not super()._wait_cooldown():
            return False
        if self._pending_feedback:
            if not self._can_act():
                return False
            self._resolve_feedback()
        return True

    def _finish_session(self):
        """Observe the last craft, then deposit confirmed products on manual Stop."""
        try:
            if self._stop_reason != "manual":
                return
            if self._submitted_at is not None:
                remaining = (
                    self._submitted_at + self._FINAL_RESULT_SECONDS - monotonic()
                )
                if remaining > 0:
                    sleep(remaining)
            if not self._can_finalize_action():
                return
            self._finish_decoding()
            if self._submitted_at is not None:
                self._observe_final_craft()
            else:
                self._craft_stats.measure_consumption(final=True)
                self._refresh_outputs(self._last_output_types)
            pending = sum(self._pending_outputs.values())
            if not pending:
                return
            if not self._output_container_id:
                self._set_status(
                    f"Stopped; {pending} crafted items remain in your backpack "
                    "because no output target is selected."
                )
                return
            self._set_status(f"Stopped; depositing {pending} crafted item(s)…")
            deposited_before = sum(self._craft_stats.deposited.values())
            if self._deposit_pending_outputs(allow_after_stop=True):
                deposited = sum(self._craft_stats.deposited.values()) - deposited_before
                log_event(
                    "craft.stop_deposit",
                    "%s: deposited %d crafted items after Stop",
                    self._skill,
                    deposited,
                    quantity=deposited,
                    destination=hex(self._output_container_id),
                )
                self._set_status(
                    f"Stopped; deposited {deposited} crafted item(s)."
                )
            else:
                remaining = sum(self._pending_outputs.values())
                logger.warning(
                    "%s: manual stop left %d crafted items un-deposited",
                    self._skill,
                    remaining,
                )
                self._set_status(
                    f"Stopped; deposit not confirmed for {remaining} crafted item(s)."
                )
        finally:
            self._show_craft_summary(monotonic())

    def _observe_final_craft(self):
        """Read the result and inventory without causing further game actions."""
        self._resolve_feedback()
        self._craft_stats.measure_consumption(final=True)
        self._refresh_outputs(self._last_output_types)
        self._submitted_at = None

    def _watchdog_stopped(self) -> bool:
        """Stop the session when crafting no longer makes progress."""
        now = monotonic()
        reason = self._watchdog.check(
            now, self._craft_stats, self._last_gain, self._stalled, bool(self._RECIPES)
        )
        if not reason:
            return False
        log_event(
            "craft.stopped",
            "%s: %s",
            self._skill,
            reason,
            level=logging.WARNING,
            reason=reason,
            **self._session_fields(now),
        )
        self._stop_crafting(reason)
        return True

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        self._next_cooldown = None
        if self._effective < self._MIN_TRAINING_SKILL:
            self._stop_crafting(
                f"requires {self._MIN_TRAINING_SKILL:.1f} skill before crafting "
                "can raise it"
            )
            return
        self._craft_stats.measure_consumption(final=True)
        self._submitted_at = None
        if self._skill == "Tailoring" and self._last_output_types:
            self._refresh_outputs(self._last_output_types)
            if not self._recycle_tailoring():
                return
        if self._watchdog_stopped():
            return
        recipe = self._select_recipe()
        if self._stop_event.is_set():
            return
        # DefCarpentry.AddSkill imposes an additional skill on this recipe.
        if (
            recipe
            and recipe.name == "pentagram"
            and character.effective_skill("Magery") < 75
        ):
            self._stop_crafting("pentagram needs 75.0 effective Magery")
            return
        if recipe and recipe.name == "Decode Treasure Map":
            self._last_bracket = None
            self._decode_treasure_map()
            return
        if self._skill == "Inscription" and not self._prepare_scroll(recipe):
            return
        if (
            self._skill == "Cooking"
            and recipe
            and not self._prepare_cooking_resources(recipe)
        ):
            return
        if (
            self._skill == "Cartography"
            and recipe
            and recipe.name == "Tattered Wall Map"
            and not self._prepare_tattered_wall_map()
        ):
            return
        # A refused craft costs a full result wait, so check the backpack first.
        if (
            self._resource_container_id
            and recipe
            and self._preflights(recipe)
            and self._short_of_materials(recipe)
        ):
            self._request_materials(recipe)
            return

        previous = gumps.snapshot()
        opened_at = monotonic()
        if not self._open_craft_gump():
            return
        gump_idx = gumps.wait_for_last(
            self._stop_event, gumps.OPEN_TIMEOUT, minimum=previous[0], before=previous
        )
        if not self._can_act():
            return
        if gump_idx is None:
            if self._tool_id:
                self._record_tool_miss()
            return
        self._tool_misses = 0

        recipe_name = recipe.name if recipe else self._skill
        output_types = recipe.output_types if recipe else ()
        if recipe is not None and recipe != self._last_bracket:
            log_event(
                "craft.recipe",
                "%s: switching recipe to %s",
                self._skill,
                recipe_name,
                recipe=recipe_name,
                skill_value=self._effective,
            )
            self._set_status(f"{self._skill}: crafting {recipe_name}")
            category = gumps.snapshot(gump_idx + 1)
            if not gumps.click(gump_idx, recipe.category_button, self._stop_event):
                return
            gump_idx = gumps.wait_for_last(
                self._stop_event,
                gumps.OPEN_TIMEOUT,
                minimum=gump_idx + 1,
                before=category,
            )
            if gump_idx is None:
                return
            button = recipe.item_button
        else:
            button = self._repeat_button()

        self._refresh_outputs(self._last_output_types, baseline_types=output_types)
        inputs = self._recipe_resource_types(recipe) if recipe else ()
        materials = self._craft_stats.material_counts(inputs)
        journal_index = journal.high_index()
        before = gumps.snapshot(gump_idx + 1)
        if not self._can_act() or not gumps.click(gump_idx, button, self._stop_event):
            return
        self._craft_stats.begin(recipe_name, materials)
        submitted_at = monotonic()
        self._after_craft_click()
        deadline = submitted_at + _RESULT_GRACE + self._wait_time
        feedback_text = self._await_craft_result(
            gump_idx, before, journal_index, deadline
        )
        if feedback_text is None:
            self._submitted_at = submitted_at
            self._craft_stats.record_result("unconfirmed", output_types)
            self._last_output_types = tuple(output_types)
            self._pending_feedback = (gump_idx, journal_index, output_types, before)
            return
        if self._EARLY_RESULT:
            # Refusals and silent crafts keep the full wait since the click.
            now = monotonic()
            if self._gump.outcome(feedback_text) in ("success", "failed"):
                ready_at = opened_at + _TOOL_USE_SPACING
            else:
                ready_at = deadline
            self._next_cooldown = max(_SETTLE_SECONDS, ready_at - now)
        if self._handle_feedback(feedback_text):
            self._submitted_at = None
            return
        if self._gump.has_no_last_item(feedback_text):
            self._craft_stats.record_result("blocked", output_types)
            self._last_bracket = None
            self._submitted_at = None
            return
        if self._skill == "Inscription":
            if self._gump.missing_spell(feedback_text):
                self._craft_stats.record_result("blocked", output_types)
                self._stop_crafting(f"spellbook must contain {recipe_name}")
                return
            if "you lack the required mana" in feedback_text:
                self._craft_stats.record_result("blocked", output_types)
                return
        if self._gump.has_backpack_full(feedback_text):
            self._craft_stats.record_result("blocked", output_types)
            self._submitted_at = None
            if self._deposit_if_needed(force=True):
                self._set_status(
                    f"{self._skill}: backpack full; crafted items deposited; retrying"
                )
            return
        if self._gump.has_resource_shortage(feedback_text):
            self._craft_stats.record_result("blocked", output_types)
            self._submitted_at = None
            if self._skill == "Cartography" and recipe_name == "Tattered Wall Map":
                self._stop_crafting(
                    "ServUO rejected the Tattered Wall Map batch; verify the "
                    "completed map levels and 19 additional treasure maps"
                )
                return
            self._request_materials(recipe)
            return
        # A blocked recipe selection can leave Make Last on the previous item.
        # Retry the category and recipe after refilling or clearing space.
        self._submitted_at = submitted_at
        result = self._gump.outcome(feedback_text)
        self._craft_stats.record_result(result, output_types)
        if result == "unconfirmed":
            self._pending_feedback = (gump_idx, journal_index, output_types, before)
        self._craft_stats.measure_consumption()
        self._last_bracket = recipe
        self._record_crafted_outputs(output_types)


def make_crafting_trainer(
    skill_name: str,
    tool_types,
    recipes=(),
    wait_time: float = 2.5,
    make_last_button: int = 21,
    use_skill_to_open: bool = False,
    resource_types=(),
    resource_aliases=None,
    resource_hues=None,
    convert_logs_to_boards: bool = False,
):
    """Create a CraftingTrainer subclass bound to a specific crafting skill."""
    recipes = tuple(recipes)
    output_types = tuple(
        dict.fromkeys(t for recipe in recipes for t in recipe.output_types)
    )

    class _SkillCraftingTrainer(CraftingTrainer):
        _TOOL_TYPES = tuple(tool_types)
        _RESOURCE_TYPES = tuple(resource_types)
        _RESOURCE_ALIASES: ClassVar[dict] = dict(resource_aliases or {})
        _RESOURCE_HUES: ClassVar[dict] = dict(resource_hues or {})
        _OUTPUT_TYPES = output_types
        _RECIPES = recipes
        _MIN_TRAINING_SKILL = max(0.0, recipes[0].min_skill) if recipes else 0.0
        _MAKE_LAST_BUTTON = make_last_button
        _USE_SKILL_TO_OPEN = use_skill_to_open
        _CONVERT_LOGS_TO_BOARDS = convert_logs_to_boards

        def __init__(self, window) -> None:
            super().__init__(window, skill_name=skill_name, wait_time=wait_time)

    _SkillCraftingTrainer.__name__ = skill_name.replace(" ", "").replace("/", "")
    _SkillCraftingTrainer.__doc__ = f"{skill_name} Skill Trainer Thread"
    return _SkillCraftingTrainer
