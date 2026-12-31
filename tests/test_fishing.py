"""Tests for the walking Fishing trainer."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window

DEEP = (0x00A8, 103, 200, -5)
SHALLOW = (0x1797, 101, 200, -5)


class FishingTests(TrainerTestCase):
    """Water choice, cast outcomes and unloading."""

    def setUp(self):
        """Create a trainer with a pole beside shallow and deep water."""
        super().setUp()
        from packages.fishing import Fishing

        self.window, self.elements = _make_mock_window()
        self.trainer = Fishing(self.window)
        self.trainer._ensure_tool = lambda: self.trainer._tool_id
        self.trainer._tool_id = 0x88888
        self.trainer._RESULT_POLLS = 1
        self.trainer._stop_event.wait = lambda _seconds: self._stopped()
        self.position = [100, 200, 0]
        self.skill = 60.0
        for name, axis in (("GetX", 0), ("GetY", 1), ("GetZ", 2)):
            self._patch(
                f"packages.client.movement.{name}",
                lambda _serial, axis=axis: self.position[axis],
            )
        self.walls = set()  # Positions with a wall that blocks sight.
        self.solid = set()  # Positions nobody can stand on.
        sight = "packages.client.sight"
        self._patch(f"{sight}.GetCell", lambda *_a: SimpleNamespace(Tile=3, Z=-5))
        self._patch(f"{sight}.ReadStaticsXY", self._statics_at)
        self._patch(f"{sight}.GetStaticTileData", self._static_data)
        self._patch(
            f"{sight}.IsWorldCellPassable",
            lambda _x, _y, _z, x, y, _w: ((x, y) not in self.solid, 0),
        )
        self._water([DEEP], [SHALLOW])
        self._patch("packages.gathering.walker.localized_text", lambda _cliloc: "")
        self._patch("packages.client.character.weight", lambda: 0)
        self._patch("packages.client.character.max_weight", lambda: 400)
        self._patch("packages.client.character.effective_skill", lambda _n: self.skill)
        self._patch("packages.client.inventory.find_ids", lambda *a, **k: [])
        self._patch("packages.client.inventory.stacks", lambda *a: iter(()))
        for name in ("TargetToXYZ", "TargetToTile", "UseObject"):
            getattr(self.stealth_mock, name).reset_mock()

    def _statics_at(self, x, y, _world):
        return [{"Tile": 0x21A4, "Z": 0}] if (x, y) in self.walls else []

    @staticmethod
    def _static_data(tile):
        """Describe a wall 20 high; water is flat and never blocks sight."""
        wall = tile == 0x21A4
        return SimpleNamespace(Flags=0x2000 if wall else 0x80, Height=20 * wall)

    def _water(self, land, statics):
        self.stealth_mock.GetLandTilesArray.return_value = land
        self.stealth_mock.GetStaticTilesArray.return_value = statics

    def _stopped(self):
        return self.trainer._stop_event.is_set()

    def _patch(self, target, new):
        patcher = patch(target, new)
        patcher.start()
        self.addCleanup(patcher.stop)
        return new

    def _status(self):
        return self.elements["status_bar"].Update.call_args.args[0]

    def _cast_with(self, *lines):
        journal = "packages.gathering.walker.journal"
        self._patch(f"{journal}.high_index", lambda: 1)
        self._patch(f"{journal}.lines_since", lambda _index: lines)
        self.trainer.perform_skill()

    def test_skill_decides_the_water(self):
        """Shallow water trains below 75 and deep water from 75."""
        self.trainer.perform_skill()
        self.stealth_mock.TargetToTile.assert_called_once_with(*SHALLOW)
        self.stealth_mock.TargetToXYZ.assert_not_called()
        self.skill = 75.0
        self.trainer.perform_skill()
        self.stealth_mock.TargetToXYZ.assert_called_once_with(*DEEP[1:])

    def test_casts_from_four_tiles(self):
        """The pole reaches farther than an axe, so no walk is needed."""
        self._water([], [(0x1797, 104, 200, -5)])
        walk = self._patch("packages.client.movement.walk_to", MagicMock())
        self.trainer.perform_skill()
        walk.assert_not_called()
        self.stealth_mock.UseObject.assert_called_once_with(0x88888)

    def test_static_over_deep_land_is_deep(self):
        """The land tile decides the depth, as in ServUO."""
        self._water([DEEP], [(0x1797, *DEEP[1:])])
        self.trainer.perform_skill()
        self.assertTrue(self._stopped())
        self.assertIn("deep water gives no gains below 75", self._status())
        self.stealth_mock.UseObject.assert_not_called()

    def test_stops_when_only_shallow_water_is_left(self):
        """From 75, a shore without deep water cannot raise the skill."""
        self._water([], [SHALLOW])
        self.skill = 75.0
        self.trainer.perform_skill()
        self.assertIn("shallow water gives no gains from 75", self._status())

    def test_catch_is_unloaded_before_stopping(self):
        """Running out of useful water still delivers the catch."""
        self._water([], [SHALLOW])
        self.skill = 75.0
        self.trainer._output_container_id = 0x500
        self.trainer._surplus = lambda: [("fish", 1)]
        self.trainer._unload = MagicMock()
        self.trainer.perform_skill()
        self.trainer._unload.assert_called_once_with(final=True)
        self.assertTrue(self._stopped())

    def test_other_maps_have_no_deep_water(self):
        """Malas water counts as shallow at any distance from the shore."""
        self._patch("packages.gathering.walker.WorldNum", lambda: 3)
        self._water([DEEP], [])
        self.trainer.perform_skill()
        self.stealth_mock.TargetToXYZ.assert_called_once_with(*DEEP[1:])
        self.skill = 80.0
        self.trainer.perform_skill()
        self.assertIn("no gains from 75 on this map", self._status())

    def test_missing_water_does_not_stop(self):
        """An empty radius is reported and read again later."""
        self._water([], [])
        self.trainer.perform_skill()
        self.assertFalse(self._stopped())
        self.assertIn("no water tile within 20 tiles", self._status())

    def test_lasting_problems_are_logged_once(self):
        """Unattended sessions do not repeat the same warning every tick."""
        self.trainer._ensure_tool = lambda: 0
        with self.assertLogs("stealth_scripts.uuot", "WARNING") as logs:
            self.trainer.perform_skill()
            self.trainer.perform_skill()
        self.assertEqual(len(logs.output), 1)
        self.assertIn("no tool found", self._status())
        self.assertFalse(self._stopped())

    def test_water_out_of_reach_is_not_called_missing(self):
        """Being moved away from the water is explained as such."""
        self.trainer._choose = lambda _available: None
        with self.assertLogs("stealth_scripts.uuot", "WARNING") as logs:
            self.trainer.perform_skill()
            self.trainer.perform_skill()
        self.assertEqual(len(logs.output), 1)
        self.assertIn("cannot reach the fishable water", self._status())

    def _walk(self, result="arrived"):
        """Record each walk and move the character there when it succeeds."""
        walks = []

        def walk(x, y, z, reach, *_args):
            """Stop exactly at the requested place."""
            walks.append((x, y, z, reach))
            if result == "arrived":
                self.position[:] = x, y, z
            return result

        self._patch("packages.client.movement.walk_to", walk)
        return walks

    def test_walks_to_where_the_water_is_in_view(self):
        """A wall hides the water, so the trainer casts from beside it."""
        self._water([], [(0x1797, 103, 200, -5)])
        self.solid = {(103, 200)}
        self.walls = {(101, y) for y in range(196, 203)}
        walks = self._walk()
        self.trainer.perform_skill()
        self.assertEqual(len(walks), 1)
        self.assertEqual(walks[0][3], 0)
        self.assertNotEqual(tuple(self.position), (100, 200, 0))
        self.assertTrue(
            self.trainer._map.can_see(
                tuple(self.position), (0x1797, 103, 200, -5)
            )
        )
        self.stealth_mock.TargetToTile.assert_called_once_with(0x1797, 103, 200, -5)

    def test_water_in_view_wins_over_closer_hidden_water(self):
        """No cast is wasted on water behind a wall."""
        hidden, visible = (0x1797, 102, 200, -5), (0x1797, 96, 200, -5)
        self._water([], [hidden, visible])
        self.walls = {(101, 200)}
        walks = self._walk()
        self.trainer.perform_skill()
        self.assertEqual(walks, [])
        self.stealth_mock.TargetToTile.assert_called_once_with(*visible)

    def test_water_nobody_can_see_stops_with_a_reason(self):
        """Water out at sea or behind walls is explained, not tried."""
        self._water([(0x00A8, 110, 200, -5)], [SHALLOW])
        self.solid = {(x, y) for x in range(104, 117) for y in range(194, 207)}
        self.skill = 80.0
        self.trainer.perform_skill()
        self.assertTrue(self._stopped())
        self.assertIn("deep water within 20 tiles is out of sight", self._status())
        self.stealth_mock.UseObject.assert_not_called()

    def test_refused_water_leads_to_other_water_then_another_place(self):
        """Something the map does not show cannot trap the trainer."""
        self._water([], [(0x1797, 101 + n, 200, -5) for n in range(4)])
        walks = self._walk()
        for _ in range(3):
            self._cast_with("Target can not be seen.")
        targets = [c.args for c in self.stealth_mock.TargetToTile.call_args_list]
        self.assertEqual(len(set(targets)), 3)
        self.assertEqual(walks, [])
        self.assertIn((100, 200, 0), self.trainer._resting_stands)
        self._cast_with("You pull out an item : fish")
        self.assertEqual(len(walks), 1)
        self.assertFalse(self.trainer._blacklist)

    def test_unreachable_place_is_left_alone(self):
        """A failed walk rests that place, and the next try is elsewhere."""
        self._water([], [(0x1797, 110, 200, -5)])
        walks = self._walk("unreachable")
        self.trainer.perform_skill()
        self.trainer.perform_skill()
        self.assertEqual(len(set(walks)), 2)
        self.stealth_mock.UseObject.assert_not_called()

    def test_stop_while_reading_the_map(self):
        """An unfinished map is not mistaken for missing water."""
        self.trainer._record_start()
        self.trainer._stop_event.set()
        self.assertIsNone(self.trainer._next_spot())
        self.assertFalse(self.trainer._water_mapped)

    def test_outcomes(self):
        """Each message drives its own reaction."""
        cases = (
            ("You do not have room in your backpack for a fish.", "full"),
            ("You broke your fishing pole.", "broke"),
            ("Uh oh! That doesn't look like a fish!", "serpent"),
            ("The fish don't seem to be biting here.", "empty"),
            ("You are already fishing.", "busy"),
            ("You need to be closer to the water to fish!", "too_far"),
            ("You need water to fish in!", "cannot"),
            ("Target can not be seen.", "cannot"),
            ("You pull out an item : fish", "success"),
            ("You pull out a yellowtail barracuda!", "success"),
            ("You fish a while, but fail to catch anything.", "fail"),
        )
        for line, outcome in cases:
            with self.subTest(line=line):
                self.assertEqual(self.trainer._outcome([line]), outcome)

    def test_empty_water_rests_from_the_first_catch(self):
        """ServUO's respawn starts at the first catch, not when the area is dry."""
        clock = [1000.0]
        for module in ("gathering.walker", "fishing"):
            self._patch(f"packages.{module}.monotonic", lambda: clock[0])
        bank = (0, 12, 25)
        for clock[0] in (1000.0, 1200.0):
            self._cast_with("You pull out an item : fish")
        clock[0] = 1300.0
        self._cast_with("The fish don't seem to be biting here.")
        self.assertEqual(self.trainer._depleted, {bank: 1600.0})
        clock[0] = 1600.0
        self._cast_with("The fish don't seem to be biting here.")
        self.assertEqual(self.trainer._depleted, {bank: 1720.0})

    def test_busy_cast_keeps_the_spot(self):
        """An unfinished cast is not held against the water."""
        for _ in range(4):
            self._cast_with("You are already fishing.")
        self.assertFalse(self.trainer._blacklist)

    def test_serpent_is_announced(self):
        """A surfacing monster warns the player before the next poll leaves."""
        with self.assertLogs("stealth_scripts.uuot", "WARNING") as logs:
            self._cast_with(
                "Uh oh! That doesn't look like a fish!",
                "You pull out an item along with a monster : a net",
            )
        self.assertIn("sea serpent", logs.output[0])
        self.assertFalse(self._stopped())

    def _carver(self, pack, *, blade=0x900, works=True):
        """Fill the backpack and imitate ServUO's carving."""
        from packages.client.inventory import Stack

        fish_weight = {0x09CC: 1, 0x4302: 10, 0x097A: 0.1}
        self.pack = pack  # serial: [graphic, quantity, hue]
        self._patch(
            "packages.client.inventory.stacks",
            lambda _container, graphics: iter(
                [
                    Stack(serial, graphic, quantity)
                    for serial, (graphic, quantity, _) in self.pack.items()
                    if graphic in graphics
                ]
            ),
        )
        self._patch("packages.gathering.haul.GetColor", lambda s: self.pack[s][2])
        self._patch("packages.client.inventory.equipped", lambda *a, **k: 0)
        self._patch(
            "packages.client.inventory.find_ids",
            lambda _c, graphics=None, **k: (blade,) if graphics and blade else (),
        )
        self._patch(
            "packages.client.character.weight",
            lambda: sum(fish_weight[g] * q for g, q, _ in self.pack.values()),
        )
        self.used = []
        self._patch("packages.fishing.UseObject", self.used.append)

        def carve(serial):
            """Replace the fish with four steaks each."""
            if works:
                _, quantity, hue = self.pack.pop(serial)
                steaks = self.pack.setdefault(0x999, [0x097A, 0, hue])
                steaks[1] += quantity * 4

        self._patch("packages.fishing.TargetToObject", carve)
        self.trainer._home = (100, 200, 0)
        self.trainer._locate_container = lambda: (100, 200, 0)
        self.deposited = []

        def deposit():
            """Empty the backpack into the container."""
            self.deposited = list(self.pack.values())
            self.pack.clear()
            return True

        self.trainer._deposit = MagicMock(side_effect=deposit)

    def test_carving_makes_room_without_unloading(self):
        """Steaks are light enough to keep fishing, with or without a container."""
        for container in (0, 0x500):
            with self.subTest(container=container):
                self._carver({1: [0x4302, 38, 0]})
                self.trainer._output_container_id = container
                self.trainer.perform_skill()
                self.assertEqual(self.pack, {0x999: [0x097A, 152, 0]})
                self.assertEqual(self.used, [0x900])
                self.trainer._deposit.assert_not_called()
                self.assertFalse(self._stopped())

    def test_final_unload_carves_and_deposits(self):
        """The last unload delivers the steaks even when they are light."""
        self._carver({1: [0x4302, 38, 0]})
        self.trainer._output_container_id = 0x500
        self.trainer._unload(final=True)
        self.assertEqual(self.deposited, [[0x097A, 152, 0]])
        self.trainer._deposit.assert_called_once_with()

    def test_hued_fish_stay_whole(self):
        """Trophies and rare fish are deposited, not carved."""
        self._carver({1: [0x4302, 38, 0x09CA], 2: [0x09CC, 1, 0x0847]})
        self.trainer._output_container_id = 0x500
        self.trainer.perform_skill()
        self.assertEqual(self.used, [])
        self.assertEqual(len(self.deposited), 2)

    def test_starting_fish_stay_as_steaks(self):
        """The share owned at the start is never counted as catch."""
        self._carver({1: [0x4302, 38, 0]})
        self.trainer._baseline = {(0x4302, 0): 3}
        self.trainer.perform_skill()
        self.assertEqual(self.trainer._baseline[0x097A, 0], 12)
        self.assertEqual(self.trainer._surplus()[0][1], 140)

    def test_whole_fish_are_deposited_when_carving_is_impossible(self):
        """A missing blade or an unconfirmed cut is explained, never repeated."""
        cases = (
            ({"blade": 0}, "no dagger or knife", 0),
            ({"works": False}, "could not confirm the carving", 1),
        )
        for options, message, uses in cases:
            with self.subTest(message=message):
                self._carver({1: [0x4302, 38, 0]}, **options)
                self.trainer._CARVE_POLLS = 1
                self.trainer._output_container_id = 0x500
                with self.assertLogs("stealth_scripts.uuot", "WARNING") as logs:
                    self.trainer._unload()
                self.assertIn(message, logs.output[0])
                self.assertEqual(len(self.used), uses)
                self.trainer._deposit.assert_called_once_with()

    def test_mounted_stops_with_a_reason(self):
        """Riding ends the session with a clear message."""
        self._cast_with("You can't fish while riding or flying!")
        self.assertTrue(self._stopped())
        self.assertIn("dismount before fishing", self._status())


if __name__ == "__main__":
    unittest.main()
