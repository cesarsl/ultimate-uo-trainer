"""In-game target selection and crafting container shortcuts."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from stealth import (
    Backpack,
    BankLayer,
    ClientRequestObjectTarget,
    ClientTargetResponse,
    GetName,
    GetParent,
    IsContainer,
    ObjAtLayer,
    WaitForClientTargetResponse,
)

from gui.controls import lock_skill_controls
from logger import logger
from packages.client import character
from packages.registry import (
    supports_containers,
    supports_output_container,
    supports_target,
    supports_walk_radius,
)


@dataclass
class ContainerChoice:
    """A saved container reference and its currently validated serial."""

    key: str
    label: str
    prompt: str
    serial: int = 0
    name: str = ""
    reference: int | str = 0

    @property
    def text(self) -> str:
        """Show a selected name or the original picker prompt."""
        if self.serial:
            return f"{self.label}: {self.name}"
        if self.reference:
            return f"{self.label}: unavailable"
        return f"Pick {self.label}"

    def resolve(self) -> None:
        """Recheck saved containers, including bank visibility and bag location."""
        self.serial, self.name = 0, ""
        if not self.reference:
            return
        bank = self.reference == "bank"
        try:
            serial = ObjAtLayer(BankLayer()) if bank else self.reference
            if not serial or not IsContainer(serial) or _in_backpack(serial):
                return
            self.name = GetName(serial) or ("Bank Box" if bank else "Target")
            self.serial = serial
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            logger.warning("Could not restore %s: %s", self.label, exc)


def _in_backpack(serial: int) -> bool:
    """Follow parent serials, guarding against cycles in client data."""
    backpack = Backpack()
    visited = set()
    while serial and serial not in visited:
        if serial == backpack:
            return True
        visited.add(serial)
        serial = GetParent(serial)
    return False


class ClientSelection:
    """Coordinate a single pending Stealth picker with the trainer window."""

    def __init__(self, window, is_running, settings, update_character) -> None:
        self._window = window
        self._is_running = is_running
        self._settings = settings
        self._update_character = update_character
        self._closing = threading.Event()
        self.worker = None
        self.resources = ContainerChoice(
            "resource_container", "Resources", "Resource Container"
        )
        self.output = ContainerChoice("output_container", "Output", "Output Container")
        self._containers = (self.resources, self.output)
        self._load_character(character.identity())
        window.bind_pick_target(self.pick)
        window.bind_clear_container("pick_target", self.clear_target)
        window.bind_resource_container(lambda: self.pick(self.resources))
        window.bind_output_container(lambda: self.pick(self.output))
        window.bind_bank_resources(lambda: self.use_bank(self.resources))
        window.bind_bank_output(lambda: self.use_bank(self.output))
        for choice in self._containers:
            window.bind_clear_container(choice.key, lambda c=choice: self.clear(c))

    def _load_character(self, current: str) -> None:
        self.character_id = current
        self.target_id = 0
        saved = self._settings.containers(current)
        for choice in self._containers:
            choice.reference = saved.get(choice.key, 0)
            choice.serial, choice.name = 0, ""

    def _containers_for(self, skill) -> tuple:
        if supports_containers(skill):
            return self._containers
        return (self.output,) if supports_output_container(skill) else ()

    def _refresh_containers(self, skill) -> None:
        used = self._containers_for(skill)
        for choice in self._containers:
            visible = choice in used
            if visible:
                choice.resolve()
            self._window.Element(choice.key).Update(
                visible=visible, disabled=not visible, text=choice.text
            )

    def mark_disconnected(self, skill=None) -> None:
        """Clear cached character state and stale picker labels after a drop."""
        self._load_character("")
        self._window.Element("pick_target").Update(text="Pick Target")
        if skill:
            self._refresh_containers(skill)
        else:
            for choice in self._containers:
                self._window.Element(choice.key).Update(text=choice.text)

    def sync_character(self, skill=None, *, current: str | None = None) -> bool:
        """Refresh character-scoped state when Stealth switches profiles."""
        current = character.identity() if current is None else current
        if current == self.character_id:
            return False
        self._load_character(current)
        self._update_character(skill)
        if skill and supports_target(skill):
            self._window.Element("pick_target").Update(text="Pick Target")
        if skill and self._containers_for(skill):
            self._refresh_containers(skill)
        return True

    def resolve_for_queue(self, steps) -> bool:
        """Resolve saved containers needed by any queued step before starting."""
        used = []
        if any(supports_containers(step.skill) for step in steps):
            used = list(self._containers)
        elif any(supports_output_container(step.skill) for step in steps):
            used = [self.output]
        for choice in used:
            choice.resolve()
            if choice.reference and not choice.serial:
                self._status(
                    f"{choice.label} unavailable. Open it, pick again or right-click "
                    "to clear."
                )
                return False
        return True

    def validate_start(self, skill: str) -> bool:
        """Require a fresh Start after switching profiles."""
        changed = self.sync_character(skill)
        if not self.character_id:
            self._status("Connect to a character before starting training.")
            return False
        if changed:
            self._status("Character changed. Review your selections and start again.")
            return False
        used = self._containers_for(skill)
        if not used:
            return True
        self._refresh_containers(skill)
        for choice in used:
            if choice.reference and not choice.serial:
                self._status(
                    f"{choice.label} unavailable. Open it, pick again or right-click "
                    "to clear."
                )
                return False
        return True

    def clear_target(self) -> None:
        """Forget the locked target and return to automatic target search."""
        if not self._available(None) or not self.target_id:
            return
        self.target_id = 0
        self._window.Element("pick_target").Update(text="Pick Target")
        self._status("Target cleared.")

    def clear(self, choice: ContainerChoice) -> None:
        """Forget one saved container and leave the other intact."""
        if not self._available(choice):
            return
        choice.serial, choice.name, choice.reference = 0, "", 0
        self._window.Element(choice.key).Update(text=choice.text)
        if self._settings.save_container(self.character_id, choice.key, 0):
            self._status(f"{choice.label} container cleared.")
        else:
            self._status(f"{choice.label} cleared for this session only.")

    @property
    def pending(self) -> bool:
        """Block training and further selections while awaiting a client response."""
        return self.worker is not None and self.worker.is_alive()

    def close(self) -> None:
        """Ignore responses arriving after shutdown."""
        self._closing.set()

    def sync_controls(
        self, skill: str, *, locked: bool = False, reset_target: bool = False
    ) -> None:
        """Show only the controls that apply to *skill*."""
        if reset_target:
            self.target_id = 0
        targeted = supports_target(skill)
        crafting = supports_containers(skill)
        target_update = {"visible": targeted, "disabled": locked or not targeted}
        if reset_target:
            target_update["text"] = "Pick Target"
        self._window.Element("pick_target").Update(**target_update)
        used = self._containers_for(skill)
        for choice in self._containers:
            visible = choice in used
            self._window.Element(choice.key).Update(
                visible=visible, disabled=locked or not visible, text=choice.text
            )
        radius = supports_walk_radius(skill)
        for key in ("walk_radius", "health_limit"):
            self._window.Element(key).Update(
                visible=radius, disabled=locked or not radius
            )
        for key in ("bank_resources", "bank_output"):
            self._window.Element(key).Update(
                visible=crafting, disabled=locked or not crafting
            )

    def show_for(self, skill: str) -> None:
        """Reset skill-specific targets and restore this character's containers."""
        self.target_id = 0
        self.sync_character()
        for choice in self._containers_for(skill):
            choice.resolve()
        self.sync_controls(skill, reset_target=True)

    def _status(self, message: str) -> None:
        if not self._closing.is_set():
            self._window.Element("status_bar").Update(message)

    def _available(self, container, *, bank=False) -> bool:
        if self._closing.is_set():
            return False
        if self._is_running():
            self._status("Stop the trainer before selecting a target or container.")
            return False
        if self.pending:
            self._status("Finish the current selection first.")
            return False
        skill = self._window.get_skill_choice()
        if container is None and not supports_target(skill):
            self._status("Target selection is not available for this skill.")
            return False
        if container is not None and (
            container not in self._containers_for(skill)
            or (bank and not supports_containers(skill))
        ):
            self._status(
                "Bank containers are only available for crafting skills."
                if bank
                else "Selection is not available for this skill."
            )
            return False
        if self.sync_character(skill):
            self._status("Character changed. Select again.")
            return False
        if not self.character_id:
            self._status("Connect to a character before selecting.")
            return False
        return True

    def _set_container(
        self,
        choice: ContainerChoice,
        serial: int,
        *,
        bank=False,
        skill=None,
        expected_char: str | None = None,
    ):
        if not serial or not IsContainer(serial):
            self._status(
                "Open your bank box first, then choose the bank-box option."
                if bank
                else "Selected object is not a container."
            )
            return
        if _in_backpack(serial):
            self._status("Choose a container outside your backpack.")
            return
        name = GetName(serial) or ("Bank Box" if bank else "Target")
        if self._closing.is_set():
            return
        expected = self.character_id if expected_char is None else expected_char
        current = character.identity()
        if current != expected:
            self.sync_character(skill, current=current)
            self._status("Character changed. Select the container again.")
            return
        choice.serial, choice.name = serial, name
        choice.reference = "bank" if bank else serial
        self._window.Element(choice.key).Update(text=choice.text)
        saved = self._settings.save_container(
            expected, choice.key, choice.reference
        )
        suffix = "" if saved else " (session only)"
        self._status(f"{choice.label} container set: {name} (0x{serial:X}){suffix}")

    def use_bank(self, choice: ContainerChoice) -> None:
        """Use an already open bank box for either container role."""
        if not self._available(choice, bank=True):
            return
        skill = self._window.get_skill_choice()
        try:
            self._set_container(
                choice,
                int(ObjAtLayer(BankLayer()) or 0),
                bank=True,
                skill=skill,
                expected_char=self.character_id,
            )
        except ConnectionError:
            self.mark_disconnected(skill)
            self._update_character(skill)
            self._status("Connect to a character before selecting.")

    def _lock_picker(self, locked: bool) -> None:
        lock_skill_controls(self._window, locked)
        self._window.Element("toggle").Update(disabled=locked)

    def pick(self, container=None) -> None:
        """Request a target or container without blocking the Tk event loop."""
        if not self._available(container):
            return
        skill = self._window.get_skill_choice()
        expected_char = self.character_id
        self._lock_picker(True)
        prompt = container.prompt.lower() if container else "target"
        self._status(f"Click the {prompt} in-game...")
        self.worker = threading.Thread(
            target=self._wait_for_selection,
            args=(container, skill, expected_char),
            daemon=True,
        )
        try:
            self.worker.start()
        except RuntimeError:
            self._lock_picker(False)
            self._status("Could not start target selection.")
            logger.exception("Could not start target selection.")

    def _wait_for_selection(
        self, container, skill=None, expected_char: str | None = None
    ) -> None:
        try:
            if self._closing.is_set():
                return
            ClientRequestObjectTarget()
            received = WaitForClientTargetResponse(15000)
            if self._closing.is_set():
                return
            response = ClientTargetResponse() if received else None
            serial = int((response or {}).get("ID") or 0)
            if not serial:
                kind = "Container" if container else "Target"
                self._status(f"{kind} selection cancelled.")
            elif container:
                self._set_container(
                    container, serial, skill=skill, expected_char=expected_char
                )
            else:
                name = GetName(serial) or "Target"
                if self._closing.is_set():
                    return
                expected = self.character_id if expected_char is None else expected_char
                current = character.identity()
                if current != expected:
                    self.sync_character(skill, current=current)
                    self._status("Character changed. Select the target again.")
                else:
                    self.target_id = serial
                    self._window.Element("pick_target").Update(
                        text=f"Target: {name}"
                    )
                    self._status(f"Target locked: {name} (0x{serial:X})")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Target selection failed.")
            self._status(f"Target selection failed ({type(exc).__name__}).")
        finally:
            if not self._closing.is_set():
                self._lock_picker(False)
