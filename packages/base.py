import datetime as dt
import threading

from logger import logger
from stealth import (
    CancelTarget,
    Connected,
    Dead,
    FindItem,
    FindNotoriety,
    GetDistance,
    GetName,
    GetSkillCap,
    GetSkillCurrentValue,
    GetSkillValue,
    Ignore,
    Self,
    SetFindDistance,
    TargetToObject,
    UseSkill,
    WaitForTarget,
)


class BaseSkillTrainer(threading.Thread):
    """Base thread for training a UO skill with periodic UI updates."""

    def __init__(
        self,
        window,
        skill_name: str,
        wait_time: float = 11.0,
        poll_interval: float = 0.5,
    ) -> None:
        super().__init__(daemon=True)
        self._skill = skill_name
        self._wait_time = wait_time
        self._poll_interval = poll_interval
        self._window = window
        self._initial = float(GetSkillValue(self._skill))
        self._current = self._initial
        self._gain = 0.0
        self._cap = float(GetSkillCap(self._skill))
        self._stop_event = threading.Event()
        self._time_start = dt.datetime.now()

    def _update_stats(self) -> None:
        self._current = float(GetSkillValue(self._skill))
        self._cap = float(GetSkillCap(self._skill))
        elapsed = int((dt.datetime.now() - self._time_start).total_seconds())

        self._window.Element("status_bar").Update(f"Running for {elapsed} seconds")
        self._window.Element("skill_current").Update(f"{float(GetSkillCurrentValue(self._skill)):.1f}")
        self._window.Element("skill_real").Update(f"{self._current:.1f}")
        self._window.Element("skill_cap").Update(f"{self._cap:.1f}")
        pct = min(100.0, (self._current / self._cap) * 100.0) if self._cap > 0 else 0.0
        self._window.Element("skill_progress").Update(pct)

        if self._current > self._initial:
            self._gain = self._current - self._initial
        self._window.Element("skill_session").Update(f"{self._gain:.1f}")

    def _can_continue(self) -> bool:
        if not Connected():
            logger.warning("Stopping %s: character disconnected.", self._skill)
            self._window.Element("status_bar").Update("Disconnected")
            return False
        if Dead():
            logger.warning("Stopping %s: character is dead.", self._skill)
            self._window.Element("status_bar").Update("Character is dead")
            return False
        if self._current >= self._cap:
            logger.info("%s reached cap (%.1f).", self._skill, self._cap)
            self._window.Element("status_bar").Update(
                f"{self._skill} reached cap ({self._cap:.1f})"
            )
            return False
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
            self._window.Element("toggle").Update(running=False)

    def terminate(self) -> None:
        self._stop_event.set()
        self._window.Element("status_bar").Update("Stopped")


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
        super().__init__(window, skill_name=skill_name, wait_time=wait_time, poll_interval=poll_interval)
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
        if self._target_id:
            dist = GetDistance(self._target_id)
            if 0 <= dist <= self._SEARCH_DISTANCE:
                return self._target_id
        self._target_id = self._find_nearby_target()
        return self._target_id

    def perform_skill(self) -> None:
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
