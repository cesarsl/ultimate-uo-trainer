"""Run one skill, or several in order, using standard trainer sessions."""

from __future__ import annotations

import logging
import threading
from dataclasses import replace
from typing import NamedTuple

from logger import log_event, logger
from packages.base.options import RunOptions
from packages.base.trainer import USER_STOP_REASONS
from packages.client import character, inventory
from packages.events import Emit
from packages.registry import SKILL_TRAINERS

_COMPLETED_REASONS = frozenset(("skill_cap", "skill_target"))
# These end the queue even when it may continue past failed steps.
_FINAL_REASONS = frozenset(
    (
        "manual",
        "window_closed",
        "interrupted",
        "disconnected",
        "character_changed",
        "dead",
        "low_hp",
        "danger",
    )
)
_CANONICAL_SKILLS = {name.casefold(): name for name in SKILL_TRAINERS}


class QueueStep(NamedTuple):
    """One skill to train until its target (or character cap when None)."""

    skill: str
    target: float | None = None


class QueuePlan(NamedTuple):
    """Steps chosen by the user and how to treat a failed one."""

    steps: list[QueueStep]
    continue_on_failure: bool = False


class StepResult(NamedTuple):
    """Outcome of one step: completed, skipped (already at goal) or failed."""

    step: QueueStep
    status: str
    reason: str = ""
    detail: str = ""

    @property
    def has_problem(self) -> bool:
        """Include steps that reached their goal but could not finish cleanly."""
        return self.status == "failed" or bool(
            self.reason and self.reason not in _COMPLETED_REASONS
        )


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
        emit: Emit,
        steps: list[QueueStep],
        *,
        expected_character_id: str = "",
        options: RunOptions | None = None,
        continue_on_failure: bool = False,
        on_step=None,
        reconnector=None,
    ) -> None:
        if not steps:
            raise ValueError("At least one queue step is required.")
        for step in steps:
            if step.skill not in SKILL_TRAINERS:
                raise ValueError(f"Unknown skill: {step.skill!r}")
            if step.target is not None and not 0.0 < step.target <= 120.0:
                raise ValueError(f"Invalid target {step.target!r} for {step.skill}")
        self._emit = emit
        self._steps = list(steps)
        self._expected_character_id = expected_character_id
        self._options = options or RunOptions()
        self._continue_on_failure = continue_on_failure
        self._on_step = on_step
        self._reconnector = reconnector
        self._stop_event = threading.Event()
        self._active = None
        self._trained = False  # The last attempt got as far as training.
        self._lock = threading.Lock()
        self.results: list[StepResult] = []
        self.stop_reason = None
        self.stop_detail = ""

    @property
    def completed(self) -> list[QueueStep]:
        """Return the steps at their goal, including those skipped."""
        return [result.step for result in self.results if result.status != "failed"]

    @property
    def problems(self) -> list[StepResult]:
        """Return the steps that failed or could not finish cleanly."""
        return [result for result in self.results if result.has_problem]

    def _count(self, status: str) -> int:
        return sum(result.status == status for result in self.results)

    def summary(self) -> str:
        """Describe a finished queue in one line."""
        counts = [f"{self._count('completed')} completed"]
        for count, label in (
            (self._count("skipped"), "already at target"),
            (self._count("failed"), "failed"),
            (len(self._steps) - len(self.results), "not finished"),
        ):
            if count:
                counts.append(f"{count} {label}")
        text = f"Queue finished ({self.stop_reason}): {', '.join(counts)}"
        if self.stop_reason == "completed_with_problems":
            names = ", ".join(
                f"{result.step.skill} ({result.reason})" for result in self.problems
            )
            text += f" — check {names}"
        elif self.stop_reason != "completed" and self.stop_detail:
            text += f" — {self.stop_detail}"
        return text

    def alert(self) -> str:
        """Return the text that tells an absent user the run is over."""
        return "Queue finished"

    def _log(self, event: str, message: str, *args, **fields) -> None:
        log_event(event, message, *args, **fields)

    def _may_resume(self, result: StepResult) -> bool:
        return self._reconnector is not None and result.reason == "disconnected"

    def _may_continue(self, reason: str) -> bool:
        return self._continue_on_failure and reason not in _FINAL_REASONS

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

    def _step_options(self, step: QueueStep) -> RunOptions:
        # A picked target belongs to one skill, so queued steps never use it.
        return replace(self._options, stop_at=step.target, target_id=0)

    def _check_goal(self, index: int, step: QueueStep, stats, goal: float):
        """Return the step's result when there is nothing to train."""
        if stats.cap <= 0:
            detail = f"{step.skill} cap unavailable ({stats.cap:.1f})"
            return StepResult(step, "failed", "skill_unavailable", detail)
        if stats.real >= goal:
            logger.info(
                "Queue step %d/%d skipped: %s already at %.1f (goal %.1f)",
                index,
                len(self._steps),
                step.skill,
                stats.real,
                goal,
            )
            return StepResult(step, "skipped")
        return None

    def _record_failure(self, step: QueueStep, reason: str, detail: str) -> None:
        self.results.append(StepResult(step, "failed", reason, detail))
        self._log(
            "queue.step_failed",
            "Queue step failed: %s (%s)",
            step.skill,
            reason,
            level=logging.WARNING,
            skill=step.skill,
            stop_reason=reason,
            stop_detail=detail,
        )

    def _attempt(self, index: int, step: QueueStep, previous) -> tuple:
        """Train one step once; return its result and the last trainer used.

        A result without a status ended before any training. ``previous`` is
        the trainer that dropped when the step is being resumed.
        """
        self._trained = False
        reason, detail = self._check_character()
        if reason:
            return StepResult(step, "", reason, detail), previous
        stats = character.skill_stats(step.skill)
        goal = stats.cap if step.target is None else min(stats.cap, step.target)
        result = self._check_goal(index, step, stats, goal)
        if result is not None:
            return result, previous
        trainer = SKILL_TRAINERS[step.skill](self._emit)
        current = getattr(trainer, "character_id", "")
        if not current:
            result = StepResult(step, "", "disconnected", "client disconnected")
            return result, previous
        if self._expected_character_id and current != self._expected_character_id:
            result = StepResult(step, "", "character_changed", "character changed")
            return result, previous
        trainer.configure(self._step_options(step))
        if previous is not None:
            trainer.resume_from(previous)
        with self._lock:
            if self._stop_event.is_set():
                return StepResult(step, "", self.stop_reason or "manual"), previous
            self._active = trainer
        self._log(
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
            resumed=previous is not None,
        )
        if self._on_step is not None:
            self._on_step(step.skill, stats.current, index, len(self.problems))
        try:
            inventory.forget_unconfirmed_moves()
            self._trained = True
            trainer.run()
        finally:
            with self._lock:
                self._active = None
        reason = trainer._stop_reason or "interrupted"
        if reason in _COMPLETED_REASONS:
            return StepResult(step, "completed", reason), trainer
        detail = getattr(trainer, "_stop_detail", "") or step.skill
        if getattr(trainer, "_goal_reached", False):
            status = "completed"
        else:
            status = "" if reason in USER_STOP_REASONS else "failed"
        return StepResult(step, status, reason, detail), trainer

    def _run_step(self, index: int, step: QueueStep) -> tuple[str, str]:
        """Train one step, resuming after drops; return why the queue must end."""
        previous = None
        inventory.forget_unconfirmed_moves()
        while True:
            try:
                result, previous = self._attempt(index, step, previous)
            except ConnectionError:
                result = StepResult(step, "", "disconnected", "client disconnected")
            if not self._may_resume(result):
                break
            self._trained = False
            reason, detail = self._reconnector.wait(
                self._stop_event, step.skill, previous
            )
            if self._stop_event.is_set():
                if result.status == "completed":
                    self.results.append(result)
                return self.stop_reason or "manual", detail
            if reason:
                result = result._replace(reason=reason, detail=detail)
                break
            if result.status == "completed":
                self.results.append(result)
                return "", ""
        if result.status == "failed":
            self._record_failure(step, result.reason, result.detail)
        elif result.status:
            self.results.append(result)
        if (
            not result.reason
            or result.reason in _COMPLETED_REASONS
            or self._may_continue(result.reason)
        ):
            return "", ""
        return result.reason, result.detail

    def _error_detail(self, exc: Exception) -> str:
        return str(exc).strip() or type(exc).__name__

    def run(self) -> str:
        """Execute queued steps sequentially and return the final stop reason."""
        self._log(
            "queue.start",
            "Queue started with %d step(s)",
            len(self._steps),
            continue_on_failure=self._continue_on_failure,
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
                reason, detail = self._run_step(index, step)
                if reason:
                    final_reason = reason
                    break
            else:
                if self.problems:
                    final_reason = "completed_with_problems"
                    detail = self.problems[-1].detail
                else:
                    final_reason, detail = "completed", ""
        except Exception as exc:  # noqa: BLE001
            logger.exception("Training run failed.")
            self._trained = False
            final_reason = "error"
            detail = self._error_detail(exc)
        finally:
            self.stop_reason = final_reason
            self.stop_detail = detail
            self._log(
                "queue.end",
                "Queue finished (%s): %d/%d completed",
                final_reason,
                len(self.completed),
                len(self._steps),
                level=logging.INFO if final_reason == "completed" else logging.WARNING,
                stop_reason=final_reason,
                stop_detail=detail,
                completed=len(self.completed),
                problems=[
                    {
                        "skill": result.step.skill,
                        "status": result.status,
                        "reason": result.reason,
                        "detail": result.detail,
                    }
                    for result in self.problems
                ],
                total=len(self._steps),
            )
        return final_reason


class SingleSkill(SkillQueue):
    """Run the selected skill as a queue of one step.

    The trainer's own status, log records and picked target are kept, so this
    only reports an end that no trainer could explain.
    """

    def __init__(self, emit, skill: str, **options) -> None:
        super().__init__(emit, [QueueStep(skill)], **options)
        self._skill = skill
        self._started = False

    def summary(self) -> str:
        """Explain the end, or return nothing to keep the trainer's status."""
        if self._trained:
            return ""
        if self.stop_reason in USER_STOP_REASONS:
            return f"{self._skill}: {self.stop_detail or 'stopped'}"
        if not self._started:
            return f"Could not start {self._skill} ({self.stop_detail})."
        if self.stop_reason == "error":
            return f"{self._skill}: could not resume ({self.stop_detail})"
        return f"{self._skill}: stopped after a disconnect; {self.stop_detail}"

    def alert(self) -> str:
        """Say whether the skill reached its goal."""
        outcome = "finished" if self.stop_reason == "completed" else "stopped"
        return f"{self._skill} {outcome}"

    def _log(self, event: str, message: str, *args, **fields) -> None:
        """Leave out queue records; the session's own cover a single skill."""

    def _step_options(self, step: QueueStep) -> RunOptions:
        return self._options

    def _check_goal(self, index: int, step: QueueStep, stats, goal: float):
        """Let the trainer itself report a skill that is already at its cap."""

    def _may_resume(self, result: StepResult) -> bool:
        # Nothing is left to do after the goal, or to resume before a start.
        return (
            super()._may_resume(result)
            and self._started
            and result.status != "completed"
        )

    def _attempt(self, index: int, step: QueueStep, previous) -> tuple:
        try:
            return super()._attempt(index, step, previous)
        finally:
            self._started = self._started or self._trained

    def _error_detail(self, exc: Exception) -> str:
        return type(exc).__name__
