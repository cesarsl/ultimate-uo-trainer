"""Walk to a map position one confirmed step at a time."""

from __future__ import annotations

from stealth import (
    GetDirection,
    GetPathArray3D,
    GetX,
    GetY,
    GetZ,
    Self,
    StepQ,
    Wait,
    WorldNum,
)

from logger import logger

ARRIVED = "arrived"
UNREACHABLE = "unreachable"
BLOCKED = "blocked"
STOPPED = "stopped"

DIRECTIONS = {
    (0, -1): 0, (1, -1): 1, (1, 0): 2, (1, 1): 3,
    (0, 1): 4, (-1, 1): 5, (-1, 0): 6, (-1, -1): 7,
}
ACCURACY_Z = 20
_MAX_STEPS = 500
_MAX_REPLANS = 5
_STEP_ATTEMPTS = 20
_CONFIRM_POLLS = 40
_POLL_MS = 50


def position() -> tuple:
    """Return the character's confirmed map position."""
    me = Self()
    return int(GetX(me)), int(GetY(me)), int(GetZ(me))


def distance(x: int, y: int) -> int:
    """Return the tile (Chebyshev) distance from the character."""
    here_x, here_y, _ = position()
    return max(abs(here_x - x), abs(here_y - y))


def walk_to(
    x: int,
    y: int,
    z: int,
    accuracy: int,
    can_continue,
    accuracy_z=ACCURACY_Z,
    *,
    running: bool = False,
) -> str:
    """Walk within range of a point; never takes a step once told to stop."""
    try:
        return _walk(x, y, z, accuracy, can_continue, accuracy_z, running)
    except ConnectionError:
        logger.warning("Walk ended: the client disconnected.")
        return STOPPED


def _walk(x, y, z, accuracy, can_continue, accuracy_z, running) -> str:
    path = []
    failures = 0
    for _ in range(_MAX_STEPS):
        if not can_continue():
            return STOPPED
        here_x, here_y, here_z = position()
        if max(abs(here_x - x), abs(here_y - y)) <= accuracy:
            return ARRIVED
        while path and path[0] == (here_x, here_y):
            path.pop(0)
        if not path or (path[0][0] - here_x, path[0][1] - here_y) not in DIRECTIONS:
            path = [
                (int(point[0]), int(point[1]))
                for point in GetPathArray3D(
                    here_x, here_y, here_z, x, y, z,
                    WorldNum(), accuracy, accuracy_z, False,
                )
                or []
            ]
            while path and path[0] == (here_x, here_y):
                path.pop(0)
            if not path:
                return UNREACHABLE
        step = (path[0][0] - here_x, path[0][1] - here_y)
        if step in DIRECTIONS and _take_step(
            DIRECTIONS[step], path[0], can_continue, running
        ):
            failures = 0
            continue
        if not can_continue():
            return STOPPED
        failures += 1
        if failures > _MAX_REPLANS:
            return BLOCKED
        path = []
        Wait(_POLL_MS * 4)
    return BLOCKED


def _take_step(direction, destination, can_continue, running) -> bool:
    """Turn if needed, move once and confirm the real position."""
    me = Self()
    if GetDirection(me) % 8 != direction:
        if not _send_step(direction, can_continue, running):
            return False
        if not _confirm(lambda: GetDirection(me) % 8 == direction, can_continue):
            return False
    return _send_step(direction, can_continue, running) and _confirm(
        lambda: position()[:2] == destination, can_continue
    )


def _send_step(direction, can_continue, running) -> bool:
    for _ in range(_STEP_ATTEMPTS):
        if not can_continue():
            return False
        result = StepQ(direction, running)
        if result >= 0:
            return True
        if result == -2:
            return False
        Wait(_POLL_MS)
    return False


def _confirm(reached, can_continue) -> bool:
    for _ in range(_CONFIRM_POLLS):
        if reached():
            return True
        if not can_continue():
            return False
        Wait(_POLL_MS)
    return False
