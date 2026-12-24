"""Base classes for Ultima Online skill trainer threads."""

import logging
import threading
from math import ceil
from time import monotonic

from stealth import (
    Backpack,
    CancelTarget,
    Cast,
    GetDistance,
    GetName,
    Ignore,
    Self,
    SetFindDistance,
    TargetToObject,
    UseObject,
    UseSkill,
    WaitForTarget,
)

from gui.controls import lock_state_name, set_training, stat_rows
from logger import log_event, logger, training_session
from packages.client import character, inventory, journal, targeting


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


_STAT_LABELS = {"str": "Strength", "dex": "Dexterity", "int": "Intelligence"}


class BaseSkillTrainer(threading.Thread):
    """Base thread for training a UO skill with periodic UI updates."""

    _PROGRESS_SECONDS = 60
    _STALL_SECONDS = 600
    _RATE_HALF_LIFE = 180
    _CHECK_LOW_HP = False
    _MIN_HP_RATIO = 0.4
    _HEAL_HP_RATIO = 0.7
    # Journal replies as (cliloc, English fallback). ServUO sends them without a
    # skill check, so repeating the same target can never raise the skill.
    _REFUSALS = ()  # The target will not become usable.
    _RETRY_LATER = ()  # The target may work again after a while.
    _NOTICES = ()  # The problem is the character, not the target.
    _REFUSAL_SECONDS = 600.0
    _RETRY_SECONDS = 60.0
    _SKIP_SECONDS = 2.0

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
        self._effective = skill.current
        self._gain = 0.0
        self._cap = skill.cap
        self._stop_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._stop_reason = None
        self._stop_detail = None
        self._reset_clock()
        self._initial_stats = character.attributes()
        self._last_heal_time = None
        self._stat_limits = {}
        self._lowering_stats = set()
        self._locked_stats = set()
        self._stat_states = {}
        self._hint = ""
        self._logged_hint = ""
        self._had_skip = False
        self._skipped = False
        self._attempt = None  # (serials, journal index before the action)
        self._passed_over = {}  # serial: when to try it again

    def set_stat_limits(self, limits: dict) -> None:
        """Set positive STR, DEX and INT targets for this session."""
        self._stat_limits = {
            key: value
            for key, value in limits.items()
            if key in {"str", "dex", "int"} and type(value) is int and 1 <= value <= 255
        }
        # Only stats that start above target go down. A buff that lifts a stat
        # past its target later must not cost real points.
        self._lowering_stats = {
            key
            for key, value in zip(_STAT_LABELS, self._initial_stats)
            if value > self._stat_limits.get(key, value)
        }

    def _reset_clock(self) -> None:
        self._time_start = self._last_gain = self._last_report = monotonic()
        self._stalled = False
        self._rate_time = self._time_start
        self._rate_skill = self._current
        self._weighted_rate = 0.0

    def _session_summary(self) -> str:
        elapsed = monotonic() - self._time_start
        return f"{self._gain:+.1f} in {_format_duration(elapsed)}"

    def _gain_rate(self, elapsed: float) -> float:
        return self._gain * 3600 / elapsed if elapsed >= 1 else 0.0

    def _sample_rate(self, now: float) -> None:
        """Weight each interval by its duration, including polls with no gain."""
        seconds = now - self._rate_time
        if seconds <= 0:
            return
        decay = 2 ** (-seconds / self._RATE_HALF_LIFE)
        rate = (self._current - self._rate_skill) * 3600 / seconds
        self._weighted_rate = decay * self._weighted_rate + (1 - decay) * rate
        self._rate_time = now
        self._rate_skill = self._current

    def _recent_rate(self):
        """Remove startup bias once a minute of observations is available."""
        elapsed = self._rate_time - self._time_start
        if elapsed < 60:
            return None
        weight = 1 - 2 ** (-elapsed / self._RATE_HALF_LIFE)
        return round(self._weighted_rate / weight, 1)

    def _minutes_to_cap(self):
        if self._current >= self._cap:
            return 0
        rate = self._recent_rate()
        idle = self._rate_time - self._last_gain
        if not rate or rate < 0 or idle >= self._STALL_SECONDS:
            return None
        return ceil(round(self._cap - self._current, 4) * 60 / rate)

    def _session_fields(self, now: float) -> dict:
        elapsed = now - self._time_start
        return {
            "initial": self._initial,
            "current": self._current,
            "effective": self._effective,
            "cap": self._cap,
            "gain": self._gain,
            "gain_per_hour": round(self._gain_rate(elapsed), 1),
            "recent_gain_per_hour": self._recent_rate(),
            "estimated_minutes_to_cap": self._minutes_to_cap(),
            "elapsed_seconds": int(elapsed),
            "seconds_since_gain": int(now - self._last_gain),
            "stat_limits": dict(self._stat_limits),
            "locked_stats": sorted(self._locked_stats),
        }

    def _apply_stat_limits(self, values: dict) -> bool:
        """Move configured stats up or down to their targets, then lock them."""
        for stat, limit in self._stat_limits.items():
            value = values[stat]
            if value <= limit:
                self._lowering_stats.discard(stat)
            if value < limit:
                desired = character.STAT_UP
            elif stat in self._lowering_stats:
                desired = character.STAT_DOWN
            else:
                desired = character.STAT_LOCKED
            state = character.stat_lock_state(stat)
            if state != desired:
                character.set_stat_lock_state(stat, desired)
                for _ in range(5):
                    if self._stop_event.wait(0.1):
                        return False
                    state = character.stat_lock_state(stat)
                    if state == desired:
                        break
            if state != desired:
                log_event(
                    "session.stat_limit.error",
                    "%s: could not set %s stat state to %s",
                    self._skill,
                    _STAT_LABELS[stat],
                    lock_state_name(desired).lower(),
                    stat=stat,
                    target=limit,
                    value=value,
                    observed_state=state,
                )
                return self._stop_with_status(
                    "stat_limit",
                    f"{self._skill}: could not set {_STAT_LABELS[stat]} stat state",
                )

            self._stat_states[stat] = state
            if desired == character.STAT_LOCKED and stat not in self._locked_stats:
                self._locked_stats.add(stat)
                log_event(
                    "session.stat_limit",
                    "%s: %s reached %d and was locked",
                    self._skill,
                    _STAT_LABELS[stat],
                    limit,
                    stat=stat,
                    target=limit,
                    value=value,
                    state="locked",
                )
            elif desired != character.STAT_LOCKED:
                self._locked_stats.discard(stat)
        return True

    def _ensure_skill_up(self) -> bool:
        """Set the trained skill to Up before the first training action."""
        previous = state = character.skill_lock_state(self._skill)
        if state == character.STAT_UP:
            return True
        if state is not None:
            character.set_skill_lock_state(self._skill, character.STAT_UP)
            for _ in range(5):
                if self._stop_event.wait(0.1):
                    return False
                state = character.skill_lock_state(self._skill)
                if state == character.STAT_UP:
                    break
        if state != character.STAT_UP:
            log_event(
                "session.skill_lock.error",
                "%s: could not set the skill to Up",
                self._skill,
                level=logging.WARNING,
                skill=self._skill,
                observed_state=state,
            )
            return self._stop_with_status(
                "skill_lock", f"{self._skill}: could not set the skill to Up"
            )
        self._window.Element("skill_state").Update(lock_state_name(state))
        previous_name = lock_state_name(previous).lower()
        log_event(
            "session.skill_lock",
            "%s: skill state changed from %s to up",
            self._skill,
            previous_name,
            skill=self._skill,
            previous_state=previous_name,
            state="up",
        )
        return self._can_act()

    def _report_progress(self, now: float) -> None:
        stalled = (
            self._current < self._cap and now - self._last_gain >= self._STALL_SECONDS
        )
        if stalled and not self._stalled:
            log_event(
                "session.stalled",
                "%s: no skill gain for %s. Training continues.",
                self._skill,
                _format_duration(now - self._last_gain),
                level=logging.WARNING,
                **self._session_fields(now),
            )
        self._stalled = stalled
        if now - self._last_report >= self._PROGRESS_SECONDS:
            self._last_report = now
            log_event(
                "session.progress",
                "%s: %.1f/%.1f (%s)",
                self._skill,
                self._current,
                self._cap,
                self._session_summary(),
                **self._session_fields(now),
            )

    def _update_stats(self) -> None:
        skill = character.skill_stats(self._skill)
        now = monotonic()
        if skill.real > self._current:
            self._last_gain = now
        self._current = skill.real
        self._effective = skill.current
        self._sample_rate(now)
        self._cap = skill.cap
        self._gain = round(self._current - self._initial, 1)
        elapsed = now - self._time_start
        self._window.Element("skill_current").Update(f"{skill.current:.1f}")
        self._window.Element("skill_real").Update(f"{self._current:.1f}")
        self._window.Element("skill_cap").Update(f"{self._cap:.1f}")
        self._window.Element("training_plan").Update(skill_value=self._effective)
        self._window.Element("skill_progress").Update(skill.progress)
        self._window.Element("skill_state").Update(
            lock_state_name(character.shown_skill_lock_state(self._skill))
        )

        self._window.Element("skill_session").Update(f"{self._gain:+.1f}")
        recent = self._recent_rate()
        self._window.Element("skill_gain_rate").Update(
            "—" if recent is None else f"{recent:.1f}"
        )
        minutes = self._minutes_to_cap()
        eta = "—"
        if minutes is not None:
            hours, mins = divmod(minutes, 60)
            eta = f"{hours}h {mins:02d}m" if hours else f"{mins}m"
        self._window.Element("skill_eta").Update(eta)
        s_val, d_val, i_val = character.attributes()
        self._window.Element("stat_total").Update(
            f"{s_val + d_val + i_val} / {character.stat_cap()}"
        )
        if not self._apply_stat_limits({"str": s_val, "dex": d_val, "int": i_val}):
            return
        for key in _STAT_LABELS:
            if key not in self._stat_limits:
                self._stat_states[key] = character.stat_lock_state(key)
        self._window.Element("char_stats").Update(
            stat_rows((s_val, d_val, i_val), self._initial_stats, self._stat_states)
        )
        self._report_progress(now)
        self._window.Element("session_clock").Update(
            f"Running {_format_duration(elapsed)}"
        )
        hint = "Rate estimates available after 1 minute" if elapsed < 60 else ""
        self._window.Element("rate_hint").Update(hint)
        status = self._activity()
        if self._stalled:
            status += f" - No skill gain for {_format_duration(now - self._last_gain)}"
        self._set_running_status(status)

    def _activity(self) -> str:
        return self._hint or f"Training {self._skill}"

    def _show_hint(self, message: str) -> None:
        """Keep a message visible until the next action, logging it once."""
        self._hint = f"{self._skill}: {message}"
        self._set_running_status(self._hint)
        if self._hint != self._logged_hint:
            self._logged_hint = self._hint
            logger.warning("%s", self._hint)

    def _skip(self, message: str) -> None:
        """Explain why nothing was done and check again soon."""
        self._skipped = True
        self._had_skip = True
        self._show_hint(message)

    def _begin_attempt(self, *serials: int) -> None:
        """Mark the journal before an action so its replies can be read later."""
        self._attempt = serials, journal.high_index()

    def _review_attempt(self) -> tuple:
        """Pass over targets the server refused; return the new journal lines."""
        if self._attempt is None:
            return ()
        (serials, start), self._attempt = self._attempt, None
        lines = journal.lines_since(start)
        if not lines:
            return ()
        if serials:
            for messages, seconds in (
                (self._REFUSALS, self._REFUSAL_SECONDS),
                (self._RETRY_LATER, self._RETRY_SECONDS),
            ):
                reply = journal.first_match(lines, messages)
                if reply:
                    self._pass_over(
                        self._refused_serial(serials, lines), reply, seconds
                    )
                    return lines
        reply = journal.first_match(lines, self._NOTICES)
        if reply:
            self._show_hint(reply)
        return lines

    def _refused_serial(self, serials: tuple, _lines: tuple) -> int:
        """Choose which of the attempted targets a refusal is about."""
        return serials[0]

    def _pass_over(self, serial: int, reply: str, seconds: float) -> None:
        """Leave a target alone for a while; a picked one is only reported."""
        if serial == self._custom_target_id:
            self._show_hint(f"picked target - {reply}")
            return
        self._passed_over[serial] = monotonic() + seconds
        logger.info("%s: passing over 0x%X (%s)", self._skill, serial, reply)

    def _usable(self, serial: int) -> bool:
        return self._passed_over.get(serial, 0) <= monotonic()

    def _excluded(self) -> tuple:
        return tuple(item for item in self._passed_over if not self._usable(item))

    def _set_status(self, message: str) -> None:
        self._window.Element("status_bar").Update(message)

    def _set_running_status(self, message: str) -> None:
        """Update the status bar only while the session has not stopped."""
        with self._stop_lock:
            if self._stop_reason is None:
                self._set_status(message)

    def _stop_with_status(self, reason: str, message: str) -> bool:
        """Keep the first stop cause even if cleanup encounters another issue."""
        with self._stop_lock:
            if self._stop_reason is None:
                self._stop_reason = reason
                self._stop_detail = message
                self._stop_event.set()
                self._set_status(message)
        return False

    def _wait_for_target(self, timeout: int = 2000) -> bool:
        """Check the session again after Stealth returns a targeting cursor."""
        return (
            not self._stop_event.is_set() and WaitForTarget(timeout) and self._can_act()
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
        now = monotonic()
        if self._last_heal_time is not None and now - self._last_heal_time < 10.0:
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
        log_event(
            "session.disconnected",
            "Stopping %s: character disconnected.",
            self._skill,
            level=logging.WARNING,
        )
        return self._stop_with_status(
            "disconnected", f"Disconnected ({self._session_summary()})"
        )

    def _can_act(self) -> bool:
        """Reject stale actions after a wait or a change of character."""
        if self._stop_event.is_set():
            return False
        current = character.identity()
        if not current:
            return self._stop_disconnected()
        if current != self.character_id:
            logger.warning("Stopping %s: character changed.", self._skill)
            return self._stop_with_status(
                "character_changed",
                f"Character changed ({self._session_summary()})"
            )
        return True

    def _on_skill_cap(self) -> None:
        """Finish skill-specific work before the session stops at cap."""

    def _can_continue(self) -> bool:
        if character.dead():
            logger.warning("Stopping %s: character is dead.", self._skill)
            return self._stop_with_status(
                "dead",
                f"Character is dead ({self._session_summary()})"
            )
        if self._CHECK_LOW_HP:
            hp, max_hp = character.health()
            if max_hp > 0 and hp < max_hp * self._MIN_HP_RATIO:
                logger.warning("Stopping %s: low HP (%d/%d).", self._skill, hp, max_hp)
                return self._stop_with_status(
                    "low_hp",
                    f"{self._skill}: low HP ({hp}/{max_hp}) ({self._session_summary()})"
                )
            self._try_auto_heal(hp, max_hp)
            if self._stop_event.is_set():
                return False
        if self._current >= self._cap:
            log_event(
                "session.cap",
                "%s reached cap (%.1f).",
                self._skill,
                self._cap,
                cap=self._cap,
            )
            self._on_skill_cap()
            if self._stop_event.is_set():
                return False
            return self._stop_with_status(
                "skill_cap",
                f"{self._skill} reached cap ({self._cap:.1f}) "
                f"({self._session_summary()})"
            )
        return True

    def _poll_session(self) -> bool:
        if not self._can_act():
            return False
        self._update_stats()
        if self._stop_event.is_set():
            return False
        return self._can_continue()

    def _cooldown_seconds(self) -> float:
        """Return the wait before the next skill action."""
        if self._skipped:
            return min(self._wait_time, self._SKIP_SECONDS)
        return self._wait_time

    def _wait_cooldown(self) -> bool:
        """Wait for skill cooldown while polling stats; return False if stopped."""
        deadline = monotonic() + self._cooldown_seconds()
        while not self._stop_event.is_set() and monotonic() < deadline:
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
        self._reset_clock()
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
                stat_limits=dict(self._stat_limits),
            )
            skill_checked = False
            while not self._stop_event.is_set():
                if not self._poll_session():
                    break
                if not skill_checked:
                    if not self._ensure_skill_up():
                        break
                    skill_checked = True
                self._hint = ""
                self._skipped = False
                self._review_attempt()
                self.perform_skill()
                if not self._skipped and not self._hint and self._had_skip:
                    self._had_skip = False
                    self._logged_hint = ""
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
            self._stop_with_status(
                "error", f"{self._skill}: error ({detail or type(exc).__name__})"
            )
        finally:
            try:
                self._finish_session()
            except Exception:  # noqa: BLE001 - always release the GUI controls
                logger.exception("Could not finalize %s session", self._skill)
            set_training(self._window, False)
            log_event(
                "session.end",
                "%s: %s",
                self._skill,
                self._session_summary(),
                stop_reason=self._stop_reason or "interrupted",
                stop_detail=self._stop_detail,
                **self._session_fields(monotonic()),
            )

    def _finish_session(self) -> None:
        """Finalize skill-specific counters before writing the session summary."""

    def terminate(self, reason="manual") -> None:
        """Signal the trainer thread to stop and update the status bar."""
        self._stop_with_status(reason, f"Stopped ({self._session_summary()})")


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
            for target_id in targeting.mobile_ids(noto):
                if (
                    not target_id
                    or target_id == Self()
                    or not self._usable(target_id)
                    or not self._accepts(target_id)
                ):
                    continue
                logger.info(
                    "%s target found: %s (0x%X)",
                    self._skill,
                    GetName(target_id),
                    target_id,
                )
                return target_id
        return 0

    def _accepts(self, _serial: int) -> bool:
        """Reject mobiles that can never raise the skill, before using it."""
        return True

    def _no_target(self, wanted: str = "target") -> None:
        reason = f"no nearby {wanted} found"
        if self._excluded():
            reason += " (the others were refused)"
        self._skip(reason)

    def _get_target(self) -> int:
        if self._custom_target_id:
            return self._custom_target_id
        if (
            self._target_id
            and self._usable(self._target_id)
            and 0 <= GetDistance(self._target_id) <= self._SEARCH_DISTANCE
            and self._accepts(self._target_id)
        ):
            return self._target_id
        self._target_id = self._find_nearby_target()
        return self._target_id

    def perform_skill(self) -> None:
        """Target a nearby mobile and apply the skill."""
        target_id = self._get_target()
        if not target_id:
            self._no_target()
            return
        CancelTarget()
        self._begin_attempt(target_id)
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
        excluded = self._excluded()
        for item_id in inventory.held():
            if item_id not in excluded:
                return item_id
        item_id = inventory.find_type(inventory.ANY)
        if item_id not in excluded:
            return item_id
        return next(
            (
                item
                for item in inventory.find_ids(Backpack())
                if item not in excluded
            ),
            0,
        )

    def _get_target(self) -> int:
        if self._custom_target_id:
            return self._custom_target_id
        if not (
            self._target_id
            and self._usable(self._target_id)
            and inventory.exists(self._target_id)
        ):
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
            self._skip("no usable item found in hands/backpack")
            return
        CancelTarget()
        self._begin_attempt(target_id)
        UseSkill(self._skill)
        self._target_object(target_id)
