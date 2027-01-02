"""Item rotation for Imbuing, whose skill checks stop after 20 imbues per item."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace

from stealth import CancelTarget

from logger import log_event
from packages.client import gumps, inventory, journal

from .unravel import (
    DAGGER_TYPES,
    PLAIN_DAGGER_CLILOCS,
    UNRAVEL_MIN_BATCH,
    BulkUnravel,
    is_plain_dagger,
    tooltip,
)

IMBUES_PER_ITEM = 20
IMBUE_ITEM_MENU_BUTTON = 10005
IMBUE_LAST_PROPERTY_BUTTON = 10008
IMBUE_ITEM_BUTTON = 10100
IMBUE_BACK_BUTTON = 10099
DECREASE_INTENSITY_BUTTON = 10051
DECREASE_INTENSITY_MEDIUM_BUTTON = 10052
SET_MINIMUM_INTENSITY_BUTTON = 10053
INCREASE_INTENSITY_BUTTON = 10054
INCREASE_INTENSITY_MEDIUM_BUTTON = 10055
SET_MAXIMUM_INTENSITY_BUTTON = 10056
# With another full property on the item, ServUO's gain bonus peaks in this window.
TARGET_CHANCE_MIN = 65.0
TARGET_CHANCE_MAX = 80.0
# ServUO adds this many percentage points of success chance per skill point.
CHANCE_PER_SKILL = 2.0
# A clean dagger's 50% imbue cannot raise the skill before this value.
FULL_HIT_DISPEL_SKILL = 61.6
MAGICAL_RESIDUE = 0x2DB1
ENCHANTED_ESSENCE = 0x2DB2
CITRINE = 0x0F15
AMBER = 0x0F25
SLITH_TONGUE = 0x5746
REFLECTIVE_WOLF_EYE = 0x5749
_IMBUED_CLILOC = 1080418
_HIT_DISPEL_TOOLTIP_CLILOC = 1060417
_REFLECT_TOOLTIP_CLILOC = 1060442
# Heavy Plate Jingasa: resistance tooltip line and the value without any bonus.
_PLATE_RESISTS = {1060448: 7, 1060447: 2, 1060445: 2, 1060449: 2, 1060446: 2}
_FULL_RESIST_BONUS = 15
_PERCENT = re.compile(r"(-?\d+(?:\.\d+)?)\s*%")
_IMBUED_COUNT = re.compile(r"(\d+)\s*/\s*20")
_NAVIGATION_WAIT = 0.5
_NAVIGATION_TICKS = 8
_NAVIGATION_ATTEMPTS = 3


@dataclass(frozen=True)
class ImbuingTier:
    """Property and target item used within one skill band."""

    min_skill: float
    max_skill: float
    item_name: str
    item_types: tuple[int, ...]
    item_name_clilocs: tuple[int, ...]
    property_name: str
    category_button: int
    property_button: int
    min_intensity: int
    max_intensity: int
    full_resists: int = 0


HIT_DISPEL_TIER = ImbuingTier(
    23.4,
    80.0,
    "Dagger or Butcher Knife",
    (*DAGGER_TYPES, 0x13F6, 0x13F7),
    (1023921, 1023922, 1025110),
    "Hit Dispel",
    10007,
    10139,
    2,
    50,
)
_PLATE_TIER = ImbuingTier(
    80.0,
    110.0,
    "prepared Heavy Plate Jingasa",
    (0x2777,),
    (),
    "Reflect Physical Damage",
    10003,
    10119,
    1,
    15,
    full_resists=1,
)
IMBUING_TIERS = (
    HIT_DISPEL_TIER,
    _PLATE_TIER,
    replace(_PLATE_TIER, min_skill=110.0, max_skill=120.0, full_resists=2),
)


def _times_imbued_line(lines: tuple[str, ...]) -> int | None:
    """Locate the newest n/20 label; a special ingredient shifts the lines above it.

    ServUO refreshes the gump in place and Stealth appends the new text after the
    old, so only the last block matches the values on screen.
    """
    return next(
        (
            i
            for i in reversed(range(len(lines)))
            if _IMBUED_COUNT.fullmatch(lines[i].strip())
        ),
        None,
    )


def parse_imbuing_confirmation(lines: tuple[str, ...]) -> tuple[float, float] | None:
    """Read success chance and proposed intensity from the confirmation gump."""
    anchor = _times_imbued_line(lines)
    if anchor is None or len(lines) <= anchor + 2:
        return None
    chance = _PERCENT.search(lines[anchor + 1])
    new_value = _PERCENT.search(lines[anchor + 2])
    if not chance or not new_value:
        return None
    return float(chance.group(1)), float(new_value.group(1))


def parse_times_imbued(lines: tuple[str, ...]) -> int | None:
    """Read the item's successful imbue count from the confirmation gump."""
    anchor = _times_imbued_line(lines)
    if anchor is None:
        return None
    return int(_IMBUED_COUNT.fullmatch(lines[anchor].strip()).group(1))


