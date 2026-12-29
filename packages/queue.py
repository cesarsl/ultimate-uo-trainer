"""Sequential multi-skill training queue using standard trainer sessions."""

from __future__ import annotations

import logging
import threading
from typing import NamedTuple

from logger import log_event, logger
from packages.client import character
from packages.registry import (
    SKILL_TRAINERS,
    supports_containers,
    supports_output_container,
    supports_walk_radius,
)

_COMPLETED_REASONS = frozenset(("skill_cap", "skill_target"))
_CANONICAL_SKILLS = {name.casefold(): name for name in SKILL_TRAINERS}


class QueueStep(NamedTuple):
    """One skill to train until its target (or character cap when None)."""

    skill: str
    target: float | None = None


def parse_queue_spec(spec: str) -> list[QueueStep]:
    """Parse a comma-separated queue spec like ``Hiding:30, Stealth:100``."""
    steps: list[QueueStep] = []
    for raw in spec.split(","):
        entry = raw.strip()
        if not entry:
            continue
        if ":" in entry:
            skill_text, target_text = entry.split(":", 1)
            skill_key = skill_text.strip().casefold()
            try:
                target = float(target_text.strip())
            except ValueError as exc:
                raise ValueError(f"Invalid target value in {entry!r}") from exc
            if not 0.0 < target <= 120.0:
                raise ValueError(f"Target must be in (0, 120]: {entry!r}")
        else:
            skill_key = entry.casefold()
            target = None
        skill = _CANONICAL_SKILLS.get(skill_key)
        if skill is None:
            raise ValueError(f"Unknown skill: {entry!r}")
        steps.append(QueueStep(skill=skill, target=target))
    if not steps:
        raise ValueError("Queue specification is empty.")
    return steps


class SkillQueue:
    """Run multiple skill trainers in order until each reaches its goal."""

    def __init__(
        self,
        window,
        steps: list[QueueStep],
        *,
        expected_character_id: str = "",
        stat_limits: dict | None = None,
        walk_radius: int | None = None,
        resource_container_id: int = 0,
        output_container_id: int = 0,
        on_step=None,
    ) -> None:
        if not steps:
            raise ValueError("At least one queue step is required.")
        for step in steps:
            if step.skill not in SKILL_TRAINERS:
                raise ValueError(f"Unknown skill: {step.skill!r}")
            if step.target is not None and not 0.0 < step.target <= 120.0:
                raise ValueError(f"Invalid target {step.target!r} for {step.skill}")
        self._window = window
        self._steps = list(steps)
        self._expected_character_id = expected_character_id
        self._stat_limits = dict(stat_limits or {})
        self._walk_radius = walk_radius
        self._resource_container_id = resource_container_id
        self._output_container_id = output_container_id
        self._on_step = on_step
        self._stop_event = threading.Event()
        self._active = None
        self._lock = threading.Lock()
        self.completed: list[QueueStep] = []
        self.stop_reason = None
        self.stop_detail = ""

    def terminate(self, reason: str = "manual") -> None:
        """Stop the queue and forward termination to the active trainer."""
        with self._lock:
            self._stop_event.set()
            if self.stop_reason is None:
                self.stop_reason = reason
            active = self._active
        if active is not None:
            active.terminate(reason)

    def _check_character(self) -> tuple[str, str]:
        current = character.identity()
        if not current:
            return "disconnected", "client disconnected"
        if self._expected_character_id and current != self._expected_character_id:
            return "character_changed", "character changed"
        return "", ""

    def _apply_options(self, trainer, step: QueueStep) -> None:
        trainer._stop_at = step.target
        trainer._reset_controls = False
        if self._stat_limits:
            trainer.set_stat_limits(self._stat_limits)
        if self._walk_radius is not None and supports_walk_radius(step.skill):
            trainer._walk_radius = self._walk_radius
        if supports_containers(step.skill):
            trainer._resource_container_id = self._resource_container_id
        if supports_output_container(step.skill):
            trainer._output_container_id = self._output_container_id

    def run(self) -> str:
        """Execute queued steps sequentially and return the final stop reason."""
        log_event(
            "queue.start",
            "Queue started with %d step(s)",
            len(self._steps),
            steps=[
                {"skill": step.skill, "target": step.target} for step in self._steps
            ],
        )
        final_reason = "completed"
        detail = ""
        try:
            for index, step in enumerate(self._steps, 1):
                if self._stop_event.is_set():
                    final_reason = self.stop_reason or "manual"
                    break
                reason, detail = self._check_character()
                if reason:
                    final_reason = reason
                    break
                stats = character.skill_stats(step.skill)
                if stats.cap <= 0:
                    final_reason = "skill_unavailable"
                    detail = f"{step.skill} cap unavailable ({stats.cap:.1f})"
                    break
                goal = stats.cap if step.target is None else min(stats.cap, step.target)
                if stats.real >= goal:
                    logger.info(
                        "Queue step %d/%d skipped: %s already at %.1f (goal %.1f)",
                        index,
                        len(self._steps),
                        step.skill,
                        stats.real,
                        goal,
                    )
                    self.completed.append(step)
                    continue
                trainer = SKILL_TRAINERS[step.skill](self._window)
                current = getattr(trainer, "character_id", "")
                if not current:
                    final_reason, detail = "disconnected", "client disconnected"
                    break
                if (
                    self._expected_character_id
                    and current != self._expected_character_id
                ):
                    final_reason, detail = "character_changed", "character changed"
                    break
                self._apply_options(trainer, step)
                with self._lock:
                    if self._stop_event.is_set():
                        final_reason = self.stop_reason or "manual"
                        break
                    self._active = trainer
                log_event(
                    "queue.step",
                    "Queue step %d/%d: %s -> %.1f",
                    index,
                    len(self._steps),
                    step.skill,
                    goal,
                    skill=step.skill,
                    target=goal,
                    index=index,
                    total=len(self._steps),
                )
                if self._on_step is not None:
                    self._on_step(step.skill, stats.current)
                try:
                    trainer.run()
                finally:
                    with self._lock:
                        self._active = None
                step_reason = trainer._stop_reason or "interrupted"
                if step_reason in _COMPLETED_REASONS:
                    self.completed.append(step)
                    continue
                if getattr(trainer, "_goal_reached", False):
                    self.completed.append(step)
                final_reason = step_reason
                detail = getattr(trainer, "_stop_detail", "") or step.skill
                break
        except ConnectionError:
            final_reason = "disconnected"
            detail = "client disconnected"
        except Exception as exc:  # noqa: BLE001
            logger.exception("Skill queue failed.")
            final_reason = "error"
            detail = str(exc).strip() or type(exc).__name__
        finally:
            self.stop_reason = final_reason
            self.stop_detail = detail
            log_event(
                "queue.end",
                "Queue finished (%s): %d/%d completed",
                final_reason,
                len(self.completed),
                len(self._steps),
                level=logging.INFO if final_reason == "completed" else logging.WARNING,
                stop_reason=final_reason,
                stop_detail=detail,
                completed=len(self.completed),
                total=len(self._steps),
            )
        return final_reason
