"""Stealth inventory operations shared by crafting sessions."""

from stealth import FindTypesArrayEx, GetFindedList, GetQuantity, GetType, MoveItem


def find_ids(container, graphics):
    """Capture matching serials before another Stealth search replaces the list."""
    FindTypesArrayEx(list(graphics), [0xFFFF], [container], True)
    return tuple(dict.fromkeys(int(item) for item in GetFindedList() or [] if item))


def stacks(container, graphics):
    """Yield live stacks; a split or merge can invalidate a previously seen ID."""
    for serial in find_ids(container, graphics):
        try:
            graphic = int(GetType(serial))
            if graphic not in graphics:
                continue
            quantity = int(GetQuantity(serial))
        except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
            continue
        if quantity > 0:
            yield serial, graphic, quantity


def move_stack(serial: int, quantity: int, destination: int) -> bool:
    """Move a positive quantity to the container's default position."""
    return quantity > 0 and MoveItem(serial, quantity, destination, 0, 0, 0)
