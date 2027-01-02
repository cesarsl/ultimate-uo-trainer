"""What a training run reports while it works.

Trainers, queues and the reconnector send these to one ``emit`` callable from
the worker thread. They know nothing about who listens or how it is shown.
"""

from __future__ import annotations

from typing import Any, Callable, NamedTuple


class Status(NamedTuple):
    """What the run is doing now, or why it ended."""

    message: str


class Alert(NamedTuple):
    """Something that needs a user who may not be looking."""

    message: str


class SkillLock(NamedTuple):
    """The trained skill's lock state changed."""

    state: int | None


class SkillProgress(NamedTuple):
    """The trained skill and this session's pace."""

    real: float
    effective: float  # Includes temporary modifiers.
    cap: float
    percent: float
    lock_state: int | None
    gain: float
    gain_per_hour: float | None  # None until there is enough data.
    minutes_left: int | None  # None when it cannot be estimated.


class StatTotal(NamedTuple):
    """The sum of the character's stats and its limit."""

    total: int
    cap: int


class StatProgress(NamedTuple):
    """The character's stats, in STR, DEX, INT order."""

    values: tuple[int, int, int]
    initial: tuple[int, int, int]
    lock_states: dict[str, int | None]


class SessionTime(NamedTuple):
    """How long this session has been training."""

    seconds: float


class CraftProgress(NamedTuple):
    """Counters for this session's crafts, by field name."""

    summary: dict[str, str]


Emit = Callable[[Any], None]


def lock_state_name(state) -> str:
    """Name a skill or stat lock state; unknown values show a dash."""
    return {0: "Up", 1: "Down", 2: "Locked"}.get(state, "—")
