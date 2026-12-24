"""Move all imbued daggers in the backpack into a chosen container.

Run from Stealth and target the destination container when prompted. The scan
includes daggers inside backpack bags.
"""

from __future__ import annotations

from stealth import (
    Backpack,
    ClientPrint,
    ClientRequestObjectTarget,
    ClientTargetResponse,
    Connected,
    FindTypeEx,
    GetFindedList,
    GetParent,
    GetTooltipRec,
    IsContainer,
    MoveItem,
    Self,
    ShardName,
    Wait,
    WaitForClientTargetResponse,
)

ANY = 0xFFFF
DAGGER_TYPES = (0x0F52, 0x0F51)
IMBUED_CLILOC = 1080418
STALE_ITEM = (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError)


def say(message: str) -> None:
    """Show status in the journal and script output."""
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
    say("Target the container for the imbued daggers.")
    ClientRequestObjectTarget()
    if not WaitForClientTargetResponse(15000):
        return 0
    return int((ClientTargetResponse() or {}).get("ID") or 0)


def backpack_daggers() -> tuple[int, ...]:
    """Find daggers anywhere inside the backpack, including nested bags."""
    backpack = Backpack()
    if not backpack:
        return ()
    found = []
    for dagger_type in DAGGER_TYPES:
        first = FindTypeEx(dagger_type, ANY, backpack, True)
        if first:
            found.append(int(first))
        found.extend(int(item) for item in (GetFindedList() or ()) if item)
    return tuple(dict.fromkeys(found))


def is_imbued_dagger(serial: int) -> bool:
    """Check for ServUO's Imbued tooltip line."""
    try:
        return any(
            _cliloc_id(record) == IMBUED_CLILOC
            for record in GetTooltipRec(serial) or ()
        )
    except ConnectionError:
        raise
    except STALE_ITEM:
        return False


def _cliloc_id(record) -> int:
    """Read a tooltip line ID, treating malformed records as non-matches."""
    value = (
        record.get("Cliloc_ID")
        if isinstance(record, dict)
        else getattr(record, "Cliloc_ID", 0)
    )
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def wait_until_moved(serial: int, destination: int) -> bool:
    """Wait briefly until the item's parent is the destination."""
    for _ in range(10):
        try:
            if int(GetParent(serial) or 0) == destination:
                return True
        except ConnectionError:
            raise
        except STALE_ITEM:
            return False
        Wait(200)
    return False


def _run() -> None:
    """Move imbued backpack daggers to the targeted container."""
    identity = character_identity()
    if identity is None:
        say("Connect to a character before running this script.")
        return

    destination = choose_container()
    if character_identity() != identity:
        say("Character changed or disconnected. Nothing moved.")
        return
    if not destination or not IsContainer(destination):
        say("No container was selected. Nothing moved.")
        return
    backpack = Backpack()
    if not backpack or destination == backpack:
        say("Choose a container other than the backpack.")
        return

    daggers = tuple(serial for serial in backpack_daggers() if is_imbued_dagger(serial))
    if not daggers:
        say("No imbued daggers found in the backpack.")
        return

    moved = 0
    already_there = 0
    failed = []
    for serial in daggers:
        if character_identity() != identity:
            say(f"Stopped after {moved} moved: character changed or disconnected.")
            return
        if not IsContainer(destination):
            say(f"Stopped after {moved} moved: destination container is unavailable.")
            return
        try:
            if int(GetParent(serial) or 0) == destination:
                already_there += 1
                continue
            if MoveItem(serial, 0, destination, 0, 0, 0) and wait_until_moved(
                serial, destination
            ):
                moved += 1
            else:
                failed.append(serial)
        except ConnectionError:
            raise
        except STALE_ITEM:
            failed.append(serial)

    suffix = (
        f"; {already_there} already in the destination" if already_there else ""
    )
    if failed:
        say(
            f"Moved {moved} imbued daggers; {len(failed)} could not be verified"
            f"{suffix}."
        )
    else:
        say(f"Moved {moved} imbued daggers{suffix}.")


def main() -> None:
    """Run dagger move helper, reporting disconnects cleanly."""
    try:
        _run()
    except ConnectionError:
        print("Stopped: client disconnected.", flush=True)


if __name__ == "__main__":
    main()
