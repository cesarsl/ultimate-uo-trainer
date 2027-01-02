"""Tests for the walking Lumberjacking trainer and its GUI settings."""

import itertools
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_events, _make_mock_window

LOG, BOARD, OAK, FROSTWOOD = 0x1BDD, 0x1BD7, 0x07DA, 0x047F
TREE = (0x0CCD, 101, 200, 0)


class LumberjackingTests(TrainerTestCase):
    """Tree choice, harvest outcomes, walking and unloading."""

    def setUp(self):
        """Create a trainer with a tool and one tree next to the character."""
        super().setUp()
        from packages.gathering import Lumberjacking

        self.emit, self.elements = _make_mock_events()
        self.trainer = Lumberjacking(self.emit)
        self.trainer._ensure_tool = lambda: self.trainer._tool_id
        self.trainer._tool_id = 0x88888
        self.trainer._RESULT_POLLS = 1
        self.position = [100, 200, 0]
        client = self.stealth_mock
        for name, axis in (("GetX", 0), ("GetY", 1)):
            self._patch(
                f"packages.client.movement.{name}",
                lambda _serial, axis=axis: self.position[axis],
            )
        self._patch("packages.client.movement.GetDirection", lambda _serial: 2)
        client.GetStaticTilesArray.return_value = [TREE]
        self._patch("packages.gathering.walker.localized_text", lambda _cliloc: "")
        self._patch("packages.client.character.weight", lambda: 0)
        self._patch("packages.client.character.max_weight", lambda: 400)
        self._patch("packages.client.inventory.find_ids", lambda *a, **k: [])
        # The axe in use is already in hand unless a test says otherwise.
        self._patch(
            "packages.gathering.tools.equipped", lambda _t: self.trainer._tool_id
        )
        self._backpack({})

    def _patch(self, target, new):
        patcher = patch(target, new)
        patcher.start()
        self.addCleanup(patcher.stop)
        return new

    def _status(self):
        return self.elements["status_bar"].Update.call_args.args[0]

    def _backpack(self, stacks, hues=None):
        """Patch the backpack with {serial: (graphic, quantity)} stacks."""
        from packages.client.inventory import Stack

        hues = hues or {}

        def list_stacks(_container, graphics, **_kwargs):
            """Yield the matching patched stacks."""
            return iter(
                [
                    Stack(serial, graphic, quantity)
                    for serial, (graphic, quantity) in stacks.items()
                    if graphic in graphics
                ]
            )

        self._patch("packages.client.inventory.stacks", list_stacks)
        self._patch("packages.gathering.haul.GetColor", lambda s: hues.get(s, 0))
        self._patch(
            "packages.gathering.lumberjacking.GetColor", lambda s: hues.get(s, 0)
        )
        self._patch(
            "packages.gathering.lumberjacking.GetType", lambda s: stacks[s][0]
        )

    def _chop_with(self, *lines):
        journal = "packages.gathering.walker.journal"
        self._patch(f"{journal}.high_index", lambda: 1)
        self._patch(f"{journal}.lines_since", lambda _index: lines)
        self.trainer.perform_skill()

    def test_bank_key_and_expiry(self):
        """A depleted bank covers its whole cell and returns after 30 minutes."""
        clock = [1000.0]
        self._patch("packages.gathering.walker.monotonic", lambda: clock[0])
        self.stealth_mock.GetStaticTilesArray.return_value = [
            TREE,
            (0x0CCD, 102, 199, 0),
        ]
        self._chop_with("There's not enough wood here to harvest.")
        self.assertEqual(self.trainer._depleted, {(0, 25, 66): 2800.0})
        self.stealth_mock.UseObject.reset_mock()
        self.trainer.perform_skill()
        self.stealth_mock.UseObject.assert_not_called()
        self.assertIn("waiting for respawn (", self._status())
        clock[0] = 2801.0
        self.trainer.perform_skill()
        self.stealth_mock.UseObject.assert_called_once()

    def _timed_chops(self, *chops):
        """Chop at each ``(time, line, ...)`` and return the bank's rest."""
        clock = [0.0]
        self._patch("packages.gathering.walker.monotonic", lambda: clock[0])
        for clock[0], *lines in chops:
            self.trainer._tool_id = 0x88888
            self.trainer._pack_full = False  # Chop again instead of unloading.
            self.trainer._depleted.clear()
            self._chop_with(*lines)
        return self.trainer._depleted.get((0, 25, 66))

    def test_rest_is_timed_from_the_first_harvest(self):
        """ServUO's respawn starts at the first haul, not when the bank is dry."""
        success = "You put some logs into your backpack."
        empty = "There's not enough wood here to harvest."
        until = self._timed_chops((1000.0, success), (1500.0, success), (1600.0, empty))
        self.assertEqual(until, 2800.0)
        self.assertFalse(self.trainer._first_harvest)
        # The record is gone, so the next empty bank rests in full.
        self.assertEqual(self._timed_chops((3000.0, empty)), 4800.0)

    def test_rest_has_a_floor(self):
        """An overdue bank is still left alone for a while."""
        until = self._timed_chops(
            (1000.0, "You put some logs into your backpack."),
            (2750.0, "There's not enough wood here to harvest."),
        )
        self.assertEqual(until, 2870.0)

    def test_late_harvest_restarts_the_record(self):
        """A haul after the longest respawn comes from a refilled bank."""
        success = "You put some logs into your backpack."
        until = self._timed_chops(
            (1000.0, success),
            (3000.0, success),
            (3100.0, "There's not enough wood here to harvest."),
        )
        self.assertEqual(until, 4800.0)

    def test_hauls_that_start_the_record(self):
        """A tool breaking after a haul counts; a lost haul or a miss does not."""
        success = "You put some logs into your backpack."
        broke = "You broke your axe."
        cases = (
            ((success, broke), 2800.0),
            ((broke,), 3300.0),
            (("You can't place any wood into your backpack!",), 3300.0),
            (("You hack at the tree, but fail to produce any useable wood.",), 3300.0),
        )
        for lines, expected in cases:
            with self.subTest(lines=lines):
                self.trainer._first_harvest.clear()
                until = self._timed_chops(
                    (1000.0, *lines),
                    (1500.0, "There's not enough wood here to harvest."),
                )
                self.assertEqual(until, expected)

    def test_tree_changes_and_depletion_are_logged(self):
        """The log shows each new tree once and its yield when it runs out."""
        log = self._patch("packages.gathering.walker.log_event", MagicMock())
        for _ in range(2):
            self._chop_with("You put some logs into your backpack.")
        self._chop_with("There's not enough wood here to harvest.")
        events = [call.args[0] for call in log.call_args_list]
        self.assertEqual(events, ["gather.spot_started", "gather.spot_empty"])
        fields = log.call_args.kwargs
        self.assertEqual(fields["spot"], (101, 200, 0))
        self.assertEqual(fields["bank"], (0, 25, 66))
        self.assertEqual(fields["successes"], 2)

    def test_radius_is_measured_from_home(self):
        """Trees outside the radius around the start are ignored."""
        self.trainer._walk_radius = 5
        self.stealth_mock.GetStaticTilesArray.return_value = []
        self.trainer.perform_skill()
        self.position[0] = 110
        self.stealth_mock.GetStaticTilesArray.return_value = [(0x0CCD, 106, 200, 0)]
        self.assertIsNone(self.trainer._next_spot())
        bounds = self.stealth_mock.GetStaticTilesArray.call_args.args[:4]
        self.assertEqual(bounds, (95, 195, 105, 205))
        self.assertIn("no tree within 5 tiles", self._status())

    def test_journal_results(self):
        """Each harvest message drives its own reaction."""
        cases = (
            ("That is too far away.", lambda t: bool(t._blacklist)),
            ("You can't use an axe on that.", lambda t: bool(t._blacklist)),
            ("You can't place any wood into your backpack!", lambda t: t._pack_full),
            ("You broke your axe.", lambda t: t._tool_id == 0),
            ("You put some logs into your backpack.", lambda t: not t._silent_ticks),
            ("You fail to produce any useable wood.", lambda t: not t._silent_ticks),
        )
        for line, check in cases:
            with self.subTest(line=line):
                trainer = self.trainer
                trainer._tool_id, trainer._pack_full = 0x88888, False
                trainer._blacklist, trainer._depleted = {}, {}
                self._chop_with(line)
                self.assertTrue(check(trainer))
                self.assertFalse(trainer._depleted)

    def test_silent_tree_is_blacklisted(self):
        """Several chops without any message give up on the tree."""
        for _ in range(3):
            self.assertFalse(self.trainer._blacklist)
            self._chop_with()
        self.assertIn((101, 200, 0), self.trainer._blacklist)

    def test_missing_tool_is_replaced(self):
        """A remembered tool that is gone is looked up again."""
        del self.trainer._ensure_tool
        self._patch("packages.gathering.tools.equipped", lambda _types: 0)
        self._patch("packages.gathering.tools.find_first", lambda _types: 0x222)
        self._patch("packages.client.inventory.find_ids", lambda *a, **k: [])
        self.trainer._tool_id = 0x111
        self.assertEqual(self.trainer._ensure_tool(), 0x222)

    def _without_tool(self, spares=(0x222,), arrives=True):
        """Break the tool, with spares in an output container next door."""
        del self.trainer._ensure_tool
        self.trainer._tool_id = 0
        self.trainer._output_container_id = 0x500
        self.trainer._container_position = (101, 200, 0)
        self.trainer._stop_event.wait = lambda _s: self.trainer._stop_event.is_set()
        self.spares, held, moves = list(spares), [], []
        hand = []
        self._patch(
            "packages.gathering.tools.equipped",
            lambda _types: hand[0] if hand and hand[0] in held else 0,
        )
        self._patch("packages.gathering.tools.ObjAtLayer", lambda _layer: 0)
        self.stealth_mock.Equip.side_effect = lambda _layer, serial: (
            hand.clear() or hand.append(serial) or True
        )

        def find(_types, *, container=None, exclude=()):
            """Search the container, or else the backpack."""
            items = self.spares if container == 0x500 else held
            return next((item for item in items if item not in exclude), 0)

        def move(serial, _quantity, destination, **_kwargs):
            """Move a spare into the backpack unless the move goes unnoticed."""
            moves.append((serial, destination))
            if arrives:
                self.spares.remove(serial)
                held.append(serial)
            return arrives

        self._patch("packages.gathering.tools.find_first", find)
        self._patch(
            "packages.client.inventory.find_ids", lambda *a, **k: list(held)
        )
        self._patch("packages.client.inventory.move_stack", move)
        return held, moves

    def _ticks(self, count=3):
        for _ in range(count):
            self.trainer.perform_skill()

    def _used(self):
        return [call.args[0] for call in self.stealth_mock.UseObject.call_args_list]

    def test_spare_tool_is_taken_and_harvesting_resumes(self):
        """A broken tool is replaced from the output container, which is opened."""
        _, moves = self._without_tool((0x222, 0x333))
        log = self._patch("packages.gathering.tools.log_event", MagicMock())
        self.trainer.perform_skill()
        self.assertEqual(moves, [(0x222, 0xAAAA)])
        self.assertEqual(self._used(), [0x500])
        self.assertIn("getting a spare tool", self._status())
        self.assertEqual(log.call_args.args[0], "gather.tool_taken")
        self.trainer.perform_skill()
        self.assertEqual(self._used(), [0x500, 0x222])
        self.assertEqual(len(moves), 1)

    def test_no_spare_means_one_trip_until_a_tool_is_held(self):
        """An empty container is not searched again until the player helps."""
        held, moves = self._without_tool(())
        with self.assertLogs("stealth_scripts.uuot", "WARNING") as logs:
            self._ticks()
        self.assertEqual(len(logs.output), 1)
        self.assertEqual(self._used(), [0x500])
        self.assertIn("no tool found", self._status())
        held.append(0x111)
        self.trainer.perform_skill()
        self.assertEqual(self._used(), [0x500, 0x111])
        held.clear()
        self.spares.append(0x222)
        self.trainer.perform_skill()
        self.assertEqual(moves, [(0x222, 0xAAAA)])

    def test_unreachable_container_is_tried_once(self):
        """A missing path or an unplaced container ends in waiting."""
        for position in ((110, 200, 0), None):
            with self.subTest(position=position):
                self.setUp()
                _, moves = self._without_tool()
                self.trainer._container_position = position
                for name in ("GetX", "GetY"):
                    self._patch(f"packages.gathering.haul.{name}", lambda _serial: 0)
                self.stealth_mock.GetPathArray3D.reset_mock()
                self._ticks()
                self.assertEqual(
                    self.stealth_mock.GetPathArray3D.call_count, bool(position)
                )
                self.assertFalse(moves)
                self.assertFalse(self._used())
                self.assertIn("no tool found", self._status())

    def test_stop_on_the_way_to_a_spare(self):
        """A stopped trip moves nothing and is not remembered as failed."""
        _, moves = self._without_tool()
        self.trainer._container_position = (106, 200, 0)
        self._path(6)

        def step(_direction, _running):
            """Move one tile east."""
            self.position[0] += 1
            self.trainer.terminate()
            return 1

        self.stealth_mock.StepQ.side_effect = step
        self.trainer.perform_skill()
        self.stealth_mock.StepQ.assert_called_once()
        self.assertFalse(moves)
        self.assertFalse(self._used())
        self.assertFalse(self.trainer._no_spare)

    def test_character_switch_while_searching_moves_nothing(self):
        """A container opened before a switch is left alone."""
        _, moves = self._without_tool()
        self.stealth_mock.UseObject.side_effect = lambda _serial: setattr(
            self.trainer, "character_id", "other"
        )
        self.trainer.perform_skill()
        self.stealth_mock.UseObject.side_effect = None
        self.assertFalse(moves)
        self.assertFalse(self.trainer._no_spare)

    def test_unconfirmed_spare_move_is_not_repeated(self):
        """The same serial is never moved twice, even after another break."""
        held, moves = self._without_tool(arrives=False)
        self._ticks()
        self.assertEqual(len(moves), 1)
        held.append(0x222)  # It arrives late and is used.
        self.trainer.perform_skill()
        self.assertEqual(self._used()[-1], 0x222)
        held.clear()
        self._ticks()
        self.assertEqual(len(moves), 1)

    def test_no_output_container_only_waits(self):
        """Without a selected container nothing is opened or moved."""
        _, moves = self._without_tool()
        self.trainer._output_container_id = 0
        self._ticks()
        self.assertFalse(moves)
        self.assertFalse(self._used())
        self.assertIn("no tool found", self._status())

    def _hands(self, *items, equips=True):
        """Start with the axe in the backpack and ``items`` in the hands."""
        self.trainer._stop_event.wait = lambda _s: False
        hands = dict(zip((1, 2), items))
        order, parents = [], {}
        self._patch(
            "packages.gathering.tools.ObjAtLayer", lambda layer: hands.get(layer, 0)
        )
        self._patch(
            "packages.gathering.tools.equipped",
            lambda _types: next((s for s in hands.values() if s == 0x88888), 0),
        )
        self._patch("packages.client.inventory.GetParent", lambda s: parents.get(s, 0))

        def move(serial, _count, destination, *_args):
            """Move an item out of the hands."""
            order.append(("stow", serial, destination))
            parents[serial] = destination
            for layer, item in list(hands.items()):
                if item == serial:
                    del hands[layer]
            return True

        def equip(_layer, serial):
            """Put the item in hand unless the server refuses."""
            order.append(("equip", serial))
            if equips:
                hands[2] = serial
            return True

        self.stealth_mock.MoveItem.side_effect = move
        self.stealth_mock.Equip.side_effect = equip
        self.stealth_mock.UseObject.side_effect = lambda s: order.append(("use", s))
        self.addCleanup(setattr, self.stealth_mock.UseObject, "side_effect", None)
        return hands, order

    def test_backpack_axe_is_equipped_before_chopping(self):
        """The axe goes into the hand, and the event says so."""
        _, order = self._hands()
        log = self._patch("packages.gathering.tools.log_event", MagicMock())
        self.trainer.perform_skill()
        self.assertEqual(order, [("equip", 0x88888), ("use", 0x88888)])
        self.assertEqual(log.call_args_list[0].args[0], "gather.tool_equipped")

    def test_held_items_are_stowed_before_equipping(self):
        """Both hands are emptied into the backpack, never onto the ground."""
        _, order = self._hands(0x701, 0x702)
        self.trainer.perform_skill()
        self.assertEqual(
            order,
            [
                ("stow", 0x701, 0xAAAA),
                ("stow", 0x702, 0xAAAA),
                ("equip", 0x88888),
                ("use", 0x88888),
            ],
        )

    def test_unconfirmed_stow_stops_before_equipping(self):
        """An item that stays in hand means no equip and no chop."""
        self._hands(0x701)
        self.stealth_mock.MoveItem.side_effect = None
        self.stealth_mock.MoveItem.return_value = False
        self.trainer.perform_skill()
        self.stealth_mock.Equip.assert_not_called()
        self.stealth_mock.UseObject.assert_not_called()

    def test_failed_equip_waits_warns_once_and_recovers(self):
        """No chop or repeated request until a retry is due or the axe is held."""
        clock = [1000.0]
        self._patch("packages.gathering.tools.monotonic", lambda: clock[0])
        hands, order = self._hands(equips=False)
        with self.assertLogs("stealth_scripts.uuot", "WARNING") as logs:
            self._ticks()
        self.assertEqual(len(logs.output), 1)
        self.assertEqual(order, [("equip", 0x88888)])
        self.assertIn("axe not equipped", self._status())
        clock[0] += 61
        self._ticks()
        self.assertEqual(order, [("equip", 0x88888)] * 2)
        hands[2] = 0x88888
        self.trainer.perform_skill()
        self.assertEqual(order[-1], ("use", 0x88888))

    def test_held_axe_is_preferred(self):
        """An axe the player holds replaces the remembered backpack one."""
        self._patch("packages.gathering.tools.equipped", lambda _types: 0x999)
        self.trainer.perform_skill()
        self.assertEqual(self._used(), [0x999])
        self.stealth_mock.Equip.assert_not_called()

    def test_server_refusal_is_not_unconfirmed(self):
        """The must-be-equipped message counts as a refused attempt."""
        self._chop_with("The axe must be equipped for any serious wood chopping.")
        self.assertEqual(self.trainer._attempt_counts, {"refused": 1})

    def test_spare_tool_is_equipped(self):
        """A spare fetched into the backpack is put in hand before use."""
        self._without_tool()
        self._ticks(2)
        self.stealth_mock.Equip.assert_called_once_with(1, 0x222)
        self.assertEqual(self._used(), [0x500, 0x222])

    def test_other_tools_are_never_equipped(self):
        """Pickaxes and fishing poles work from the backpack."""
        from packages.fishing import Fishing
        from packages.mining import Mining

        for cls in (Mining, Fishing):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(cls(self.emit)._equip_tool())
        self.stealth_mock.Equip.assert_not_called()
        self.stealth_mock.MoveItem.assert_not_called()

    def test_tools_are_never_deposited(self):
        """No gathering tool counts as haul for its trainer."""
        from packages.fishing import Fishing
        from packages.gathering import Lumberjacking
        from packages.mining import Mining

        for cls in (Lumberjacking, Mining, Fishing):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(cls._TOOL_TYPES)
                self.assertFalse(set(cls._TOOL_TYPES) & set(cls._GATHERED_TYPES))

    def test_reaching_a_bank_clears_its_failures(self):
        """Only failures in a row skip a bank."""
        bank = (0, 25, 66)
        far = (0x0CCD, 103, 200, 0)  # Same bank as TREE, with no path to it.
        self.position[0] = 100
        self.trainer._HARVEST_REACH = 2
        for _ in range(2):
            self.assertFalse(self.trainer._approach(far))
        self.assertTrue(self.trainer._approach(TREE))
        self.assertNotIn(bank, self.trainer._unreachable)
        for _ in range(2):
            self.assertFalse(self.trainer._approach(far))
        self.assertFalse(self.trainer._depleted)
        self.assertFalse(self.trainer._approach(far))
        self.assertIn(bank, self.trainer._depleted)

    def _path(self, length):
        path = [
            (100 + step, 200, 0) for step in range(1, length + 1)
        ]
        self.stealth_mock.GetPathArray3D.return_value = path
        self.stealth_mock.GetStaticTilesArray.return_value = [(0x0CCD, 106, 200, 0)]

    def test_walks_until_in_range_then_chops(self):
        """The axe is only used after the confirmed position is within range."""
        self._path(6)

        def step(_direction, _running):
            """Move one tile east."""
            self.position[0] += 1
            return 1

        self.stealth_mock.StepQ.side_effect = step
        self.stealth_mock.UseObject.side_effect = lambda _tool: self.assertEqual(
            self.position[0], 104
        )
        self.trainer.perform_skill()
        self.stealth_mock.UseObject.assert_called_once()
        self.assertEqual(self.stealth_mock.StepQ.call_count, 4)
        self.stealth_mock.UseObject.side_effect = None

    def test_stop_mid_walk(self):
        """No step or chop follows a Stop."""
        self._path(6)

        def step(_direction, _running):
            """Move one tile east."""
            self.position[0] += 1
            self.trainer.terminate()
            return 1

        self.stealth_mock.StepQ.side_effect = step
        self.trainer.perform_skill()
        self.stealth_mock.StepQ.assert_called_once()
        self.stealth_mock.UseObject.assert_not_called()
        self.assertFalse(self.trainer._blacklist)

    def test_blocked_walk_is_bounded_and_never_chops(self):
        """Failed steps replan a few times, then the tree is skipped."""
        self._path(6)
        self.stealth_mock.StepQ.return_value = -2
        self.trainer.perform_skill()
        self.assertEqual(self.stealth_mock.StepQ.call_count, 6)
        self.stealth_mock.UseObject.assert_not_called()
        self.assertIn((106, 200, 0), self.trainer._blacklist)

    def test_unconfirmed_steps_and_missing_path(self):
        """An accepted step that never moves is blocked; no path is unreachable."""
        from packages.client import movement

        self.stealth_mock.GetPathArray3D.return_value = [
            (101, 200, 0)
        ]
        self.assertEqual(
            movement.walk_to(106, 200, 0, 2, lambda: True), movement.BLOCKED
        )
        self.stealth_mock.GetPathArray3D.return_value = []
        self.assertEqual(
            movement.walk_to(106, 200, 0, 2, lambda: True), movement.UNREACHABLE
        )

    def test_scattered_step_failures_do_not_end_a_long_walk(self):
        """Only consecutive failed steps count towards giving up."""
        from packages.client import movement

        self._path(20)
        calls = []

        def step(_direction, _running):
            """Refuse every other step, otherwise move one tile east."""
            calls.append(1)
            if len(calls) % 2:
                return -2
            self.position[0] += 1
            return 1

        self.stealth_mock.StepQ.side_effect = step
        self.stealth_mock.GetPathArray3D.side_effect = lambda x, *_args: [
            (tile, 200, 0) for tile in range(x + 1, 121)
        ]
        self.assertEqual(
            movement.walk_to(120, 200, 0, 2, lambda: True), movement.ARRIVED
        )

    def _prepare_unload(self, stacks, hues=None, skill=50.0):
        self._backpack(stacks, hues)
        self._patch("packages.client.character.effective_skill", lambda _name: skill)
        self.trainer._record_start()
        self.trainer._pack_full = True
        self.trainer._output_container_id = 0x500
        self.trainer._container_position = (101, 200, 0)

    def test_unload_order_and_gained_quantities_only(self):
        """Logs are cut before depositing, and starting wood stays."""
        stacks = {1: (BOARD, 10)}
        self._prepare_unload(stacks)
        stacks[1] = (BOARD, 17)
        order = []
        self._patch(
            "packages.client.wood.convert_logs",
            lambda *a, **k: order.append("cut"),
        )
        move = self._patch(
            "packages.client.inventory.move_stack",
            MagicMock(side_effect=lambda *a, **k: order.append("move") or True),
        )
        self.trainer.perform_skill()
        self.assertEqual(order, ["cut", "move"])
        self.assertEqual(move.call_args.args, (1, 7, 0x500))
        self.assertFalse(self.trainer._pack_full)

    def test_bonus_drops_are_deposited_above_starting_amounts(self):
        """Bonus drops unload like wood, and starting ones stay."""
        bark, amber = 0x318F, 0x3199
        stacks = {1: (bark, 3)}
        self._prepare_unload(stacks)
        stacks.update({1: (bark, 5), 2: (amber, 1), 3: (0x0F7A, 50)})
        self._patch("packages.client.wood.convert_logs", MagicMock())
        move = self._patch(
            "packages.client.inventory.move_stack", MagicMock(return_value=True)
        )
        self.trainer.perform_skill()
        self.assertCountEqual(
            [call.args for call in move.call_args_list],
            [(1, 2, 0x500), (2, 1, 0x500)],
        )

    def test_axes_that_can_chop_are_recognised(self):
        """Fighting axes count as tools; war axes cannot chop."""
        for graphic in (0x0F45, 0x0F47, 0x13FB, 0x2D28):
            self.assertIn(graphic, self.trainer._TOOL_TYPES)
        self.assertNotIn(0x13B0, self.trainer._TOOL_TYPES)

    def test_starting_boards_removed_mid_session_free_later_boards(self):
        """Boards gathered after the starting ones were taken out are surplus."""
        self._patch(
            "packages.gathering.haul.monotonic",
            MagicMock(side_effect=itertools.count(1e3)),
        )
        self._backpack({1: (BOARD, 170)})
        self.trainer.perform_skill()
        self.assertEqual(self.trainer._surplus(), [])
        self._backpack({})
        self.trainer.perform_skill()
        self.trainer.perform_skill()
        self._backpack({2: (BOARD, 163)})
        self.assertEqual(
            [(stack.serial, amount) for stack, amount in self.trainer._surplus()],
            [(2, 163)],
        )

    def test_unconfirmed_move_stops_without_retry(self):
        """A move that cannot be verified ends the session."""
        stacks = {}
        self._prepare_unload(stacks)
        stacks[1] = (BOARD, 5)
        move = self._patch(
            "packages.client.inventory.move_stack", MagicMock(return_value=False)
        )
        self.trainer.perform_skill()
        self.trainer.perform_skill()
        move.assert_called_once()
        self.assertIn("could not confirm a deposit", self._status())

    def test_coloured_logs_are_left_uncut(self):
        """Only hues within the character's skill reach the axe."""
        stacks = {1: (LOG, 5), 2: (LOG, 6), 3: (LOG, 7)}
        hues = {2: OAK, 3: FROSTWOOD}
        self._prepare_unload({}, hues, skill=70.0)
        self._backpack(stacks, hues)
        self._patch("packages.client.inventory.find_ids", lambda *a, **k: [1, 2, 3])
        self._patch("packages.client.wood.GetType", lambda _serial: LOG)
        self._patch("packages.client.wood.GetQuantity", lambda s: stacks[s][1])
        targeted = []

        def cut(serial):
            """Turn the targeted log stack into boards."""
            targeted.append(serial)
            stacks[serial] = (BOARD, stacks[serial][1])

        self._patch("packages.client.wood.TargetToObject", cut)
        self.trainer._cut_logs()
        self.assertEqual(targeted, [1, 2])

    def test_no_container_message(self):
        """A full backpack without an output container stops with a reason."""
        self.trainer._pack_full = True
        self.trainer.perform_skill()
        self.assertIn("select an output container", self._status())
        self.stealth_mock.UseObject.assert_not_called()

    def test_cutting_logs_continues_without_output_container(self):
        """Cutting gathered logs that frees backpack weight keeps training."""
        stacks = {1: (LOG, 20)}
        self._backpack(stacks, {1: 0})
        self.trainer._baseline = {}
        self.trainer._pack_full = True
        self.stealth_mock.Weight.return_value = 320
        self.stealth_mock.MaxWeight.return_value = 400
        self._patch(
            "packages.client.inventory.find_ids",
            lambda *a, **k: [1] if LOG in (a[1] if len(a) > 1 else (LOG,)) else [],
        )
        self._patch("packages.client.wood.GetType", lambda s: stacks[s][0])
        self._patch("packages.client.wood.GetQuantity", lambda s: stacks[s][1])

        def cut(serial):
            """Turn the targeted log stack into light boards."""
            stacks[serial] = (BOARD, stacks[serial][1])
            self.stealth_mock.Weight.return_value = 16

        self._patch("packages.client.wood.TargetToObject", cut)
        self.trainer._unload()
        self.assertFalse(self.trainer._stop_event.is_set())
        self.assertFalse(self.trainer._pack_full)

    def test_manual_stop_deposits_only_within_reach(self):
        """A manual Stop never walks to the container."""
        stacks = {}
        self._prepare_unload(stacks)
        stacks[1] = (BOARD, 5)
        move = self._patch(
            "packages.client.inventory.move_stack", MagicMock(return_value=True)
        )
        self.trainer.terminate()
        self.position[0] = 120
        self.trainer._finish_session()
        move.assert_not_called()
        self.position[0] = 100
        self.trainer._finish_session()
        move.assert_called_once()
        self.stealth_mock.StepQ.assert_not_called()


