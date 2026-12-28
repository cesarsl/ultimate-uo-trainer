"""Tests for the walking Mining trainer and its smelting."""

import unittest
from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window

LARGE, MEDIUM, SMALL, INGOT = 0x19B9, 0x19B8, 0x19B7, 0x1BF2
COPPER = 0x096D
ROCK = (0x0245, 101, 200, 0)
FORGE = 0x700


class MiningTests(TrainerTestCase):
    """Rock choice, dig outcomes and smelting."""

    def setUp(self):
        """Create a trainer with a tool, a rock tile and a mutable backpack."""
        super().setUp()
        from packages.client.inventory import Stack
        from packages.mining import Mining

        self.window, self.elements = _make_mock_window()
        self.trainer = Mining(self.window)
        self.trainer._ensure_tool = lambda: self.trainer._tool_id
        self.trainer._tool_id = 0x88888
        self.trainer._RESULT_POLLS = self.trainer._SMELT_POLLS = 1
        self.trainer._stop_event.wait = lambda _seconds: self._stopped()
        self.position = [100, 200, 0]
        self.pack = {}  # serial: [graphic, quantity, hue]
        self.skill = 60.0
        self.weight = 0
        for name, axis in (("GetX", 0), ("GetY", 1)):
            self._patch(
                f"packages.client.movement.{name}",
                lambda _serial, axis=axis: self.position[axis],
            )
        self.stealth_mock.GetLandTilesArray.return_value = [ROCK]
        self._patch("packages.gathering.walker.localized_text", lambda _cliloc: "")
        self._patch("packages.client.character.weight", lambda: self.weight)
        self._patch("packages.client.character.max_weight", lambda: 400)
        self._patch("packages.client.character.effective_skill", lambda _n: self.skill)
        self._patch("packages.client.inventory.find_ids", lambda *a, **k: [])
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

    def _stopped(self):
        return self.trainer._stop_event.is_set()

    def _patch(self, target, new):
        patcher = patch(target, new)
        patcher.start()
        self.addCleanup(patcher.stop)
        return new

    def _status(self):
        return self.elements["status_bar"].Update.call_args.args[0]

    def _dig_with(self, *lines):
        journal = "packages.gathering.walker.journal"
        self._patch(f"{journal}.high_index", lambda: 1)
        self._patch(f"{journal}.lines_since", lambda _index: lines)
        self.trainer.perform_skill()

    def _smelter(self, succeed=True):
        """Place a forge in reach and imitate ServUO's smelting."""
        from packages.mining import Forge

        self.trainer._record_start()
        self.trainer._forges = {Forge(FORGE, 0, 101, 200, 0)}
        used = []
        self._patch("packages.mining.UseObject", used.append)

        def smelt(serial):
            """Turn the used pile into ingots, or burn half of it."""
            self.assertEqual(serial, FORGE)
            pile = self.pack[used[-1]]
            graphic, amount, hue = pile
            if not succeed:
                if amount < 2:
                    pile[0] = MEDIUM if graphic == LARGE else SMALL
                pile[1] = max(1, amount // 2)
                return
            ingots = {LARGE: amount * 2, SMALL: amount // 2}.get(graphic, amount)
            left = amount % 2 if graphic == SMALL else 0
            if left:
                pile[1] = left
            else:
                del self.pack[used[-1]]
            stack = next(
                (
                    item
                    for item in self.pack.values()
                    if item[0] == INGOT and item[2] == hue
                ),
                None,
            )
            if stack:
                stack[1] += ingots
            else:
                self.pack[max([900, *self.pack]) + 1] = [INGOT, ingots, hue]

        self._patch("packages.mining.TargetToObject", smelt)
        return used

    def _ingots(self, hue=0):
        return sum(q for g, q, h in self.pack.values() if g == INGOT and h == hue)

    def test_land_and_static_targets(self):
        """Land is targeted by position, cave floor statics by tile."""
        self.trainer.perform_skill()
        self.stealth_mock.TargetToXYZ.assert_called_with(101, 200, 0)
        self.trainer._spots = None
        self.stealth_mock.GetLandTilesArray.return_value = []
        self.stealth_mock.GetStaticTilesArray.return_value = [(0x053B, 100, 200, 0)]
        self.trainer.perform_skill()
        self.stealth_mock.TargetToTile.assert_called_with(0x053B, 100, 200, 0)

    def test_tiles_match_servuo(self):
        """Sand and plain ground are not rock."""
        tiles = self.trainer._LAND_TILES
        for tile in (220, 294, 601, 1010, 2105):
            self.assertIn(tile, tiles)
        for tile in (22, 232, 295, 475, 580, 1810, 2106):
            self.assertNotIn(tile, tiles)

    def test_depleted_area_returns_after_twenty_minutes(self):
        """A dry area covers its whole 8x8 bank."""
        clock = [1000.0]
        self._patch("packages.gathering.walker.monotonic", lambda: clock[0])
        self._dig_with("There is no metal here to mine.")
        self.assertEqual(self.trainer._depleted, {(0, 12, 25): 2200.0})

    def _timed_digs(self, *digs):
        """Dig at each ``(time, line, ...)`` and return the area's rest."""
        clock = [0.0]
        self._patch("packages.gathering.walker.monotonic", lambda: clock[0])
        for clock[0], *lines in digs:
            self.trainer._tool_id = 0x88888
            self.trainer._depleted.clear()
            self._dig_with(*lines)
        return self.trainer._depleted.get((0, 12, 25))

    def test_rest_is_timed_from_the_first_ore(self):
        """The record starts at the first ore, even one that broke the tool."""
        ore = "You dig some iron ore and put it in your backpack."
        empty = "There is no metal here to mine."
        broke = "You have worn out your tool!"
        until = self._timed_digs((1000.0, ore, broke), (1500.0, ore), (1600.0, empty))
        self.assertEqual(until, 2200.0)
        self.assertFalse(self.trainer._first_harvest)

    def test_rest_floor_and_refilled_area(self):
        """A return is never immediate, and a late haul restarts the record."""
        ore = "You dig some iron ore and put it in your backpack."
        empty = "There is no metal here to mine."
        self.assertEqual(self._timed_digs((1000.0, ore), (2150.0, empty)), 2270.0)
        until = self._timed_digs((3000.0, ore), (5000.0, ore), (5100.0, empty))
        self.assertEqual(until, 6200.0)

    def test_outcomes(self):
        """Each message drives its own reaction."""
        cases = (
            ("Your backpack is full, so the ore you mined is lost.", "full"),
            ("You have worn out your tool!", "broke"),
            ("Someone has gotten to the metal before you.", "empty"),
            ("You can't mine there.", "cannot"),
            ("Target can not be seen.", "cannot"),
            ("You dig some iron ore and put it in your backpack.", "success"),
            (
                "You loosen some rocks but fail to find any useable ore.",
                "fail",
            ),
        )
        for line, outcome in cases:
            with self.subTest(line=line):
                self.assertEqual(self.trainer._outcome([line]), outcome)

    def test_mounted_stops_with_a_reason(self):
        """Riding ends the session with a clear message."""
        self._dig_with("You can't mine while riding.")
        self.assertTrue(self._stopped())
        self.assertIn("dismount before mining", self._status())

    def test_unreachable_mountain_skips_the_bank(self):
        """Three unreachable tiles give up on their whole area."""
        self.stealth_mock.GetLandTilesArray.return_value = [
            (220, x, 200, 0) for x in range(104, 112)
        ]
        for _ in range(3):
            self.trainer.perform_skill()
        self.assertIn((0, 13, 25), self.trainer._depleted)
        self.stealth_mock.UseObject.assert_not_called()

    def test_smelts_each_ore_size(self):
        """Every worthwhile pile becomes ingots; a lone small ore stays."""
        self._smelter()
        self.pack.update(
            {1: [LARGE, 5, 0], 2: [MEDIUM, 4, 0], 3: [SMALL, 5, 0]}
        )
        self.assertTrue(self.trainer._process())
        self.assertEqual(self._ingots(), 16)
        self.assertEqual(self.pack[3], [SMALL, 1, 0])

    def test_skill_decides_what_is_smelted(self):
        """Ore below its smelting skill is left alone."""
        used = self._smelter()
        self.pack.update({1: [LARGE, 5, COPPER], 2: [LARGE, 5, 0]})
        self.trainer._process()
        self.assertEqual(used, [2])
        self.skill = 29.9
        self.pack[3] = [LARGE, 5, 0]
        self.assertFalse(self.trainer._process())
        self.assertEqual(used, [2])
        self.skill = 30.0
        self.assertTrue(self.trainer._process())
        self.assertEqual(used, [2, 3])

    def test_unsmelted_ore_is_explained(self):
        """The log names the skill needed, or the missing forge."""
        self._smelter()
        self.skill = 20.0
        self.pack[1] = [LARGE, 5, 0]
        with self.assertLogs("stealth_scripts.uuot", "INFO") as logs:
            self.trainer._process()
        self.assertIn("needs 30 skill (now 20.0)", logs.output[0])
        self.skill = 60.0
        self.trainer._forges.clear()
        with self.assertLogs("stealth_scripts.uuot", "WARNING") as logs:
            self.trainer._process()
        self.assertIn("no reachable forge", logs.output[0])

    def test_failed_smelting_ends(self):
        """Repeated failures shrink the pile until it cannot be smelted."""
        used = self._smelter(succeed=False)
        self.pack[1] = [LARGE, 4, 0]
        self.trainer._process()
        self.assertEqual(self.pack[1], [SMALL, 1, 0])
        self.assertEqual(len(used), 4)

    def test_unanswered_smelting_is_not_repeated(self):
        """A forge that does nothing enters cooldown and is retried later."""
        now = [100.0]
        self._patch("packages.mining.monotonic", lambda: now[0])
        used = self._smelter()
        self._patch("packages.mining.TargetToObject", lambda _serial: None)
        self.pack[1] = [LARGE, 4, 0]
        self.assertFalse(self.trainer._process())
        self.assertEqual(used, [1])
        self.assertTrue(self.trainer._forges)
        # Immediately retrying skips the cooling-down forge.
        self.assertFalse(self.trainer._process())
        self.assertEqual(used, [1])
        # Once the cooldown expires, the same forge is tried again.
        now[0] += self.trainer._FORGE_RETRY_SECONDS + 1.0
        self.assertFalse(self.trainer._process())
        self.assertEqual(used, [1, 1])

    def test_static_forge_path_failure_retries_after_cooldown(self):
        """A transient pathing failure to a static forge is retried later."""
        now = [200.0]
        self._patch("packages.mining.monotonic", lambda: now[0])
        self.stealth_mock.GetStaticTilesArray.return_value = [(0x0FB1, 104, 200, 0)]
        self.trainer._record_start()
        self.pack[1] = [LARGE, 4, 0]
        walk = self._patch(
            "packages.mining.movement.walk_to",
            MagicMock(return_value="unreachable"),
        )
        self.assertIsNone(self.trainer._walk_to_forge())
        self.assertEqual(walk.call_count, 1)
        self.assertIsNone(self.trainer._walk_to_forge())
        self.assertEqual(walk.call_count, 1)
        now[0] += self.trainer._FORGE_RETRY_SECONDS + 1.0
        walk.return_value = "arrived"
        forge = self.trainer._walk_to_forge()
        self.assertIsNotNone(forge)
        self.assertEqual(walk.call_count, 2)

    def test_starting_ore_stays_as_ingots(self):
        """Ingots from ore owned at the start are not deposited."""
        self.pack[1] = [LARGE, 4, 0]
        self._smelter()
        self.assertFalse(self.trainer._process())
        self.pack[1][1] = 10
        self.trainer._process()
        self.assertEqual(self._ingots(), 20)
        self.assertEqual([amount for _, amount in self.trainer._surplus()], [12])

    def test_smelting_without_output_continues(self):
        """Smelting that frees the pack avoids the need for a container."""
        self._smelter()
        self.pack[1] = [LARGE, 4, 0]
        self.trainer._pack_full = True
        self.trainer.perform_skill()
        self.assertFalse(self._stopped())
        self.assertFalse(self.trainer._pack_full)
        self.trainer._pack_full = True
        self.trainer.perform_skill()
        self.assertIn("select an output container", self._status())

    def test_ore_is_deposited_without_a_forge(self):
        """No forge means the ore goes to the container as it is."""
        self.trainer._output_container_id = 0x500
        self.trainer._container_position = (101, 200, 0)
        self.trainer._record_start()
        self.pack[1] = [LARGE, 4, 0]
        self.trainer._pack_full = True
        move = self._patch(
            "packages.client.inventory.move_stack", MagicMock(return_value=True)
        )
        self.trainer.perform_skill()
        self.assertEqual(move.call_args.args, (1, 4, 0x500))

    def test_forges_outside_the_radius_are_ignored(self):
        """Map forges are remembered only inside the walk radius."""
        self.trainer._walk_radius = 5
        self.stealth_mock.GetStaticTilesArray.return_value = [
            (0x0FB1, 104, 200, 0),
            (0x0FB1, 106, 200, 0),
        ]
        self.trainer._record_start()
        self.assertEqual([forge.x for forge in self.trainer._forges], [104])

    def test_placed_forges_are_found(self):
        """Forge items in view are remembered by serial."""
        self._patch("packages.client.inventory.find_ids", lambda *a, **k: [FORGE])
        self._patch("packages.client.inventory.matches", lambda *_args: True)
        self.trainer._record_start()
        self.assertEqual([forge.serial for forge in self.trainer._forges], [FORGE])


if __name__ == "__main__":
    unittest.main()
