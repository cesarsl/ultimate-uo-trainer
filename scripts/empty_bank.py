"""Move every item in the open bank box into a chosen trash container.

Run from Stealth with your bank open. The script previews the bank contents,
then requires you to target the same trash container a second time before it
moves anything. It processes nested items from the inside out.
"""

from __future__ import annotations

from time import sleep

from stealth import (
    BankLayer,
    ClientPrint,
    ClientRequestObjectTarget,
    ClientTargetResponse,
    FindTypeEx,
    GetFindedList,
    GetName,
    GetParent,
    GetQuantity,
    IsContainer,
    MoveItem,
    ObjAtLayer,
    WaitForClientTargetResponse,
)


ANY = 0xFFFF
STALE_ITEM = (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError)


def say(message: str) -> None:
    """Show status in both the Stealth journal and script output."""
    print(message, flush=True)
    ClientPrint(message)


def items_in(container: int) -> tuple[int, ...]:
    """Snapshot every item nested in a container."""
    FindTypeEx(ANY, ANY, container, True)
    return tuple(dict.fromkeys(int(item) for item in (GetFindedList() or ()) if item))


def depth_in_bank(serial: int, bank: int) -> int:
    """Return nesting depth, or -1 if the item is no longer in this bank."""
    try:
        depth = 0
        parent = int(GetParent(serial) or 0)
        seen = {serial}
        while parent and parent != bank and parent not in seen:
            seen.add(parent)
            depth += 1
            parent = int(GetParent(parent) or 0)
        return depth if parent == bank else -1
    except STALE_ITEM:
        return -1


def choose_container(prompt: str) -> int:
    """Use Stealth's object picker and return the selected serial."""
    say(prompt)
    ClientRequestObjectTarget()
    if not WaitForClientTargetResponse(15000):
        return 0
    return int((ClientTargetResponse() or {}).get("ID") or 0)


def verify_left_bank(serial: int, bank: int) -> bool:
    """Wait briefly for a moved item to leave the bank or be deleted."""
    for _ in range(10):
        try:
            parent = int(GetParent(serial) or 0)
        except STALE_ITEM:
            return True
        if not parent:
            return True
        if depth_in_bank(serial, bank) < 0:
            return True
        sleep(0.2)
    return False


def main() -> None:
    """Preview, confirm by retargeting, then empty the currently open bank."""
    bank = int(ObjAtLayer(BankLayer()) or 0)
    if not bank or not IsContainer(bank):
        say("Open your bank box first, then run this script again.")
        return

    trash = choose_container("Target the trash container for the bank contents.")
    if not trash or not IsContainer(trash):
        say("No container was selected. Nothing moved.")
        return
    if trash == bank or depth_in_bank(trash, bank) >= 0:
        say("Choose a trash container outside the bank box.")
        return

    serials = items_in(bank)
    if not serials:
        say("The bank box is already empty.")
        return

    units = 0
    for serial in serials:
        try:
            units += max(1, int(GetQuantity(serial)))
        except STALE_ITEM:
            continue
    bank_name = GetName(bank) or "Bank Box"
    trash_name = GetName(trash) or "selected container"
    say(
        f"Preview: {len(serials)} item entries ({units} total units) across all "
        f"nested bags in {bank_name}; "
        f"destination: {trash_name}. This will discard everything in the bank."
    )

    confirm = choose_container(
        f"To confirm, target the same {trash_name} again. Anything else cancels."
    )
    if confirm != trash:
        say("Confirmation did not match. Nothing moved.")
        return

    ordered = sorted(
        (serial for serial in serials if depth_in_bank(serial, bank) >= 0),
        key=lambda serial: depth_in_bank(serial, bank),
        reverse=True,
    )
    moved = 0
    failed = []
    for serial in ordered:
        try:
            if not MoveItem(serial, 0, trash, 0, 0, 0):
                failed.append(serial)
                continue
        except STALE_ITEM:
            # A previous container move may already have removed its contents.
            continue
        if verify_left_bank(serial, bank):
            moved += 1
        else:
            failed.append(serial)

    remaining = items_in(bank)
    if remaining:
        say(
            f"Finished with {moved} moved; {len(remaining)} items remain in the bank. "
            f"{len(failed)} moves could not be verified."
        )
    else:
        say(f"Bank emptied: {moved} items moved or deleted; {len(failed)} unverified.")


if __name__ == "__main__":
    main()
