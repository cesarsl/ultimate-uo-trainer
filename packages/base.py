"""Base classes for Ultima Online skill trainer threads."""

import datetime as dt
import threading

from stealth import (
    Backpack,
    CancelTarget,
    Cast,
    Connected,
    Dead,
    Dex,
    FindItem,
    FindNotoriety,
    FindType,
    GetDistance,
    GetExtInfo,
    GetName,
    GetSkillCap,
    GetSkillCurrentValue,
    GetSkillValue,
    HP,
    Ignore,
    Int,
    LhandLayer,
    Mana,
    MaxHP,
    MaxMana,
    ObjAtLayer,
    RhandLayer,
    Self,
    SetFindDistance,
    Str,
    TargetToObject,
    UseObject,
    UseSkill,
    WaitForTarget,
    WaitTargetSelf,
)

from logger import logger


def _format_duration(seconds: float) -> str:
    """Format elapsed seconds as a compact human-readable duration."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def get_stat_cap(default: int = 225) -> int:
    """Return the character's stat cap from GetExtInfo(), or default."""
    try:
        info = GetExtInfo()
        if isinstance(info, dict) and info.get("StatCap"):
            return int(info["StatCap"])
        cap = getattr(info, "StatCap", None)
        if cap:
            return int(cap)
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        logger.debug("Could not read StatCap from GetExtInfo(): %s", exc)
    return default


