"""Progress reporting, rate estimates, stat limits and skill-lock management."""

import logging
from math import ceil
from time import monotonic

from gui.controls import lock_state_name, stat_rows
from logger import log_event
from packages.client import character

_STAT_LABELS = {"str": "Strength", "dex": "Dexterity", "int": "Intelligence"}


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


class ProgressMixin:
    """Track skill gain rate, ETA, stat targets and GUI progress widgets."""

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
        goal = self._cap if self._stop_at is None else min(self._cap, self._stop_at)
        if self._current >= goal:
            return 0
        rate = self._recent_rate()
        idle = self._rate_time - self._last_gain
        if not rate or rate < 0 or idle >= self._STALL_SECONDS:
            return None
        return ceil(round(goal - self._current, 4) * 60 / rate)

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
            self._window.Element("alert").Update(f"{self._skill}: no skill gain")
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
