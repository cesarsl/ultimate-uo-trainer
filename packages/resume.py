"""Wait for Stealth to reconnect, then let a run go on where it is safe."""

from __future__ import annotations

import logging
from time import monotonic
from typing import Callable

from stealth import (
    Backpack,
    GetARStatus,
    GetParent,
    IsContainer,
    IsObjectExists,
    Self,
    UseObject,
)

from logger import log_event, logger
from packages.base.options import ResumeState
from packages.client import character, inventory
from packages.events import Emit, Status
from packages.registry import supports_containers, supports_output_container

WAIT_SECONDS = 600.0  # Offline time allowed for each drop.
READY_SECONDS = 60.0  # Time for the client to load the character's surroundings.
SETTLE_SECONDS = 5.0
POLL_SECONDS = 1.0
MAX_RESUMES = 10


def on_character(serial: int) -> bool:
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
        emit: Emit,
        character_id: str,
        *,
        resource_container_id: int = 0,
        output_container_id: int = 0,
    ) -> None:
        self._emit = emit
        self._character_id = character_id
        self._resources = resource_container_id
        self._output = output_container_id
        self._resumes = 0

    def wait(
        self,
        stop_event,
        skill: str,
        previous=None,
        *,
        check: Callable[[], str] | None = None,
    ) -> tuple[str, str]:
        """Return an empty reason once the run may go on, or why it may not.

        ``previous`` is the trainer that dropped. Work that is not a skill
        passes its name and a ``check`` that names anything it is missing.
        Callers check ``stop_event`` first, because a user's Stop also ends
        the wait.
        """
        reason, detail = self._wait(stop_event, skill, previous, check)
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

    def _wait(self, stop_event, skill: str, previous, check) -> tuple[str, str]:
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
                    problem = self._problem(skill, previous, waited, check)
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
        self._emit(Status(message))

    def _open_backpack(self) -> None:
        """Ask the server for the backpack's contents, unknown after a login."""
        try:
            backpack = Backpack()
            if backpack:
                UseObject(backpack)
        except ConnectionError:
            pass  # The next poll sees the drop.

    def _problem(self, skill: str, previous, waited: bool, check) -> str:
        """Name the first thing the run needs that is not available.

        ``waited`` means the client had its full time to load everything.
        """
        if check is None and character.skill_stats(skill).cap <= 0:
            return f"{skill} could not be read"
        backpack = Backpack()
        if not backpack:
            return "the backpack could not be read"
        # It looks empty until its contents arrive, but it may really be empty.
        if not waited and not inventory.find_ids(backpack):
            return "the backpack is still loading"
        if check is not None:
            return check()
        state = previous.resume_state() if previous is not None else ResumeState()
        containers = []
        if supports_containers(skill):
            containers.append(("resource container", self._resources))
        # A gatherer may be too far away to see the container it walks back to.
        if supports_output_container(skill) and not state.has_container_position:
            containers.append(("output container", self._output))
        for label, serial in containers:
            if not serial:
                continue
            if not IsContainer(serial):
                return f"the {label} is not available (a bank must be opened again)"
            if on_character(serial):
                return f"the {label} is in the bank, which closes on logout"
        if state.target_id and not IsObjectExists(state.target_id):
            return "the picked target is not in view"
        return ""


def run_with_resume(
    attempt: Callable[..., tuple[str, str]],
    *,
    name: str,
    stop_event,
    reconnector: Reconnector | None,
    check: Callable[[], str] | None = None,
    stop_reason: Callable[[], str] = lambda: "manual",
) -> tuple[str, str]:
    """Run *attempt* and retry after disconnects while *reconnector* allows it."""
    inventory.forget_unconfirmed_moves()
    try:
        reason, detail = attempt()
        while reason == "disconnected" and reconnector is not None:
            reason, detail = reconnector.wait(stop_event, name, check=check)
            if stop_event.is_set():
                reason = stop_reason()
            if reason:
                break  # A refusal is also a disconnect, but a final one.
            reason, detail = attempt(resumed=True)
    except Exception as exc:  # noqa: BLE001
        logger.exception("%s failed.", name)
        return "error", f"unexpected error ({type(exc).__name__})"
    return reason, detail