class BaseSkillTrainer(threading.Thread):
    """Base thread for training a UO skill with periodic UI updates."""

    _CHECK_LOW_HP = False
    _MIN_HP_RATIO = 0.4
    _HEAL_HP_RATIO = 0.7
    _STAT_CAP = 225

    def __init__(
        self,
        window,
        skill_name: str,
        wait_time: float = 11.0,
        poll_interval: float = 0.5,
        target_id: int = 0,
    ) -> None:
        super().__init__(daemon=True)
        self._skill = skill_name
        self._wait_time = wait_time
        self._poll_interval = poll_interval
        self._custom_target_id = target_id
        self._window = window
        self._initial = float(GetSkillValue(self._skill))
        self._current = self._initial
        self._gain = 0.0
        self._cap = float(GetSkillCap(self._skill))
        self._stop_event = threading.Event()
        self._time_start = dt.datetime.now()
        self._initial_stats = (int(Str()), int(Dex()), int(Int()))
        self._last_heal_time = None

    def _session_summary(self) -> str:
        elapsed = (dt.datetime.now() - self._time_start).total_seconds()
        return f"+{self._gain:.1f} in {_format_duration(elapsed)}"

    def _update_stats(self) -> None:
        self._current = float(GetSkillValue(self._skill))
        self._cap = float(GetSkillCap(self._skill))
        elapsed = max(0.0, (dt.datetime.now() - self._time_start).total_seconds())

        self._window.Element("status_bar").Update(
            f"Running ({_format_duration(elapsed)})"
        )
        self._window.Element("skill_current").Update(
            f"{float(GetSkillCurrentValue(self._skill)):.1f}"
        )
        self._window.Element("skill_real").Update(f"{self._current:.1f}")
        self._window.Element("skill_cap").Update(f"{self._cap:.1f}")
        pct = min(100.0, (self._current / self._cap) * 100.0) if self._cap > 0 else 0.0
        self._window.Element("skill_progress").Update(pct)

        if self._current > self._initial:
            self._gain = self._current - self._initial
        self._window.Element("skill_session").Update(f"+{self._gain:.1f}")
        gain_per_hr = (
            (self._gain / elapsed) * 3600.0
            if elapsed >= 1.0 and self._gain > 0
            else 0.0
        )
        self._window.Element("skill_gain_rate").Update(f"{gain_per_hr:.1f}")
        s_val, d_val, i_val = int(Str()), int(Dex()), int(Int())
        ds = max(0, s_val - self._initial_stats[0])
        dd = max(0, d_val - self._initial_stats[1])
        di = max(0, i_val - self._initial_stats[2])
        stats_text = f"{s_val} / {d_val} / {i_val}"
        if ds or dd or di:
            stats_text += f" (+{ds}/+{dd}/+{di})"
        self._window.Element("char_stats").Update(stats_text)
        self._window.Element("stat_total").Update(
            f"{s_val + d_val + i_val} / {get_stat_cap()}"
        )

    def _stop_with_status(self, message: str) -> bool:
        self._window.Element("status_bar").Update(message)
        return False

    def _try_auto_heal(self, hp: int, max_hp: int) -> None:
        if max_hp <= 0 or hp >= max_hp * self._HEAL_HP_RATIO:
            return
        now = dt.datetime.now()
        if (
            self._last_heal_time is not None
            and (now - self._last_heal_time).total_seconds() < 10.0
        ):
            return

        bandage_id = FindType(0x0E21, Backpack()) or FindItem()
        if bandage_id:
            logger.info("%s: auto-bandaging (HP %d/%d).", self._skill, hp, max_hp)
            CancelTarget()
            UseObject(bandage_id)
            if WaitForTarget(2000):
                TargetToObject(Self())
            self._last_heal_time = now
            return

        if float(GetSkillValue("Magery")) >= 30.0 and Mana() >= 11:
            logger.info(
                "%s: auto-healing with Magery (HP %d/%d).",
                self._skill,
                hp,
                max_hp,
            )
            CancelTarget()
            Cast("Greater Heal")
            if WaitForTarget(3000):
                TargetToObject(Self())
            self._last_heal_time = now

    def _can_continue(self) -> bool:
        if not Connected():
            logger.warning("Stopping %s: character disconnected.", self._skill)
            return self._stop_with_status(
                f"Disconnected ({self._session_summary()})"
            )
        if Dead():
            logger.warning("Stopping %s: character is dead.", self._skill)
            return self._stop_with_status(
                f"Character is dead ({self._session_summary()})"
            )
        if self._CHECK_LOW_HP:
            hp, max_hp = HP(), MaxHP()
            if max_hp > 0 and hp < max_hp * self._MIN_HP_RATIO:
                logger.warning(
                    "Stopping %s: low HP (%d/%d).", self._skill, hp, max_hp
                )
                return self._stop_with_status(
                    f"{self._skill}: low HP ({hp}/{max_hp}) "
                    f"({self._session_summary()})"
                )
            self._try_auto_heal(hp, max_hp)
        if self._current >= self._cap:
            logger.info("%s reached cap (%.1f).", self._skill, self._cap)
            return self._stop_with_status(
                f"{self._skill} reached cap ({self._cap:.1f}) "
                f"({self._session_summary()})"
            )
        return True

    def _wait_cooldown(self) -> bool:
        """Wait for skill cooldown while polling stats; return False if stopped."""
        deadline = dt.datetime.now() + dt.timedelta(seconds=self._wait_time)
        while not self._stop_event.is_set() and dt.datetime.now() < deadline:
            self._update_stats()
            if not self._can_continue():
                self._stop_event.set()
                return False
            self._stop_event.wait(self._poll_interval)
        return not self._stop_event.is_set()

    def perform_skill(self) -> None:
        """Execute one skill-training action."""
        UseSkill(self._skill)

    def run(self) -> None:
        """Run the skill training loop until stopped or cap is reached."""
        self._time_start = dt.datetime.now()
        try:
            while not self._stop_event.is_set():
                self._update_stats()
                if not self._can_continue():
                    break
                self.perform_skill()
                if not self._wait_cooldown():
                    break
        finally:
            self._window.Element("skill_combo").Update(disabled=False)
            self._window.Element("pick_target").Update(disabled=False)
            self._window.Element("toggle").Update(running=False)

    def terminate(self) -> None:
        """Signal the trainer thread to stop and update the status bar."""
        self._stop_event.set()
        self._window.Element("status_bar").Update(
            f"Stopped ({self._session_summary()})"
        )


