"""Stock a container with supplies for the Imbuing trainer.

Run from Stealth while logged into ServUO as a Game Master, then target the
container you use as the trainer's resource source. Each run adds 100 plain
Daggers, plus 2,000 Enchanted Essences and 2,000 Citrines, which covers 20
imbues per dagger. Your backpack receives an empty Bag for Unravel and one
Dagger to imbue by hand with minimum Damage Increase.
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

DAGGER_COUNT = 100
IMBUES_PER_DAGGER = 20
MATERIAL_COUNT = DAGGER_COUNT * IMBUES_PER_DAGGER
BACKPACK_ITEMS = ("Bag", "Dagger")
CONTAINER_ITEMS = (
    f"EnchantedEssence {MATERIAL_COUNT}",
    f"Citrine {MATERIAL_COUNT}",
    *("Dagger",) * DAGGER_COUNT,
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
    """Return the container the player targets, or zero."""
    say("Target the container to stock with Imbuing supplies.")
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
    """Issue the GM commands that grant the Imbuing supplies."""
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

    for item in BACKPACK_ITEMS:
        if character_identity() != identity:
            say("Stopped: character changed or disconnected.")
            return
        UOSay(f"[Self AddToPack {item}")
        Wait(500)
    for number, item in enumerate(CONTAINER_ITEMS, 1):
        if character_identity() != identity:
            say("Stopped: character changed or disconnected.")
            return
        if not IsContainer(container):
            say("Stopped: target container is no longer available.")
            return
        if not add_to_container(item, container):
            say(f"No target cursor for '{item}'; stopped. Check the journal.")
            return
        if number % 25 == 0:
            say(f"{number} of {len(CONTAINER_ITEMS)} supplies sent.")
    if character_identity() != identity:
        say("Stopped: character changed or disconnected.")
        return
    say(
        "Supplies sent; check the journal for command errors. If you have not "
        "imbued since the server started, imbue the backpack Dagger once with "
        "minimum Damage Increase at a Soulforge. Then select this container with "
        "Pick Resources."
    )


def main() -> None:
    """Run GM Imbuing supply helper, reporting disconnects cleanly."""
    try:
        _run()
    except ConnectionError:
        print("Stopped: client disconnected.", flush=True)


if __name__ == "__main__":
    main()
