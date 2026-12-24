"""Stock a container with the plates for Imbuing's 80-110 or 110-120 bracket.

Run from Stealth while logged in as a GM, then target the resource container.
Each plate is a Heavy Plate Jingasa with a +15 physical bonus, which ServUO
counts as one full property. For 110-120, set FULL_RESISTS to 2 so a +15 fire
bonus is added too. This script does not start the trainer or imbue anything.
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

FULL_RESISTS = 1
PLATE_COUNT = 50
BONUSES = ("PhysicalBonus 15", "FireBonus 15")
PLATE = f"HeavyPlateJingasa set {' '.join(BONUSES[:FULL_RESISTS])}"
SUPPLIES = (
    "MagicalResidue 5000",
    "Citrine 10000",
    "ReflectiveWolfEye 2000",
    *(PLATE,) * PLATE_COUNT,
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
    say("Target the resource container to stock with Imbuing plates.")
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
    """Issue the GM commands that add the plates and their ingredients."""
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

    for number, item in enumerate(SUPPLIES, 1):
        if character_identity() != identity:
            say("Stopped: character changed or disconnected.")
            return
        if not IsContainer(container):
            say("Stopped: target container is no longer available.")
            return
        if not add_to_container(item, container):
            say(f"No target cursor for '{item}'; stopped. Check the journal.")
            return
        if number % 10 == 0:
            say(f"{number} of {len(SUPPLIES)} supplies sent.")
    if character_identity() != identity:
        say("Stopped: character changed or disconnected.")
        return
    say("Plates sent; check the journal for GM command errors.")


def main() -> None:
    """Run GM Jingasa stocking helper, reporting disconnects cleanly."""
    try:
        _run()
    except ConnectionError:
        print("Stopped: client disconnected.", flush=True)


if __name__ == "__main__":
    main()
