"""Base skill trainer thread lifecycle, refusal tracking and auto-heal."""

import logging
import threading
from time import monotonic

from stealth import (
    CancelTarget,
    Cast,
    Self,
    TargetToObject,
    UseObject,
    UseSkill,
    WaitForTarget,
)

from logger import log_event, logger, training_session
from packages.base.options import ResumeState, RunOptions, SessionResult
from packages.base.progress import ProgressMixin
from packages.client import character, inventory, journal
from packages.events import Emit, Status

# The user asked for these stops, so they need no alert.
USER_STOP_REASONS = frozenset(("manual", "window_closed"))


class BaseSkillTrainer(ProgressMixin):
    """Base trainer for a UO skill with periodic UI updates."""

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
    # Any target behind a wall or out of view, whatever the skill.
    _UNSEEN = (
        (500237, "Target cannot be seen."),
        (500237, "Target can not be seen."),
    )
    _NOTICES = ()  # The problem is the character, not the target.
    _REFUSAL_SECONDS = 600.0
    _RETRY_SECONDS = 60.0
    _SKIP_SECONDS = 2.0
    _SKILL_READY_TIMEOUT = 10.0
    _SKILL_READY_POLL = 0.5

    def __init__(
        self,
        emit: Emit,
        skill_name: str,
        wait_time: float = 11.0,
        poll_interval: float = 0.5,
        target_id: int = 0,
    ) -> None:
        self.character_id = character.identity()
        self._character_name = character.name() if self.character_id else ""
        self._skill = skill_name
        self._wait_time = wait_time
        self._poll_interval = poll_interval
        self._options = RunOptions(target_id=target_id)
        self._custom_target_id = target_id
        self._emit = emit
        skill = character.skill_stats(self._skill)
        self._initial = skill.real
        self._current = self._initial
        self._effective = skill.current
        self._gain = 0.0
        self._cap = skill.cap
        self._stop_at = None
        self._stop_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._close_event = threading.Event()
        self._stop_reason = None
        self._stop_detail = None
        self._goal_reached = False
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
                ((*self._RETRY_LATER, *self._UNSEEN), self._RETRY_SECONDS),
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
        self._emit(Status(message))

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
                f"Character changed ({self._session_summary()})",
            )
        return True

    def _on_skill_cap(self) -> None:
        """Finish skill-specific work before the session stops at cap."""

    def _can_continue(self) -> bool:
        if character.dead():
            logger.warning("Stopping %s: character is dead.", self._skill)
            return self._stop_with_status(
                "dead",
                f"Character is dead ({self._session_summary()})",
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
        goal = self._cap if self._stop_at is None else min(self._cap, self._stop_at)
        if goal > 0 and self._current >= goal:
            reason = "skill_target" if goal < self._cap else "skill_cap"
            label = "target" if reason == "skill_target" else "cap"
            self._goal_reached = True
            log_event(
                f"session.{label}",
                "%s reached %s (%.1f).",
                self._skill,
                label,
                goal,
                cap=self._cap,
                target=goal,
            )
            self._on_skill_cap()
            if self._stop_event.is_set():
                return False
            return self._stop_with_status(
                reason,
                f"{self._skill} reached {label} ({goal:.1f}) "
                f"({self._session_summary()})",
            )
        return True

    def _poll_session(self) -> bool:
        if not self._can_act():
            return False
        self._update_stats()
        if self._stop_event.is_set():
            return False
        return self._can_continue()

    def _wait_for_skill_cap(self) -> bool:
        """Wait briefly for an unloaded client to report a positive skill cap."""
        deadline = monotonic() + self._SKILL_READY_TIMEOUT
        while self._cap <= 0 and not self._stop_event.is_set():
            if monotonic() >= deadline:
                return self._stop_with_status(
                    "skill_unavailable",
                    f"{self._skill} cap unavailable ({self._cap:.1f})",
                )
            if self._stop_event.wait(self._SKILL_READY_POLL):
                return False
            if not self._poll_session():
                return False
        return not self._stop_event.is_set()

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

    def run(self) -> SessionResult:
        """Run the skill training loop until stopped or cap is reached."""
        self._reset_clock()
        with training_session(self._skill):
            self._run_session()
        return SessionResult(
            reason=self._stop_reason or "interrupted",
            detail=self._stop_detail or "",
            goal_reached=self._goal_reached,
        )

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
                if self._cap <= 0 and not self._wait_for_skill_cap():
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
            except Exception:  # noqa: BLE001 - always log the session's end
                logger.exception("Could not finalize %s session", self._skill)
            log_event(
                "session.end",
                "%s: %s",
                self._skill,
                self._session_summary(),
                stop_reason=self._stop_reason or "interrupted",
                stop_detail=self._stop_detail,
                character_id=self.character_id,
                character_name=self._character_name,
                **self._session_fields(monotonic()),
            )

    def configure(self, options: RunOptions) -> None:
        """Apply the run's options before it starts.

        Subclasses extend this with the options only they use.
        """
        self._options = options
        self._stop_at = options.stop_at
        self._custom_target_id = options.target_id
        self.set_stat_limits(options.stat_limits)

    def resume_from(self, previous) -> None:
        """Take over the options of a session that ended with a disconnect."""
        self.configure(previous._options)

    def resume_state(self) -> ResumeState:
        """Return the public state needed to verify and resume after a drop."""
        return ResumeState(target_id=self._custom_target_id)

    def _wait_for_cleanup(self, seconds: float) -> bool:
        """Wait for a pending action during stop cleanup; False if closed."""
        if seconds <= 0:
            return not self._close_event.is_set()
        return not self._close_event.wait(seconds)

    def _finish_session(self) -> None:
        """Finalize skill-specific counters before writing the session summary."""

    def terminate(self, reason="manual") -> None:
        """Signal the trainer thread to stop and update the status bar."""
        if reason == "window_closed":
            self._close_event.set()
        self._stop_with_status(reason, f"Stopped ({self._session_summary()})")
