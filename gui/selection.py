"""In-game target selection and crafting container shortcuts."""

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
from packages.registry import supports_containers, supports_target


@dataclass
class ContainerChoice:
    """A session-only source or destination and its button labels."""

    key: str
    label: str
    prompt: str
    serial: int = 0
    name: str = ""

    @property
    def text(self) -> str:
        """Show a selected name or the original picker prompt."""
        return f"{self.label}: {self.name}" if self.serial else f"Pick {self.prompt}"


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

    def __init__(self, window, is_running) -> None:
        self._window = window
        self._is_running = is_running
        self._closing = threading.Event()
        self.worker = None
        self.target_id = 0
        self.resources = ContainerChoice(
            "resource_container", "Resources", "Resource Container"
        )
        self.output = ContainerChoice("output_container", "Output", "Output Container")
        window.bind_pick_target(self.pick)
        window.bind_resource_container(lambda: self.pick(self.resources))
        window.bind_output_container(lambda: self.pick(self.output))
        window.bind_bank_resources(lambda: self.use_bank(self.resources))
        window.bind_bank_output(lambda: self.use_bank(self.output))

    @property
    def pending(self) -> bool:
        """Block training and further selections while awaiting a client response."""
        return self.worker is not None and self.worker.is_alive()

    def close(self) -> None:
        """Ignore responses arriving after shutdown."""
        self._closing.set()

    def show_for(self, skill: str) -> None:
        """Reset skill-specific targets and retain the session's containers."""
        self.target_id = 0
        targeted = supports_target(skill)
        crafting = supports_containers(skill)
        self._window.Element("pick_target").Update(
            visible=targeted, disabled=not targeted, text="Pick Target"
        )
        for choice in (self.resources, self.output):
            self._window.Element(choice.key).Update(
                visible=crafting, disabled=not crafting, text=choice.text
            )
        for key in ("bank_resources", "bank_output"):
            self._window.Element(key).Update(visible=crafting, disabled=not crafting)

    def apply_to(self, trainer) -> None:
        """Copy the selected serials into a fresh training session."""
        trainer._custom_target_id = self.target_id
        if supports_containers(trainer._skill):
            trainer._resource_container_id = self.resources.serial
            trainer._output_container_id = self.output.serial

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
        if container is not None and not supports_containers(skill):
            self._status(
                "Bank containers are only available for crafting skills."
                if bank
                else "Selection is not available for this skill."
            )
            return False
        return True

    def _set_container(self, choice: ContainerChoice, serial: int, *, bank=False):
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
        choice.serial, choice.name = serial, name
        self._window.Element(choice.key).Update(text=choice.text)
        self._status(f"{choice.label} container set: {name} (0x{serial:X})")

    def use_bank(self, choice: ContainerChoice) -> None:
        """Use an already open bank box for either container role."""
        if self._available(choice, bank=True):
            self._set_container(choice, int(ObjAtLayer(BankLayer()) or 0), bank=True)

    def _lock_picker(self, locked: bool) -> None:
        lock_skill_controls(self._window, locked)
        self._window.Element("toggle").Update(disabled=locked)

    def pick(self, container=None) -> None:
        """Request a target or container without blocking the Tk event loop."""
        if not self._available(container):
            return
        self._lock_picker(True)
        prompt = container.prompt.lower() if container else "target"
        self._status(f"Click the {prompt} in-game...")
        self.worker = threading.Thread(
            target=self._wait_for_selection, args=(container,), daemon=True
        )
        try:
            self.worker.start()
        except RuntimeError:
            self._lock_picker(False)
            self._status("Could not start target selection.")
            logger.exception("Could not start target selection.")

    def _wait_for_selection(self, container) -> None:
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
                self._set_container(container, serial)
            else:
                name = GetName(serial) or "Target"
                if not self._closing.is_set():
                    self.target_id = serial
                    self._status(f"Target locked: {name} (0x{serial:X})")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Target selection failed.")
            self._status(f"Target selection failed ({type(exc).__name__}).")
        finally:
            if not self._closing.is_set():
                self._lock_picker(False)
