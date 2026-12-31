"""Wait for Stealth to reconnect, then restart training where it is safe."""

from __future__ import annotations

import logging
import threading
from time import monotonic

from stealth import (
    Backpack,
    GetARStatus,
    GetParent,
    IsContainer,
    IsObjectExists,
    Self,
    UseObject,
)

from gui.controls import set_training
from logger import log_event, logger
from packages.base.trainer import USER_STOP_REASONS
from packages.client import character, inventory
from packages.registry import supports_containers, supports_output_container

WAIT_SECONDS = 600.0  # Offline time allowed for each drop.
READY_SECONDS = 60.0  # Time for the client to load the character's surroundings.
SETTLE_SECONDS = 5.0
POLL_SECONDS = 1.0
MAX_RESUMES = 10


def _on_character(serial: int) -> bool:
    """Whether a container is the bank box or is carried, following its parents."""
    me = Self()
    visited = set()
    while serial and serial not in visited:
        visited.add(serial)
        serial = GetParent(serial)
        if serial == me:
            return True
    return False


class Reconnector:
    """Decide whether one run may go on after the client drops."""

    def __init__(
        self,
        window,
        character_id: str,
        *,
        resource_container_id: int = 0,
        output_container_id: int = 0,
    ) -> None:
        self._window = window
        self._character_id = character_id
        self._resources = resource_container_id
        self._output = output_container_id
        self._resumes = 0

    def wait(self, stop_event, skill: str, previous=None) -> tuple[str, str]:
        """Return an empty reason once training may restart, or why it may not.

        ``previous`` is the trainer that dropped. Callers check ``stop_event``
        first, because a user's Stop also ends the wait.
        """
        reason, detail = self._wait(stop_event, skill, previous)
        if stop_event.is_set():
            return "manual", "stopped while waiting to reconnect"
        if reason:
            log_event(
                "resume.refused",
                "%s: not resuming (%s)",
                skill,
                detail,
                level=logging.WARNING,
                skill=skill,
                reason=reason,
                detail=detail,
            )
        else:
            self._resumes += 1
            log_event(
                "resume.ready",
                "%s: resuming after a disconnect (%d of %d)",
                skill,
                self._resumes,
                MAX_RESUMES,
                skill=skill,
                resumes=self._resumes,
            )
        return reason, detail

    def _wait(self, stop_event, skill: str, previous) -> tuple[str, str]:
        # A fresh trainer would not know about the move and could send it again.
        if inventory.unconfirmed_moves():
            return (
                "disconnected",
                "an item move was not confirmed; check both containers",
            )
        if self._resumes >= MAX_RESUMES:
            return "disconnected", f"already resumed {MAX_RESUMES} times"
        self._announce(skill)
        deadline = monotonic() + WAIT_SECONDS
        online_since = None
        while not stop_event.is_set():
            # Read the client before the clock: a paused script may wake up late.
            current = character.identity()
            now = monotonic()
            if current and current != self._character_id:
                return "character_changed", "character changed"
            if not current:
                if online_since is not None:
                    online_since = None
                    self._announce(skill)
                if now >= deadline:
                    minutes = round(WAIT_SECONDS / 60)
                    return "disconnected", f"no reconnection within {minutes} min"
            elif online_since is None:
                online_since = now
                self._show(f"{skill}: reconnected; checking before resuming")
                self._open_backpack()
            elif now - online_since >= SETTLE_SECONDS:
                waited = now - online_since >= READY_SECONDS
                try:
                    problem = self._problem(skill, previous, waited)
                except ConnectionError:
                    problem = "the character could not be read"
                if not problem:
                    return "", ""
                if waited:
                    return "disconnected", f"reconnected, but {problem}"
            stop_event.wait(POLL_SECONDS)
        return "", ""

    def _announce(self, skill: str) -> None:
        minutes = round(WAIT_SECONDS / 60)
        message = f"{skill}: disconnected; waiting up to {minutes} min to reconnect"
        try:
            if not GetARStatus():
                message += " (auto-reconnect is off in Stealth)"
        except Exception:  # noqa: BLE001 - only a hint
            logger.debug("Could not read Stealth's auto-reconnect setting.")
        logger.warning("%s", message)
        self._show(message)

    def _show(self, message: str) -> None:
        self._window.Element("status_bar").Update(message)

    def _open_backpack(self) -> None:
        """Ask the server for the backpack's contents, unknown after a login."""
        try:
            backpack = Backpack()
            if backpack:
                UseObject(backpack)
        except ConnectionError:
            pass  # The next poll sees the drop.

    def _problem(self, skill: str, previous, waited: bool) -> str:
        """Name the first thing the skill needs that is not available.

        ``waited`` means the client had its full time to load everything.
        """
        if character.skill_stats(skill).cap <= 0:
            return f"{skill} could not be read"
        backpack = Backpack()
        if not backpack:
            return "the backpack could not be read"
        # It looks empty until its contents arrive, but it may really be empty.
        if not waited and not inventory.find_ids(backpack):
            return "the backpack is still loading"
        containers = []
        if supports_containers(skill):
            containers.append(("resource container", self._resources))
        # A gatherer may be too far away to see the container it walks back to.
        if supports_output_container(skill) and not getattr(
            previous, "_container_position", None
        ):
            containers.append(("output container", self._output))
        for label, serial in containers:
            if not serial:
                continue
            if not IsContainer(serial):
                return f"the {label} is not available (a bank must be opened again)"
            if _on_character(serial):
                return f"the {label} is in the bank, which closes on logout"
        target = getattr(previous, "_custom_target_id", 0)
        if target and not IsObjectExists(target):
            return "the picked target is not in view"
        return ""


