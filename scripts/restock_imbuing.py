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
    Connected,
    IsContainer,
    Self,
    ShardName,
    TargetToObject,
    UOSay,
    Wait,
    WaitForClientTargetResponse,
    WaitForTarget,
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


def character_identity() -> tuple[str, int] | None:
    """Return the active (shard, serial), or None when disconnected."""
    if not Connected():
        return None
    shard, serial = ShardName(), int(Self() or 0)
    return (shard, serial) if shard and serial else None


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


def _run() -> None:
    """Add basic and high-intensity ingredients for configured properties."""
    identity = character_identity()
    if identity is None:
        say("Connect to a character before running this script.")
        return

    container = choose_container()
    if character_identity() != identity:
        say("Character changed or disconnected. Nothing was added.")
        return
    if not container or not IsContainer(container):
        say("No container was selected. Nothing was added.")
        return

    for number, item in enumerate(MATERIALS, 1):
        if character_identity() != identity:
            say("Stopped: character changed or disconnected.")
            return
        if not IsContainer(container):
            say("Stopped: target container is no longer available.")
            return
        if not add_to_container(item, container):
            say(f"No target cursor for '{item}'; stopped. Check the journal.")
            return
        say(f"{number} of {len(MATERIALS)} material stacks sent.")
    if character_identity() != identity:
        say("Stopped: character changed or disconnected.")
        return
    say("Materials sent; check the journal for GM command errors.")


def main() -> None:
    """Run GM Imbuing restock helper, reporting disconnects cleanly."""
    try:
        _run()
    except ConnectionError:
        print("Stopped: client disconnected.", flush=True)


if __name__ == "__main__":
    main()