def hit_dispel_value(serial: int) -> float | None:
    """Read the current Hit Dispel percentage from the item's tooltip."""
    return _tooltip_value(serial, _HIT_DISPEL_TOOLTIP_CLILOC)


def _tooltip_value(serial: int, cliloc: int) -> float | None:
    params = tooltip(serial).get(cliloc)
    if not params:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", " ".join(map(str, params)))
    return float(match.group(0)) if match else None


def hit_dispel_target(current: float | None, skill: float) -> int:
    """Alternate between 7% and the higher value that can gain at this skill."""
    if current is not None and current >= 7.5:
        return 7
    return 50 if skill >= FULL_HIT_DISPEL_SKILL else 8


def intensity_step(current: float, target: int) -> int | None:
    """Choose one gump step toward the selected Hit Dispel value."""
    delta = target - current
    if abs(delta) < 0.5:
        return None
    if delta > 0:
        if target == 50:
            return SET_MAXIMUM_INTENSITY_BUTTON
        return (
            INCREASE_INTENSITY_MEDIUM_BUTTON
            if delta >= 10
            else INCREASE_INTENSITY_BUTTON
        )
    return (
        DECREASE_INTENSITY_MEDIUM_BUTTON
        if delta <= -10
        else DECREASE_INTENSITY_BUTTON
    )


def imbuing_tier(skill: float) -> ImbuingTier | None:
    """Return the configured Imbuing property band for a skill value."""
    return next(
        (tier for tier in IMBUING_TIERS if tier.min_skill <= skill < tier.max_skill),
        None,
    )


def calibration_button(chance: float) -> int:
    """Choose a step based on distance from the skill-gain chance window."""
    if chance > TARGET_CHANCE_MAX:
        if chance > 100.0:
            return SET_MAXIMUM_INTENSITY_BUTTON
        return INCREASE_INTENSITY_BUTTON
    if chance < TARGET_CHANCE_MIN:
        if chance < 20.0:
            return SET_MINIMUM_INTENSITY_BUTTON
        if chance < 40.0:
            return DECREASE_INTENSITY_MEDIUM_BUTTON
        return DECREASE_INTENSITY_BUTTON
    return IMBUE_ITEM_BUTTON


def _difficulty_points(weight: float) -> float:
    """Return the weight term of ServUO's GetSuccessChance, in percentage points."""
    return 1554.96118 * math.exp(53.81743328 / (weight + 230.0038452))


def replacement_chance(
    chance: float, intensity: float, attached: float, tier: ImbuingTier
) -> float:
    """Correct the gump's chance when the item already has the tier property.

    The gump counts the attached value and the proposed one, but ServUO's roll
    leaves out the attached value because the new one replaces it.
    """
    per_point = 100 / tier.max_intensity
    rolled = 100 * tier.full_resists + int(intensity * per_point)
    shown = rolled + int(attached * per_point)
    return chance + _difficulty_points(rolled) - _difficulty_points(shown)


