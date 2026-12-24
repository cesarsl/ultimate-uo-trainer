"""Fill a chosen container with Imbuing materials for the trainer tiers.

Run from Stealth while logged in as a GM, then target the resource container.
This script only stocks materials; the trainer does not run it or spawn items.
"""

from __future__ import annotations

from stealth import (
    CancelTarget,
    ClientPrint,
    ClientRequestObjectTarget,
    ClientTargetResponse,
    IsContainer,
    TargetToObject,
    UOSay,
    Wait,
    WaitForTarget,
    WaitForClientTargetResponse,
)


MATERIAL_COUNT = 2000
MATERIALS = (
    f"MagicalResidue {MATERIAL_COUNT}",
    f"Citrine {MATERIAL_COUNT}",
    f"Amber {MATERIAL_COUNT}",
    f"SlithTongue {MATERIAL_COUNT}",
    f"ReflectiveWolfEye {MATERIAL_COUNT}",
    f"ChagaMushroom {MATERIAL_COUNT}",
)


def say(message: str) -> None:
    """Show status in the Stealth journal and script output."""
    print(message, flush=True)
    ClientPrint(message)


def choose_container() -> int:
    """Return the resource container the player targets, or zero."""
    say("Target the resource container to stock with Imbuing materials.")
    ClientRequestObjectTarget()
    if not WaitForClientTargetResponse(15000):
        return 0
    return int((ClientTargetResponse() or {}).get("ID") or 0)


def add_to_container(item: str, container: int) -> bool:
    """Run one GM add command and answer its target cursor."""
    CancelTarget()
    UOSay(f"[AddToCont {item}")
    if not WaitForTarget(3000):
        return False
    TargetToObject(container)
    Wait(150)
    return True


def main() -> None:
    """Add basic and high-intensity ingredients for configured properties."""
    container = choose_container()
    if not container or not IsContainer(container):
        say("No container was selected. Nothing was added.")
        return

    for number, item in enumerate(MATERIALS, 1):
        if not add_to_container(item, container):
            say(f"No target cursor for '{item}'; stopped. Check the journal.")
            return
        say(f"{number} of {len(MATERIALS)} material stacks sent.")
    say("Materials sent; check the journal for GM command errors.")


if __name__ == "__main__":
    main()
