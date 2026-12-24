"""Tests for the copy of ServUO's line-of-sight rule."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.trainer_support import TrainerTestCase

WATER = (0x1797, 103, 100, -5)


class SightTests(TrainerTestCase):
    """What hides a target and which places can be reached."""

    def setUp(self):
        """Create flat land level with the water, seen from a dock at 0."""
        super().setUp()
        from packages.client.sight import MapView

        self.land = {}
        self.statics = {}
        self.data = {0x1797: (0x80, 0)}
        self.blocked = set()
        replacements = {
            "GetCell": lambda x, y, _w: SimpleNamespace(
                Tile=self.land.get((x, y), (3, -5))[0],
                Z=self.land.get((x, y), (3, -5))[1],
            ),
            "ReadStaticsXY": lambda x, y, _w: self.statics.get((x, y), []),
            "GetStaticTileData": lambda tile: SimpleNamespace(
                Flags=self.data[tile][0], Height=self.data[tile][1]
            ),
            "IsWorldCellPassable": lambda _x, _y, _z, x, y, _w: (
                (x, y) not in self.blocked,
                0,
            ),
        }
        for name, new in replacements.items():
            patcher = patch(f"packages.client.sight.{name}", new)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.view = MapView(1)

    def _wall(self, flags, height, z=0):
        self.data[0x100] = flags, height
        self.statics[101, 100] = [{"Tile": 0x100, "Z": z}]

    def test_aim_point(self):
        """Land is aimed at above its highest corner, statics at mid-height."""
        self.land = {(104, 100): (3, 6)}
        self.data[0x200] = 0x80, 10
        self.assertEqual(self.view.aim_point((0, 103, 100, -5)), (103, 100, 7))
        self.assertEqual(self.view.aim_point((0x200, 1, 2, -5)), (1, 2, 1))

    def test_statics(self):
        """Only NoShoot and Window statics that cross the line hide the target."""
        cases = (
            ("wall", 0x2000, 20, 0, False),
            ("window", 0x1000, 20, 0, False),
            ("table", 0x0200, 20, 0, True),
            ("low railing", 0x2000, 3, 0, True),
            ("roof", 0x2000, 3, 30, True),
            ("railing", 0x2000, 8, 0, False),
            ("bridge counts half", 0x2400, 8, 0, True),
        )
        for name, flags, height, z, visible in cases:
            with self.subTest(name=name):
                self.view.__init__(1)
                self._wall(flags, height, z)
                self.assertEqual(self.view.can_see((100, 100, 0), WATER), visible)

    def test_hill_hides_and_ignored_land_does_not(self):
        """Raised land blocks sight unless ServUO ignores the tile."""
        self.land = {(101, 100): (3, 30), (102, 100): (3, 30)}
        self.assertFalse(self.view.can_see((100, 100, 0), WATER))
        self.view.__init__(1)
        self.land = {(x, y): (2, 30) for x in range(100, 103) for y in (99, 100)}
        self.assertTrue(self.view.can_see((100, 100, 0), WATER))

    def test_places_nearest_first_without_cutting_corners(self):
        """A diagonal step needs both sides free, and the limit is respected."""
        self.blocked = {(101, 100)}
        places = self.view.walkable_from(
            (100, 100, 0), lambda x, y: abs(x - 100) <= 1 and abs(y - 100) <= 1
        )
        steps = {place[:2]: count for count, place in places}
        self.assertEqual(steps[100, 101], 1)
        self.assertEqual(steps[101, 101], 2)
        self.assertEqual(steps[99, 101], 1)
        self.assertNotIn((101, 100), steps)
        self.assertEqual(len(steps), 8)


if __name__ == "__main__":
    unittest.main()