def imbuing_requirements(
    skill: float, tier: ImbuingTier | None = None
) -> tuple[tuple[int, int], ...]:
    """Return ServUO's highest cost of one imbue as the refill unit."""
    tier = tier or imbuing_tier(skill)
    if tier is None:
        return (ENCHANTED_ESSENCE, 1), (CITRINE, 1)
    if tier.property_name == "Hit Dispel":
        if skill < FULL_HIT_DISPEL_SKILL:
            return (MAGICAL_RESIDUE, 1), (AMBER, 1)
        return (MAGICAL_RESIDUE, 5), (AMBER, 10), (SLITH_TONGUE, 10)
    materials = (MAGICAL_RESIDUE, 5), (CITRINE, 10)
    # Only 14% and 15% use Wolf Eyes, and the chance window excludes them earlier.
    return materials if skill < 100 else (*materials, (REFLECTIVE_WOLF_EYE, 10))


def full_resist_bonuses(lines: dict) -> int:
    """Count the +15 resistances that prepare a Heavy Plate Jingasa."""
    count = 0
    for code, base in _PLATE_RESISTS.items():
        match = re.search(r"\d+", " ".join(map(str, lines.get(code) or ())))
        count += bool(match and int(match.group()) >= base + _FULL_RESIST_BONUS)
    return count


def is_fresh_tier_item(serial: int, tier: ImbuingTier) -> bool:
    """Accept a tier target that was never imbued."""
    lines = tooltip(serial)
    if not lines or _IMBUED_CLILOC in lines:
        return False
    if tier.full_resists:
        return full_resist_bonuses(lines) == tier.full_resists
    return _HIT_DISPEL_TOOLTIP_CLILOC not in lines and any(
        code in lines for code in tier.item_name_clilocs
    )


