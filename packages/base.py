"""Base classes for Ultima Online skill trainer threads."""

import datetime as dt
import threading

from stealth import (
    CancelTarget,
    Cast,
    GetDistance,
    GetName,
    Ignore,
    LhandLayer,
    ObjAtLayer,
    RhandLayer,
    Self,
    SetFindDistance,
    TargetToObject,
    UseObject,
    UseSkill,
    WaitForTarget,
)

from gui.controls import set_training
from logger import log_event, logger, training_session
from packages.client import character, inventory, targeting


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


class BaseSkillTrainer(threading.Thread):
    """Base thread for training a UO skill with periodic UI updates."""

    _CHECK_LOW_HP = False
    _MIN_HP_RATIO = 0.4
    _HEAL_HP_RATIO = 0.7

    def __init__(
        self,
        window,
        skill_name: str,
        wait_time: float = 11.0,
        poll_interval: float = 0.5,
        target_id: int = 0,
    ) -> None:
        super().__init__(daemon=True)
        self.character_id = character.identity()
        self._skill = skill_name
        self._wait_time = wait_time
        self._poll_interval = poll_interval
        self._custom_target_id = target_id
        self._window = window
        skill = character.skill_stats(self._skill)
        self._initial = skill.real
        self._current = self._initial
        self._gain = 0.0
        self._cap = skill.cap
        self._stop_event = threading.Event()
        self._time_start = dt.datetime.now()
        self._initial_stats = character.attributes()
        self._last_heal_time = None

    def _session_summary(self) -> str:
        elapsed = (dt.datetime.now() - self._time_start).total_seconds()
        return f"+{self._gain:.1f} in {_format_duration(elapsed)}"

    def _update_stats(self) -> None:
        skill = character.skill_stats(self._skill)
        self._current = skill.real
        self._cap = skill.cap
        elapsed = max(0.0, (dt.datetime.now() - self._time_start).total_seconds())

        self._window.Element("status_bar").Update(
            f"Running ({_format_duration(elapsed)})"
        )
        self._window.Element("skill_current").Update(f"{skill.current:.1f}")
        self._window.Element("skill_real").Update(f"{self._current:.1f}")
        self._window.Element("skill_cap").Update(f"{self._cap:.1f}")
        self._window.Element("training_plan").Update(
            skill_value=self._current
        )
        self._window.Element("skill_progress").Update(skill.progress)

        if self._current > self._initial:
            self._gain = self._current - self._initial
        self._window.Element("skill_session").Update(f"+{self._gain:.1f}")
        gain_per_hr = (
            (self._gain / elapsed) * 3600.0
            if elapsed >= 1.0 and self._gain > 0
            else 0.0
        )
        self._window.Element("skill_gain_rate").Update(f"{gain_per_hr:.1f}")
        s_val, d_val, i_val = character.attributes()
        ds = s_val - self._initial_stats.strength
        dd = d_val - self._initial_stats.dexterity
        di = i_val - self._initial_stats.intelligence
        stats_text = f"{s_val} / {d_val} / {i_val}"
        if ds or dd or di:
            stats_text += f" ({ds:+d}/{dd:+d}/{di:+d})"
        self._window.Element("char_stats").Update(stats_text)
        self._window.Element("stat_total").Update(
            f"{s_val + d_val + i_val} / {character.stat_cap()}"
        )

    def _set_status(self, message: str) -> None:
        self._window.Element("status_bar").Update(message)

    def _stop_with_status(self, message: str) -> bool:
        self._set_status(message)
        return False

    def _wait_for_target(self, timeout: int = 2000) -> bool:
        """Check the session again after Stealth returns a targeting cursor."""
        return (
            not self._stop_event.is_set()
            and WaitForTarget(timeout)
            and self._can_act()
        )

    def _target_object(self, serial: int, timeout: int = 2000) -> bool:
        """Report whether we sent a target so a second cursor can follow."""
        if not serial or not self._wait_for_target(timeout):
            return False
        TargetToObject(serial)
        return True

    def _try_auto_heal(self, hp: int, max_hp: int) -> None:
        if max_hp <= 0 or hp >= max_hp * self._HEAL_HP_RATIO:
            return
        now = dt.datetime.now()
        if (
            self._last_heal_time is not None
            and (now - self._last_heal_time).total_seconds() < 10.0
        ):
            return

        bandage_id = inventory.find_type(0x0E21)
        if bandage_id:
            logger.info("%s: auto-bandaging (HP %d/%d).", self._skill, hp, max_hp)
            CancelTarget()
            UseObject(bandage_id)
            self._target_object(Self())
            self._last_heal_time = now
            return

        if character.skill_value("Magery") >= 30.0 and character.mana() >= 11:
            logger.info(
                "%s: auto-healing with Magery (HP %d/%d).",
                self._skill,
                hp,
                max_hp,
            )
            CancelTarget()
            Cast("Greater Heal")
            self._target_object(Self(), timeout=3000)
            self._last_heal_time = now

    def _stop_disconnected(self) -> bool:
        self._stop_event.set()
        logger.warning("Stopping %s: character disconnected.", self._skill)
        return self._stop_with_status(f"Disconnected ({self._session_summary()})")

    def _can_act(self) -> bool:
        """Reject stale actions after a wait or a change of character."""
        if self._stop_event.is_set():
            return False
        current = character.identity()
        if not current:
            return self._stop_disconnected()
        if current != self.character_id:
            self._stop_event.set()
            logger.warning("Stopping %s: character changed.", self._skill)
            return self._stop_with_status(
                f"Character changed ({self._session_summary()})"
            )
        return True

    def _on_skill_cap(self) -> None:
        """Finish skill-specific work before the session stops at cap."""

    def _can_continue(self) -> bool:
        if character.dead():
            logger.warning("Stopping %s: character is dead.", self._skill)
            return self._stop_with_status(
                f"Character is dead ({self._session_summary()})"
            )
        if self._CHECK_LOW_HP:
            hp, max_hp = character.health()
            if max_hp > 0 and hp < max_hp * self._MIN_HP_RATIO:
                logger.warning(
                    "Stopping %s: low HP (%d/%d).", self._skill, hp, max_hp
                )
                return self._stop_with_status(
                    f"{self._skill}: low HP ({hp}/{max_hp}) "
                    f"({self._session_summary()})"
                )
            self._try_auto_heal(hp, max_hp)
            if self._stop_event.is_set():
                return False
        if self._current >= self._cap:
            log_event(
                "session.cap", "%s reached cap (%.1f).", self._skill, self._cap,
                cap=self._cap,
            )
            self._on_skill_cap()
            if self._stop_event.is_set():
                return False
            return self._stop_with_status(
                f"{self._skill} reached cap ({self._cap:.1f}) "
                f"({self._session_summary()})"
            )
        return True

    def _poll_session(self) -> bool:
        if not self._can_act():
            return False
        self._update_stats()
        return self._can_continue()

    def _wait_cooldown(self) -> bool:
        """Wait for skill cooldown while polling stats; return False if stopped."""
        deadline = dt.datetime.now() + dt.timedelta(seconds=self._wait_time)
        while not self._stop_event.is_set() and dt.datetime.now() < deadline:
            if not self._poll_session():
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
        with training_session(self._skill):
            self._run_session()

    def _run_session(self) -> None:
        try:
            log_event(
                "session.start",
                "%s: training started",
                self._skill,
                initial=self._initial,
                cap=self._cap,
            )
            while not self._stop_event.is_set():
                if not self._poll_session():
                    break
                self.perform_skill()
                if not self._wait_cooldown():
                    break
        except ConnectionError:
            self._stop_disconnected()
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "Trainer %s failed.", self._skill, extra={"event": "session.error"}
            )
            detail = str(exc).strip().replace("\n", " ")
            if len(detail) > 80:
                detail = f"{detail[:77]}..."
            self._window.Element("status_bar").Update(
                f"{self._skill}: error ({detail or type(exc).__name__})"
            )
        finally:
            set_training(self._window, False)
            log_event(
                "session.end",
                "%s: %s",
                self._skill,
                self._session_summary(),
                current=self._current,
                gain=self._gain,
                cap=self._cap,
            )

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
            target_id = targeting.first_mobile(noto)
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
        self._target_object(target_id)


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
        return inventory.find_type(inventory.ANY)

    def _get_target(self) -> int:
        if self._custom_target_id:
            return self._custom_target_id
        if not self._target_id:
            self._target_id = self._find_target_item()
            if self._target_id:
                logger.info(
                    "%s target item: %s (0x%X)",
                    self._skill,
                    GetName(self._target_id),
                    self._target_id,
                )
        return self._target_id

    def perform_skill(self) -> None:
        """Target an equipped or backpack item and apply the skill."""
        target_id = self._get_target()
        if not target_id:
            logger.warning("%s: no item found in hands or backpack.", self._skill)
            self._window.Element("status_bar").Update(
                f"{self._skill}: no item found in hands/backpack"
            )
            return
        CancelTarget()
        UseSkill(self._skill)
        self._target_object(target_id)
