"""Show what a training run reports in the trainer window."""

from gui.controls import stat_rows
from packages.base import format_duration
from packages.events import (
    Alert,
    CraftProgress,
    SessionTime,
    SkillLock,
    SkillProgress,
    StatProgress,
    StatTotal,
    Status,
    lock_state_name,
)


def _duration_left(minutes) -> str:
    if minutes is None:
        return "—"
    hours, mins = divmod(minutes, 60)
    return f"{hours}h {mins:02d}m" if hours else f"{mins}m"


def _show_skill(window, event: SkillProgress) -> None:
    rate = event.gain_per_hour
    for key, value in (
        ("skill_current", f"{event.effective:.1f}"),
        ("skill_real", f"{event.real:.1f}"),
        ("skill_cap", f"{event.cap:.1f}"),
        ("skill_progress", event.percent),
        ("skill_state", lock_state_name(event.lock_state)),
        ("skill_session", f"{event.gain:+.1f}"),
        ("skill_gain_rate", "—" if rate is None else f"{rate:.1f}"),
        ("skill_eta", _duration_left(event.minutes_left)),
    ):
        window.Element(key).Update(value)
    window.Element("training_plan").Update(skill_value=event.effective)


def _show_time(window, event: SessionTime) -> None:
    window.Element("session_clock").Update(f"Running {format_duration(event.seconds)}")
    hint = "Rate estimates available after 1 minute" if event.seconds < 60 else ""
    window.Element("rate_hint").Update(hint)


def _show_stats(window, event: StatProgress) -> None:
    rows = stat_rows(event.values, event.initial, event.lock_states)
    window.Element("char_stats").Update(rows)


_VIEWS = {
    Status: lambda window, e: window.Element("status_bar").Update(e.message),
    Alert: lambda window, e: window.Element("alert").Update(e.message),
    SkillLock: lambda window, e: window.Element("skill_state").Update(
        lock_state_name(e.state)
    ),
    SkillProgress: _show_skill,
    StatTotal: lambda window, e: window.Element("stat_total").Update(
        f"{e.total} / {e.cap}"
    ),
    StatProgress: _show_stats,
    SessionTime: _show_time,
    CraftProgress: lambda window, e: window.Element("craft_summary").Update(e.summary),
}


def show_event(window, event) -> None:
    """Update the window for one event; safe to call from a worker thread."""
    _VIEWS[type(event)](window, event)