class GatherCountTests(TrainerTestCase):
    """Attempt and yield fields shared by Lumberjacking, Mining and Fishing."""

    def setUp(self):
        """Keep the backpack in a dict and fix the journal."""
        super().setUp()
        self.pack = {}  # serial: (graphic, quantity)
        self.lines = []
        clock = patch("packages.gathering.walker.monotonic", return_value=1000.0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        haul_clock = patch("packages.gathering.haul.monotonic", new=self.clock)
        haul_clock.start()
        self.addCleanup(haul_clock.stop)

    def _trainer(self, name):
        from packages.client.inventory import Stack
        from packages.fishing import Fishing
        from packages.gathering import Lumberjacking
        from packages.mining import Mining

        classes = {cls.__name__: cls for cls in (Lumberjacking, Mining, Fishing)}
        trainer = classes[name](_make_mock_events()[0])
        trainer._tool_id = 0x88888
        trainer._RESULT_POLLS = 1
        trainer._stop_event.wait = lambda _seconds: False
        trainer._home = (100, 200, 0)
        trainer._stand = (100, 200, 0)
        for target, new in (
            ("packages.gathering.walker.localized_text", lambda _cliloc: ""),
            ("packages.gathering.walker.journal.high_index", lambda: 1),
            ("packages.gathering.walker.journal.lines_since", lambda _i: self.lines),
            ("packages.client.movement.distance", lambda *_a: 1),
            ("packages.client.movement.position", lambda: (100, 200, 0)),
            ("packages.gathering.haul.GetColor", lambda _serial: 0),
            (
                "packages.client.inventory.stacks",
                lambda _container, graphics: [
                    Stack(serial, graphic, quantity)
                    for serial, (graphic, quantity) in self.pack.items()
                    if graphic in graphics
                ],
            ),
        ):
            patcher = patch(target, new)
            patcher.start()
            self.addCleanup(patcher.stop)
        return trainer

    def _harvest(self, trainer, *lines):
        self.lines = list(lines)
        self.clock.return_value += 2
        trainer._trim_baseline()
        trainer._harvest((0, 101, 200, 0))

    def test_each_attempt_has_one_outcome(self):
        """Every harvest action is counted once and the outcomes add up."""
        common = {"successes": 2, "failures": 1, "empty": 1, "unconfirmed": 1}
        cases = {
            "Lumberjacking": (
                ("You put some logs into your backpack.",),
                ("You fail to produce any useable wood.",),
                ("There's not enough wood here to harvest.",),
                ("That is too far away.",),
            ),
            "Mining": (
                ("You dig some ore and put it in your backpack.",),
                ("You fail to find any useable ore.",),
                ("There is no metal here to mine.",),
                ("You can't mine there.",),
            ),
            "Fishing": (
                ("You pull out an item : a fish",),
                ("You fish a while, but fail to catch anything.",),
                ("The fish don't seem to be biting here.",),
                ("You need water to fish in.",),
            ),
        }
        for name, (success, fail, empty, refused) in cases.items():
            with self.subTest(skill=name):
                trainer = self._trainer(name)
                for lines in (success, success, fail, empty, refused, ()):
                    self._harvest(trainer, *lines)
                fields = trainer._session_fields(trainer._time_start)
                counts = {
                    key: fields[f"gather_{key}"]
                    for key in (*common, "refused")
                }
                self.assertEqual(counts, {**common, "refused": 1})
                self.assertEqual(fields["gather_attempts"], sum(counts.values()))

    def test_tool_breaking_on_a_success_counts_as_success(self):
        """ServUO reports the haul and then the broken tool."""
        trainer = self._trainer("Lumberjacking")
        self._harvest(
            trainer, "You put some logs into your backpack.", "You broke your axe."
        )
        fields = trainer._session_fields(trainer._time_start)
        self.assertEqual(fields["gather_successes"], 1)
        self.assertEqual(fields["gather_attempts"], 1)
        self.assertEqual(trainer._tool_id, 0)

    def test_stop_after_targeting_is_unconfirmed(self):
        """A cast whose result was never read still counts."""
        trainer = self._trainer("Fishing")
        self.stealth_mock.TargetToXYZ.side_effect = lambda *_a: trainer.terminate()
        self.addCleanup(setattr, self.stealth_mock.TargetToXYZ, "side_effect", None)
        trainer._stop_event.wait = lambda _seconds: trainer._stop_event.is_set()
        self._harvest(trainer)
        fields = trainer._session_fields(trainer._time_start)
        self.assertEqual(fields["gather_unconfirmed"], 1)
        self.assertEqual(fields["gather_attempts"], 1)

    def test_yield_excludes_starting_items_and_processing(self):
        """Only units that arrived after a success are added."""
        trainer = self._trainer("Lumberjacking")
        self.pack = {1: (LOG, 30)}
        trainer._baseline = trainer._gathered_quantities()
        self._harvest(trainer, "You put some logs into your backpack.")
        self.pack = {1: (LOG, 40)}
        trainer._trim_baseline()
        self.pack = {2: (BOARD, 40)}  # Cut afterwards: not a new haul.
        self._harvest(trainer, "You fail to produce any useable wood.")
        self._harvest(trainer, "You put some logs into your backpack.")
        self.pack = {2: (BOARD, 40), 3: (LOG, 7)}
        trainer._finish_session()  # The last haul is read before any deposit.
        fields = trainer._session_fields(trainer._time_start)
        self.assertEqual(fields["gathered_items"], {"0x1BDD": 17})

    def test_transient_empty_scan_preserves_baseline_and_yield_totals(self):
        """A missing backpack read cannot turn the starting stack into yield."""
        trainer = self._trainer("Lumberjacking")
        self.pack = {1: (LOG, 10)}
        trainer._baseline = trainer._gathered_quantities()
        trainer._last_totals = dict(trainer._baseline)
        self.pack.clear()
        trainer._trim_baseline()
        self.pack[1] = (LOG, 10)
        trainer._trim_baseline()
        self.assertEqual(trainer._baseline, {(LOG, 0): 10})
        self.assertEqual(trainer._gathered, {})

    def test_two_lower_scans_trim_gathering_baseline(self):
        """Two actual removal reads reduce the baseline and retire totals."""
        trainer = self._trainer("Lumberjacking")
        self.pack = {1: (LOG, 10)}
        trainer._baseline = trainer._gathered_quantities()
        trainer._last_totals = dict(trainer._baseline)
        self.pack.clear()
        trainer._trim_baseline()
        trainer._trim_baseline()  # An instant repeat proves nothing.
        self.assertEqual(trainer._baseline, {(LOG, 0): 10})
        self.clock.return_value += 2
        trainer._trim_baseline()
        self.assertEqual(trainer._baseline, {(LOG, 0): 0})
        self.assertEqual(trainer._last_totals, {})

    def test_unload_is_not_a_loss_and_the_next_haul_counts(self):
        """Our own deposit neither starts a loss check nor hides new yield."""
        trainer = self._trainer("Lumberjacking")
        trainer._ensure_tool = lambda: 1
        trainer._equip_tool = lambda: False
        trainer._home = (100, 200, 0)
        trainer._world = int(self.stealth_mock.WorldNum())
        key = LOG, 0
        self.pack = {1: (LOG, 200)}
        trainer._baseline = {key: 100}
        trainer._last_totals = {key: 200}
        trainer._unload = lambda: self.pack.update({1: (LOG, 100)})
        trainer._needs_unload = lambda: True
        trainer.perform_skill()

        trainer._needs_unload = lambda: False
        self._harvest(trainer, "You put some logs into your backpack.")
        self.pack[1] = (LOG, 105)
        self.clock.return_value += 2
        trainer.perform_skill()
        self.assertEqual(trainer._gathered, {LOG: 5})

        trainer._needs_unload = lambda: True
        trainer.perform_skill()
        trainer._needs_unload = lambda: False
        for pack in ({1: (LOG, 100)}, {}):  # One good read, then a bad one.
            self.pack = pack
            self.clock.return_value += 2
            trainer.perform_skill()
        self.assertEqual(trainer._baseline, {key: 100})

    def test_skill_cap_without_output_container_does_not_fail_unload(self):
        """Hitting cap without Pick Output leaves items in pack without failing."""
        for name, item in (
            ("Lumberjacking", LOG),
            ("Mining", 0x19B9),
            ("Fishing", 0x09CC),
        ):
            with self.subTest(skill=name):
                trainer = self._trainer(name)
                trainer._home = (100, 200, 0)
                trainer._output_container_id = 0
                self.pack = {1: (item, 5)}
                trainer._on_skill_cap()
                self.assertFalse(trainer._stop_event.is_set())
                self.assertIsNone(trainer._stop_reason)

    def test_skill_cap_deposits_even_when_tool_broke_on_capping_gain(self):
        """A broken tool on the capping gain still allows final deposit."""
        trainer = self._trainer("Lumberjacking")
        trainer._home = (100, 200, 0)
        trainer._output_container_id = 0x500
        trainer._container_position = (101, 200, 0)
        trainer._tool_id = 0
        self.pack = {1: (LOG, 10)}
        with patch("packages.gathering.tools.equipped", return_value=0), \
                patch("packages.gathering.haul.IsContainer", return_value=True), \
                patch("packages.gathering.haul.movement.distance", return_value=1), \
                patch(
                    "packages.client.inventory.move_stack", MagicMock(return_value=True)
                ) as move:
            trainer._on_skill_cap()
        self.assertFalse(trainer._stop_event.is_set())
        move.assert_called_once()
        self.assertEqual(move.call_args.args[:3], (1, 10, 0x500))

    def test_reading_the_last_haul_never_raises(self):
        """A broken client read at the end is ignored."""
        trainer = self._trainer("Mining")
        self._harvest(trainer, "You dig some ore and put it in your backpack.")
        trainer._gathered_quantities = MagicMock(side_effect=RuntimeError)
        trainer._flush_yield()
        fields = trainer._session_fields(trainer._time_start)
        self.assertEqual(fields["gathered_items"], {})

    def test_counts_reset_and_reach_the_session_records(self):
        """Progress and session-end records carry the counters of one run."""
        for name in ("Lumberjacking", "Mining", "Fishing"):
            with self.subTest(skill=name):
                trainer = self._trainer(name)
                self._harvest(trainer)
                trainer._reset_clock()
                self.assertEqual(
                    trainer._session_fields(trainer._time_start)["gather_attempts"],
                    0,
                )
                self._harvest(trainer)
                records = {}

                def record(event, *_args, records=records, **fields):
                    """Keep the fields of each event."""
                    records[event] = fields

                trainer._last_report = -trainer._PROGRESS_SECONDS
                trainer.perform_skill = trainer.terminate
                trainer._finish_session = lambda: None
                with patch("packages.base.progress.log_event", record), \
                        patch("packages.base.trainer.log_event", record):
                    trainer._update_stats()
                    self.assertEqual(records["session.progress"]["gather_attempts"], 1)
                    trainer.run()
                # A new run starts from zero.
                self.assertEqual(records["session.end"]["gather_attempts"], 0)


class LumberjackingGuiTests(TrainerTestCase):
    """Container pickers, start validation and the walk radius."""

    def _selection(self, containers):
        from gui.selection import ClientSelection

        settings = MagicMock()
        settings.containers.return_value = containers
        window, elements = _make_mock_window()
        selection = ClientSelection(window, lambda: False, settings, lambda *_: None)
        selection.character_id = "TestShard:99999"
        selection._load_character("TestShard:99999")
        return selection, elements

    def test_picker_visibility(self):
        """Only the output picker and the radius are shown."""
        selection, elements = self._selection({})
        selection.show_for("Lumberjacking")
        shown = {
            key: elements[key].Update.call_args_list[-1].kwargs.get("visible")
            for key in (
                "output_container", "walk_radius", "health_limit", "bank_output"
            )
        }
        self.assertEqual(
            shown,
            {
                "output_container": True,
                "walk_radius": True,
                "health_limit": True,
                "bank_output": False,
            },
        )
        self.assertFalse(
            any(
                call.kwargs.get("visible")
                for call in elements["resource_container"].Update.call_args_list
            )
        )

    def test_start_validation(self):
        """A missing resource container is irrelevant; a missing output is not."""
        self._patch_ground()
        selection, _ = self._selection({})
        selection.resources.reference = 0x123
        self.stealth_mock.IsContainer.return_value = False
        self.assertTrue(selection.validate_start("Lumberjacking"))
        selection.output.reference = 0x456
        self.assertFalse(selection.validate_start("Lumberjacking"))

    def _patch_ground(self):
        previous = self.stealth_mock.IsContainer.return_value
        self.addCleanup(
            setattr, self.stealth_mock.IsContainer, "return_value", previous
        )

    def test_radius_persistence(self):
        """The radius is saved per character and invalid values are ignored."""
        from gui.settings import Settings

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            path.write_text('{"last_skill": "Mining"}')
            settings = Settings(path)
            self.assertEqual(settings.walk_radius("a"), 20)
            self.assertTrue(settings.save_walk_radius("a", 35))
            self.assertFalse(settings.save_walk_radius("a", 51))
            self.assertEqual(Settings(path).walk_radius("a"), 35)
            self.assertEqual(Settings(path).walk_radius("b"), 20)
            self.assertEqual(Settings(path).last_skill(), "Mining")


if __name__ == "__main__":
    unittest.main()
