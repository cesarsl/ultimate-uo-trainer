"""Map reading: where the character can stand and what ServUO lets it see."""

from __future__ import annotations

from collections import deque
from math import sqrt

from stealth import (
    GetCell,
    GetStaticTileData,
    IsWorldCellPassable,
    ReadStaticsXY,
)

_EYE_HEIGHT = 14
_BLOCKS_SIGHT = 0x1000 | 0x2000  # Window and NoShoot in tiledata.mul.
_BRIDGE = 0x0400
# Land that ServUO draws nothing for, so it hides nothing.
_IGNORED_LAND = {0x0002, 0x01DB, *range(0x01AE, 0x01B6)}
_SIDES = ((0, -1), (1, 0), (0, 1), (-1, 0))


class MapView:
    """Cached view of one world's fixed map; items and creatures are not in it."""

    def __init__(self, world: int) -> None:
        self._world = world
        self._land = {}
        self._corners = {}
        self._blockers = {}
        self._tile_data = {}
        self._sides = {}

    def _land_cell(self, x: int, y: int) -> tuple:
        if (x, y) not in self._land:
            cell = GetCell(x, y, self._world)
            self._land[x, y] = int(cell.Tile), int(cell.Z)
        return self._land[x, y]

    def _land_range(self, x: int, y: int) -> tuple:
        """Return the lowest and highest corner of a land tile."""
        if (x, y) not in self._corners:
            corners = [
                self._land_cell(x + dx, y + dy)[1] for dx in (0, 1) for dy in (0, 1)
            ]
            self._corners[x, y] = min(corners), max(corners)
        return self._corners[x, y]

    def _static_data(self, tile: int) -> tuple:
        """Return a static's flags and height."""
        if tile not in self._tile_data:
            data = GetStaticTileData(tile)
            self._tile_data[tile] = int(data.Flags), int(data.Height)
        return self._tile_data[tile]

    def _sight_blockers(self, x: int, y: int) -> list:
        """List the (bottom, top) of the statics that block sight on a tile."""
        if (x, y) not in self._blockers:
            found = []
            for static in ReadStaticsXY(x, y, self._world) or ():
                flags, height = self._static_data(int(static["Tile"]))
                if flags & _BLOCKS_SIGHT:
                    bottom = int(static["Z"])
                    height = height // 2 if flags & _BRIDGE else height
                    found.append((bottom, bottom + height))
            self._blockers[x, y] = found
        return self._blockers[x, y]

    def aim_point(self, spot) -> tuple:
        """Return the point ServUO looks at for a ``(tile, x, y, z)`` target."""
        tile, x, y, z = spot
        if tile:
            return x, y, z + self._static_data(tile)[1] // 2 + 1
        return x, y, self._land_range(x, y)[1] + 1

    def can_see(self, stand, spot) -> bool:
        """Tell whether ServUO lets a character standing there target the spot.

        This follows ``Map.LineOfSight`` in ServUO, including its rounding.
        """
        x, y, z = stand
        eye, end = (x, y, z + _EYE_HEIGHT), self.aim_point(spot)
        return not any(
            self._hides(point, end) for point in _line(*sorted((eye, end)))
        )

    def _hides(self, point, end) -> bool:
        """Tell whether the map blocks the line at one point of it."""
        x, y, z = point
        at_end = (x, y) == end[:2]

        def blocks(bottom, top):
            """Ignore whatever the target itself touches."""
            crosses = bottom <= z + 1 and top >= z
            return crosses and not (
                at_end and bottom <= end[2] + 1 and top >= end[2]
            )

        if self._land_cell(x, y)[0] not in _IGNORED_LAND and blocks(
            *self._land_range(x, y)
        ):
            return True
        return any(blocks(*static) for static in self._sight_blockers(x, y))

    def _side_steps(self, place) -> dict:
        """Return the places reached by one step north, east, south or west."""
        if place not in self._sides:
            x, y, z = place
            steps = {}
            for dx, dy in _SIDES:
                passable, new_z = IsWorldCellPassable(
                    x, y, z, x + dx, y + dy, self._world
                )
                if passable:
                    steps[dx, dy] = x + dx, y + dy, int(new_z)
            self._sides[place] = steps
        return self._sides[place]

    def _neighbours(self, place):
        """Yield the places one step away; a diagonal needs both sides free."""
        sides = self._side_steps(place)
        yield from sides.values()
        for dy in (-1, 1):
            for dx in (-1, 1):
                if (dx, 0) in sides and (0, dy) in sides:
                    corner = self._side_steps(sides[dx, 0]).get((0, dy))
                    if corner:
                        yield corner

    def walkable_from(self, start, allowed):
        """Yield ``(steps, place)`` for all reachable places, nearest first."""
        seen, queue = {start}, deque([(0, start)])
        while queue:
            steps, place = queue.popleft()
            yield steps, place
            for neighbour in self._neighbours(place):
                if neighbour not in seen and allowed(*neighbour[:2]):
                    seen.add(neighbour)
                    queue.append((steps + 1, neighbour))


def _line(start, end) -> list:
    """List the map points between two ordered points, as ServUO rounds them."""
    delta = [last - first for first, last in zip(start, end)]
    length = sqrt(sum(value * value for value in delta))
    if not length:
        return []
    limits = [
        (min(pair) - 0.5, max(pair) + 0.5) for pair in zip(start, end)
    ]
    current, path = [float(value) for value in start], []
    while all(
        low <= value <= high for value, (low, high) in zip(current, limits)
    ):
        point = tuple(round(value) for value in current)
        if not path or path[-1] != point:
            path.append(point)
        current = [value + step / length for value, step in zip(current, delta)]
    if path[-1] != end:
        path.append(end)
    return path