class TargetedMobileTrainer(BaseSkillTrainer):
    """Base trainer for skills that target a nearby NPC, animal, or player."""

    _SEARCH_DISTANCE = 10
    _NOTORIETIES = (7, 1, 4, 2, 3, 5, 6)

    def __init__(
        self,
        window,
        skill_name: str,
        wait_time: float = 1.5,
        poll_interval: float = 0.5,
    ) -> None:
        super().__init__(
            window,
            skill_name=skill_name,
            wait_time=wait_time,
            poll_interval=poll_interval,
        )
        self._target_id = 0

    def _find_nearby_target(self) -> int:
        SetFindDistance(self._SEARCH_DISTANCE)
        Ignore(Self())
        for noto in self._NOTORIETIES:
            found = FindNotoriety(0xFFFF, noto)
            target_id = found or FindItem()
            if target_id and target_id != Self():
                logger.info(
                    "%s target found: %s (0x%X)",
                    self._skill,
                    GetName(target_id),
                    target_id,
                )
                return target_id
        return 0

    def _get_target(self) -> int:
        if self._custom_target_id:
            return self._custom_target_id
        if self._target_id:
            dist = GetDistance(self._target_id)
            if 0 <= dist <= self._SEARCH_DISTANCE:
                return self._target_id
        self._target_id = self._find_nearby_target()
        return self._target_id

    def perform_skill(self) -> None:
        """Target a nearby mobile and apply the skill."""
        target_id = self._get_target()
        if not target_id:
            logger.warning(
                "%s: no nearby target within %d tiles.",
                self._skill,
                self._SEARCH_DISTANCE,
            )
            self._window.Element("status_bar").Update(
                f"{self._skill}: no nearby target found"
            )
            return
        CancelTarget()
        UseSkill(self._skill)
        if WaitForTarget(2000):
            TargetToObject(target_id)


class TargetedItemTrainer(BaseSkillTrainer):
    """Base trainer for skills that target an equipped or backpack item."""

    def __init__(
        self,
        window,
        skill_name: str,
        wait_time: float = 1.5,
        poll_interval: float = 0.5,
    ) -> None:
        super().__init__(
            window,
            skill_name=skill_name,
            wait_time=wait_time,
            poll_interval=poll_interval,
        )
        self._target_id = 0

    def _find_target_item(self) -> int:
        for layer in (RhandLayer(), LhandLayer()):
            item_id = ObjAtLayer(layer)
            if item_id:
                return item_id
        found = FindType(0xFFFF, Backpack())
        return found or FindItem()

    def perform_skill(self) -> None:
        """Target an equipped or backpack item and apply the skill."""
        if self._custom_target_id:
            self._target_id = self._custom_target_id
        elif not self._target_id:
            self._target_id = self._find_target_item()
            if self._target_id:
                logger.info(
                    "%s target item: %s (0x%X)",
                    self._skill,
                    GetName(self._target_id),
                    self._target_id,
                )
        if not self._target_id:
            logger.warning("%s: no item found in hands or backpack.", self._skill)
            self._window.Element("status_bar").Update(
                f"{self._skill}: no item found in hands/backpack"
            )
            return
        CancelTarget()
        UseSkill(self._skill)
        if WaitForTarget(2000):
            TargetToObject(self._target_id)


class SpellCasterTrainer(BaseSkillTrainer):
    """Base trainer for spellcasting skills with automatic Meditation on low mana."""

    # Tuples of (max_skill, spell_name, mana_cost, needs_self_target)
    _SPELLS = ()

    def __init__(
        self,
        window,
        skill_name: str,
        wait_time: float = 3.5,
        poll_interval: float = 0.5,
    ) -> None:
        super().__init__(
            window,
            skill_name=skill_name,
            wait_time=wait_time,
            poll_interval=poll_interval,
        )

    def _select_spell(self):
        for max_skill, spell_name, mana_cost, needs_target in self._SPELLS:
            if self._current < max_skill:
                return spell_name, mana_cost, needs_target
        return self._SPELLS[-1][1:]

    def perform_skill(self) -> None:
        """Cast the bracket-appropriate spell or meditate if mana is low."""
        spell_name, mana_cost, needs_target = self._select_spell()
        current_mana = Mana()
        if current_mana < mana_cost:
            logger.info(
                "%s: low mana (%d/%d) for %s, meditating.",
                self._skill,
                current_mana,
                MaxMana(),
                spell_name,
            )
            self._window.Element("status_bar").Update(
                f"{self._skill}: meditating ({current_mana}/{MaxMana()} mana)"
            )
            UseSkill("Meditation")
            return

        CancelTarget()
        if needs_target:
            WaitTargetSelf()
        Cast(spell_name)