class ItemRotation(BulkUnravel):
    """Move to a fresh dagger before ServUO stops checking skill on the old one."""

    # Imbuing has its own menus and result timing, so keep its full wait.
    _EARLY_RESULT = False

    def __init__(self, emit) -> None:
        super().__init__(emit)
        self._item_started = False
        self._item_baseline = 0
        self._next_item = 0
        self._current_item = 0
        self._configured_tier = None
        self._configuration_state = None
        self._configuration_item = 0
        self._configuration_idle = 0
        self._configuration_misses = 0
        self._configuration_journal = None
        self._attached_value = None
        self._plates_missing = False
        # Chance and skill when the current plate's value was chosen.
        self._tuned_at = None
        # Property, value, chance and skill of the imbue being repeated.
        self._repeated = None

    def _item_label(self, serial: int, tier: ImbuingTier | None) -> str:
        if tier and tier.full_resists:
            return "jingasa"
        if tier and serial and not inventory.matches(serial, DAGGER_TYPES):
            return "butcher knife"
        return "dagger"

    def _show_repeat_status(self, tier: ImbuingTier | None, used: int) -> None:
        """Describe a repeated imbue, which opens no confirmation to read."""
        if self._next_item:
            message = "repeating your last property on a fresh dagger"
            used = 0
        elif tier and self._repeated:
            name, value, chance, skill = self._repeated
            chance = min(100.0, chance + (self._effective - skill) * CHANCE_PER_SKILL)
            item = self._item_label(self._current_item, tier)
            message = f"{name} {value:g}% on {item}, about {chance:.0f}% success"
        else:
            message = "repeating your last property"
        self._set_running_status(
            f"Imbuing: {message} · {used}/{IMBUES_PER_ITEM} imbues done"
        )

    def _cooldown_seconds(self) -> float:
        """Move between gumps quickly; the full wait applies after an imbue."""
        if self._configuration_state:
            return _NAVIGATION_WAIT
        return super()._cooldown_seconds()

    def _current_hit_dispel(self, serial: int) -> float | None:
        """Prefer the value just imbued, as the tooltip can refresh late."""
        if self._attached_value and self._attached_value[0] == serial:
            return self._attached_value[1]
        return hit_dispel_value(serial) if serial else None

    def _needs_retuning(self) -> bool:
        """Tell when skill gains made the plate's repeated value too easy."""
        if not self._tuned_at or not self._current_item:
            return False
        chance, skill = self._tuned_at
        risen = (self._effective - skill) * CHANCE_PER_SKILL
        return chance + risen > TARGET_CHANCE_MAX

    def _confirmed_successes(self) -> int:
        """Count only successful imbues toward the item's 20-use limit."""
        return self._craft_stats.successes

    def _active_tier(self) -> ImbuingTier | None:
        """Finish the current item before switching to a new skill tier."""
        tier = imbuing_tier(self._effective)
        used = self._confirmed_successes() - self._item_baseline
        if (
            tier is not None
            and self._configured_tier is not None
            and self._item_started
            and used < IMBUES_PER_ITEM
        ):
            return self._configured_tier
        if tier is not None and tier.full_resists and self._plates_missing:
            return HIT_DISPEL_TIER
        return tier

    def _recipe_resource_types(self, recipe) -> tuple[int, ...]:
        """Select the current Imbuing tier's materials instead of craft inputs."""
        return tuple(item for item, _ in self._requirements())

    def _requirements(self) -> tuple[tuple[int, int], ...]:
        """Follow the tier in use, which can outlast a skill band."""
        return imbuing_requirements(self._effective, self._active_tier())

    def _request_materials(self, recipe) -> None:
        """Refill the materials used by the active Imbuing tier."""
        required = self._requirements()
        if not self._resource_container_id:
            self._stop_crafting(
                "no source for Imbuing materials; click Pick Resources or Use Bank"
            )
            return
        moved = self._refill_resources(
            tuple(item for item, _ in required), required
        )
        if self._stop_event.is_set():
            return
        if moved:
            self._set_running_status(
                "Imbuing: materials restocked; trying the imbue again"
            )
        else:
            self._stop_crafting("out of materials for the active Imbuing tier")

    def _find_plain_dagger(self, container: int) -> int:
        for serial in inventory.find_ids(container, DAGGER_TYPES):
            if serial not in self._used_items and is_plain_dagger(serial):
                return serial
        return 0

    def _find_fresh_tier_item(self, container: int, tier: ImbuingTier) -> int:
        """Prefer daggers without other properties, which would add difficulty."""
        fallback = 0
        for serial in inventory.find_ids(container, tier.item_types):
            if serial in self._used_items or not is_fresh_tier_item(serial, tier):
                continue
            if tier.full_resists or tooltip(serial).keys() <= PLAIN_DAGGER_CLILOCS:
                return serial
            fallback = fallback or serial
        return fallback

    def _fetch_tier_item(self, tier: ImbuingTier) -> int:
        """Get a fresh tier target from the backpack or selected resources."""
        if tier.property_name == "Hit Dispel":
            dagger = self._fetch_dagger()
            if dagger or self._stop_event.is_set():
                return dagger
        return self._fetch_item(
            lambda container: self._find_fresh_tier_item(container, tier),
            self._item_label(0, tier),
        )

    def _fetch_dagger(self) -> int:
        """Use a backpack dagger first, then take one from the resource container."""
        return self._fetch_item(self._find_plain_dagger, "dagger")

    def _store_finished_item(self, serial: int, *, allow_after_stop=False) -> bool:
        """Stash a retired target so repeated training does not fill the bag."""
        return self._store_item(
            serial,
            self._output_container_id or self._resource_container_id,
            "Imbuing item",
            allow_after_stop=allow_after_stop,
        )

    def _store_started_item(self, *, allow_after_stop=False) -> None:
        """Retire a partly used target, which a later session would not reuse."""
        if not self._item_started or not self._current_item:
            return
        serial, self._current_item = self._current_item, 0
        self._item_started = False
        self._store_finished_item(serial, allow_after_stop=allow_after_stop)

    def _on_skill_cap(self) -> None:
        self._store_started_item()
        if self._stop_event.is_set():
            return
        super()._on_skill_cap()

    def _finish_session(self) -> None:
        try:
            if (
                self._stop_reason == "manual"
                and not self._close_event.is_set()
                and self._item_started
                and self._current_item
                # ServUO finishes a submitted imbue 1.5 seconds later.
                and self._wait_for_cleanup(self._FINAL_RESULT_SECONDS)
                and self._can_finalize_action()
            ):
                self._store_started_item(allow_after_stop=True)
        finally:
            super()._finish_session()

    def _calibrate_open_confirmation(self) -> bool:
        """Tune and confirm a property page already opened by the player.

        Each tick makes at most one small change so the gump can refresh and
        the next decision uses its reported success chance.
        """
        index = gumps.count() - 1
        if index < 0:
            return False
        text = self._gump._normalize_message(gumps.text(index))
        tier = self._active_tier()
        if tier is None:
            return False
        if not self._gump._matches(
            text, ((1079717, "IMBUING CONFIRMATION"),)
        ):
            return False
        lines = gumps.text_lines(index)
        values = parse_imbuing_confirmation(lines)
        if values is None:
            self._set_running_status(
                "Imbuing: waiting for the success chance and value on the "
                "confirmation menu"
            )
            self._watchdog_stopped()
            return True

        chance, intensity = values
        item_serial = self._configuration_item or self._current_item
        imbue_count = parse_times_imbued(lines)
        if item_serial and imbue_count is not None:
            self._current_item = item_serial
            self._item_started = True
            self._used_items.add(item_serial)
            self._item_baseline = self._confirmed_successes() - imbue_count
            if imbue_count >= IMBUES_PER_ITEM:
                self._reset_configuration()
                if not gumps.click(index, IMBUE_BACK_BUTTON, self._stop_event):
                    self._stop_crafting("could not leave a dagger at its imbue limit")
                return True

        item_label = self._item_label(item_serial, tier)
        progress = (
            ""
            if imbue_count is None
            else f" · {imbue_count}/{IMBUES_PER_ITEM} imbues done"
        )
        if tier.property_name == "Hit Dispel":
            current = self._current_hit_dispel(item_serial)
            target = hit_dispel_target(current, self._effective)
            button = intensity_step(intensity, target) or IMBUE_ITEM_BUTTON
            if button == IMBUE_ITEM_BUTTON:
                change = "" if current is None else f", replacing {current:g}%"
                message = f"Hit Dispel {target}% on {item_label}{change}"
            else:
                message = (
                    f"changing the {item_label}'s next Hit Dispel value "
                    f"from {intensity:g}% to {target}%"
                )
            self._set_running_status(f"Imbuing: {message}{progress}")
        else:
            target = None
            attached = _tooltip_value(item_serial, _REFLECT_TOOLTIP_CLILOC)
            if attached:
                chance = replacement_chance(chance, intensity, attached, tier)
            button = calibration_button(chance)
            if (
                imbue_count
                and chance > TARGET_CHANCE_MAX
                and intensity >= tier.max_intensity
            ):
                # Nothing harder fits, so use up the plate at its maximum.
                button = IMBUE_ITEM_BUTTON
            message = (
                f"{tier.property_name} {intensity:g}% on {item_label}, "
                f"{chance:.0f}% success"
            )
            if button is not None and button != IMBUE_ITEM_BUTTON:
                direction = "raising" if chance > TARGET_CHANCE_MAX else "lowering"
                message += (
                    f"; {direction} the value to reach "
                    f"{TARGET_CHANCE_MIN:g}–{TARGET_CHANCE_MAX:g}%"
                )
            self._set_running_status(f"Imbuing: {message}{progress}")
        if button is not None and button != IMBUE_ITEM_BUTTON:
            at_upper_limit = target is None and (
                button
                in (
                    INCREASE_INTENSITY_BUTTON,
                    INCREASE_INTENSITY_MEDIUM_BUTTON,
                    SET_MAXIMUM_INTENSITY_BUTTON,
                )
                and intensity >= tier.max_intensity
            )
            at_lower_limit = target is None and (
                button
                in (
                    DECREASE_INTENSITY_BUTTON,
                    DECREASE_INTENSITY_MEDIUM_BUTTON,
                    SET_MINIMUM_INTENSITY_BUTTON,
                )
                and intensity <= tier.min_intensity
            )
            if at_upper_limit or at_lower_limit:
                if at_upper_limit:
                    detail = (
                        f"{tier.property_name} reached its {intensity:g}% maximum "
                        f"at {chance:g}% chance; use a prepared item with more "
                        "existing properties to raise its imbuing difficulty"
                    )
                else:
                    detail = (
                        f"{tier.property_name} reached its {intensity:g}% minimum "
                        f"at {chance:g}% chance; the selected item cannot reach "
                        "the target success range"
                    )
                self._stop_crafting(detail)
                return True
            if not gumps.click(index, button, self._stop_event):
                self._stop_crafting("could not adjust the Imbuing intensity")
                return True
            if (
                not self._wait_for_intensity_refresh(intensity)
                and not self._stop_event.is_set()
            ):
                self._stop_crafting(
                    "Imbuing confirmation did not refresh after changing value"
                )
            return True

        self._configuration_misses = 0
        journal_index = journal.high_index()
        tracks_item = bool(item_serial)
        prior_successes = self._confirmed_successes()
        if tracks_item:
            self._craft_stats.begin("Imbuing calibration", {})
        if not gumps.click(index, button, self._stop_event):
            self._stop_crafting("could not confirm the calibrated Imbuing property")
            return True
        result, feedback = self._wait_for_imbue_result(journal_index, imbue_count)
        if self._stop_event.is_set() or not self._can_act():
            return True
        if tracks_item:
            self._craft_stats.record_result(result, ())
            if result == "blocked" and self._gump.has_resource_shortage(feedback):
                self._reset_configuration()
                if target is not None:
                    # Nothing was imbued, so keep this item for the retry.
                    self._configured_tier = tier
                elif not imbue_count:
                    self._used_items.discard(item_serial)
                    self._item_started = False
                    self._current_item = 0
                self._request_materials(None)
                return True
            if result == "blocked":
                self._stop_crafting("the selected item or property was rejected")
                return True
            reason = self._gump.imbuing_stop_reason(feedback)
            if reason:
                self._stop_crafting(reason)
                return True
            if target is not None:
                if result == "success":
                    self._attached_value = (item_serial, float(target))
                elif result == "unconfirmed":
                    self._attached_value = None
            self._item_started = True
            if imbue_count is None and self._configuration_item:
                self._item_baseline = prior_successes
            self._current_item = item_serial
            self._used_items.add(item_serial)
        else:
            # The user opened this confirmation by hand, so the target serial
            # is unknown. Start the tracked rotation on a fresh item next tick.
            self._item_started = False
            self._current_item = 0
        self._configured_tier = tier
        self._tuned_at = None
        self._repeated = (tier.property_name, intensity, chance, self._effective)
        if target is None and intensity < tier.max_intensity:
            self._tuned_at = chance, self._effective
        self._reset_configuration()
        return True

    def _wait_for_imbue_result(
        self, journal_index: int | None, previous_count: int | None
    ) -> tuple[str, str]:
        """Wait for delayed journal feedback or a refreshed successful count."""
        feedback = ""
        for _ in range(25):
            if self._stop_event.wait(0.1) or not self._can_act():
                break
            feedback = self._gump._normalize_message(
                " ".join(journal.lines_since(journal_index))
            )
            result = self._gump.outcome(feedback)
            if result != "unconfirmed":
                return result, feedback
            index = gumps.count() - 1
            if index < 0:
                continue
            text = self._gump._normalize_message(gumps.text(index))
            if not self._gump._matches(
                text, ((1079717, "IMBUING CONFIRMATION"),)
            ):
                continue
            current_count = parse_times_imbued(gumps.text_lines(index))
            if (
                previous_count is not None
                and current_count is not None
                and current_count > previous_count
            ):
                return "success", feedback
        return "unconfirmed", feedback

    def _wait_for_intensity_refresh(self, previous: float) -> bool:
        """Wait until ServUO sends the confirmation with the changed value."""
        for _ in range(25):
            if self._stop_event.wait(0.1):
                return False
            index = gumps.count() - 1
            if index < 0:
                continue
            text = self._gump._normalize_message(gumps.text(index))
            if not self._gump._matches(
                text, ((1079717, "IMBUING CONFIRMATION"),)
            ):
                continue
            values = parse_imbuing_confirmation(gumps.text_lines(index))
            if values is not None and abs(values[1] - previous) >= 0.5:
                return True
        return False

    def _reset_configuration(self) -> None:
        self._configuration_state = None
        self._configuration_item = 0
        self._configuration_idle = 0

    def _advance_configuration(self, state: str) -> None:
        self._configuration_state = state
        self._configuration_idle = 0

    def _await_configuration_gump(self) -> None:
        """Give the expected gump time to arrive, then restart from the menu."""
        self._configuration_idle += 1
        if self._configuration_idle < _NAVIGATION_TICKS:
            return
        state = self._configuration_state
        reason = self._gump.imbuing_stop_reason(
            self._gump._normalize_message(
                " ".join(journal.lines_since(self._configuration_journal))
            )
        )
        self._reset_configuration()
        self._configuration_misses += 1
        if reason or self._configuration_misses >= _NAVIGATION_ATTEMPTS:
            self._stop_crafting(reason or f"the Imbuing {state} gump did not open")

    def _configure_current_tier(self, tier: ImbuingTier, item: int = 0) -> None:
        """Open the property page for an item, one gump per tick.

        Without an item, take a fresh one from the backpack or resources.
        """
        if not self._configuration_state:
            self._configuration_item = item or self._fetch_tier_item(tier)
            if self._stop_event.is_set():
                return
            if not self._configuration_item and tier.full_resists:
                self._plates_missing = True
                self._set_running_status(
                    f"Imbuing: no {tier.item_name} is visible; using a dagger, "
                    "which gains more slowly"
                )
                return
            if not self._configuration_item:
                self._stop_crafting(
                    f"no fresh {tier.item_name} is visible in the backpack or "
                    "resource container"
                )
                return
            if not item:
                label = self._item_label(self._configuration_item, tier)
                self._set_running_status(
                    f"Imbuing: opening the {tier.property_name} menu "
                    f"for a fresh {label}"
                )
            self._configuration_journal = journal.high_index()
            if self._open_craft_gump():
                self._advance_configuration("menu")
            return

        index = gumps.count() - 1
        text = self._gump._normalize_message(gumps.text(index)) if index >= 0 else ""
        if self._configuration_state == "menu" and "imbue item" in text:
            CancelTarget()
            if not gumps.click(index, IMBUE_ITEM_MENU_BUTTON, self._stop_event):
                self._stop_crafting("could not open the Imbuing item target")
            elif not self._target_object(self._configuration_item):
                self._stop_crafting("could not target the selected Imbuing item")
            else:
                self._advance_configuration("category")
        elif self._configuration_state == "category" and "categories" in text:
            if gumps.click(index, tier.category_button, self._stop_event):
                self._advance_configuration("property")
        elif (
            self._configuration_state == "property"
            and tier.property_name.casefold() in text
        ):
            button = gumps.button_for_label(index, tier.property_name)
            # A category button on the same row makes the label ambiguous.
            button = button or tier.property_button
            if not gumps.click(index, button, self._stop_event):
                self._stop_crafting("could not select the Imbuing property")
            else:
                self._advance_configuration("confirmation")
        else:
            self._await_configuration_gump()

    def perform_skill(self) -> None:
        """Unravel a batch that can raise skill, or imbue the current or next item."""
        if (
            self._effective >= IMBUING_TIERS[-1].max_skill
            and self._current < self._cap
        ):
            self._stop_crafting(
                f"configured tiers stop checking skill at "
                f"{IMBUING_TIERS[-1].max_skill:.1f}; remove skill bonuses "
                "or raise skill cap"
            )
            return
        if self._calibrate_open_confirmation():
            return
        tier = self._active_tier()
        if self._configuration_state:
            if tier:
                self._configure_current_tier(tier)
                return
            self._reset_configuration()
        self._next_item = 0
        used = self._confirmed_successes() - self._item_baseline
        finished = self._item_started and used >= IMBUES_PER_ITEM
        if finished:
            if not self._store_finished_item(self._current_item):
                return
            self._current_item = 0
            # Look for prepared plates again, and tune the value for each one.
            self._plates_missing = False
            tier = self._active_tier()
            if tier and tier.full_resists:
                self._configured_tier = None
        if self._try_unravel(self._current_item, UNRAVEL_MIN_BATCH):
            return
        if self._stop_event.is_set():
            return
        if tier and tier != self._configured_tier:
            if self._watchdog_stopped():
                return
            if self._item_started and not self._store_finished_item(self._current_item):
                return
            self._item_started = False
            self._current_item = 0
            self._item_baseline = self._confirmed_successes()
            self._configure_current_tier(tier)
            return
        if tier and tier.property_name == "Hit Dispel":
            # Repeating the last imbue would keep its value, so every attempt
            # selects the other value on the confirmation gump.
            if self._watchdog_stopped():
                return
            if finished:
                self._item_started = False
            self._configure_current_tier(tier, self._current_item)
            return
        if tier and not finished and self._needs_retuning():
            if self._watchdog_stopped():
                return
            self._set_running_status(
                f"Imbuing: skill rose, so success passed {TARGET_CHANCE_MAX:g}%; "
                f"raising {tier.property_name}"
            )
            self._configure_current_tier(tier, self._current_item)
            return
        if not self._item_started or finished:
            self._next_item = self._fetch_dagger()
            if self._stop_event.is_set():
                return
            if not self._next_item and self._item_started:
                # Use up a partial batch before giving up.
                if self._try_unravel(0, 1) or self._stop_event.is_set():
                    return
                self._stop_crafting(
                    f"item reached {IMBUES_PER_ITEM} imbues and no fresh "
                    "plain dagger is left; add one to the backpack or "
                    "resource container"
                )
                return
            # Without a spare, the first item is the one the player imbued.
            # A spare counts as started only once its target is sent.
            if not self._next_item:
                self._item_started = True
        self._show_repeat_status(tier, used)
        super().perform_skill()

    def _repeat_button(self) -> int:
        if self._next_item:
            CancelTarget()
            return IMBUE_LAST_PROPERTY_BUTTON
        return super()._repeat_button()

    def _after_craft_click(self) -> None:
        """Answer Imbue Last Property's cursor; its later repeats need no target."""
        if not self._next_item:
            return
        if not self._target_object(self._next_item):
            CancelTarget()
            # The server has forgotten the old item, so select again next tick.
            self._item_started = False
            return
        self._item_started = True
        self._current_item = self._next_item
        self._used_items.add(self._next_item)
        # The request just sent is the first imbue on this item.
        self._item_baseline = self._confirmed_successes()
        log_event(
            "imbuing.item",
            "%s: switched to dagger 0x%X",
            self._skill,
            self._next_item,
            item=hex(self._next_item),
        )

    def _handle_feedback(self, text: str) -> bool:
        reason = self._gump.imbuing_stop_reason(text)
        if reason:
            self._craft_stats.record_result("blocked", ())
            self._stop_crafting(reason)
            return True
        if self._next_item and not self._item_started:
            self._craft_stats.record_result("blocked", ())
            return True
        return False