class ResumingSession(threading.Thread):
    """Run one skill, restarting it with a fresh trainer after a disconnect."""

    def __init__(self, window, trainer, reconnector: Reconnector) -> None:
        super().__init__(daemon=True)
        self._window = window
        self._trainer = trainer
        self._reconnector = reconnector
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._stop_reason = None
        trainer._reset_controls = False

    def terminate(self, reason: str = "manual") -> None:
        """Stop the active trainer, or the wait for a connection."""
        with self._lock:
            self._stop_event.set()
            if self._stop_reason is None:
                self._stop_reason = reason
            trainer = self._trainer
        trainer.terminate(reason)

    def run(self) -> None:
        """Train until the session ends for any reason other than a drop."""
        try:
            while True:
                inventory.forget_unconfirmed_moves()
                self._trainer.run()
                if (
                    self._trainer._stop_reason != "disconnected"
                    or self._trainer._goal_reached
                    or not self._reconnect()
                ):
                    break
        except Exception as exc:  # noqa: BLE001
            logger.exception("Could not resume training.")
            self._show(f"could not resume ({type(exc).__name__})")
        finally:
            set_training(self._window, False)
            if self._stop_reason not in USER_STOP_REASONS:
                self._trainer._alert_ended()

    def _show(self, message: str) -> None:
        self._window.Element("status_bar").Update(
            f"{self._trainer._skill}: {message}"
        )

    def _reconnect(self) -> bool:
        """Replace the dropped trainer; return False when the run is over."""
        previous = self._trainer
        while not self._stop_event.is_set():
            reason, detail = self._reconnector.wait(
                self._stop_event, previous._skill, previous
            )
            if self._stop_event.is_set():
                break
            if reason:
                self._show(f"stopped after a disconnect; {detail}")
                return False
            try:
                trainer = type(previous)(self._window)
                if trainer.character_id != previous.character_id:
                    continue  # Dropped or switched again; wait() tells which.
                trainer.resume_from(previous)
            except ConnectionError:
                continue
            with self._lock:
                if self._stop_event.is_set():
                    break
                self._trainer = trainer
            return True
        self._show("stopped while waiting to reconnect")
        return False
