"""Tidying rules: chosen items only, safe destinations and verified moves."""

import json
import tempfile
import threading
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window

SELF, PACK, BAG, BOX, CHEST = 0x1, 0xAAAA, 0xB000, 0xB001, 0xC000
PICKAXE, INGOT, ARROW, GOLD = 0x0E86, 0x1BF2, 0x0F3F, 0x0EED
WEIGHT = 1072788
LIMITED = {1072241: ("0", "125", "0", "400")}


class World:
    """A backpack with a bag and a box in it, and a chest on the ground."""

    def __init__(self):
        self.items = {}
        self.next = 0x4000
        self.distance = 1
        self.full = set()
        self.on_move = None
        self.opened = []
        self.put(PACK, 0x0E75, SELF, "backpack")
        self.put(BAG, 0x0E76, PACK, "bag")
        self.put(BOX, 0x09AA, PACK, "wooden box")
        self.put(CHEST, 0x0E43, 0, "wooden chest", LIMITED)

    def put(self, serial, graphic, holder, name, lines=None, quantity=1, hue=0):
        """Place one object under a known serial."""
        self.items[serial] = SimpleNamespace(
            graphic=graphic,
            holder=holder,
            name=name,
            lines=dict({WEIGHT: ("1",)} if lines is None else lines),
            quantity=quantity,
            hue=hue,
        )

    def add(self, graphic, holder=PACK, name="thing", **options):
        """Place one item and return its serial."""
        self.next += 1
        self.put(self.next, graphic, holder, name, **options)
        return self.next

    def holder(self, serial):
        """Match GetParent()."""
        item = self.items.get(serial)
        return item.holder if item else 0

    def inside(self, serial, container):
        """Report whether an item is anywhere inside a container."""
        while serial and serial != container:
            serial = self.holder(serial)
        return bool(serial)

    def find_ids(self, container, graphics=None, **_options):
        """Match inventory.find_ids(), which searches nested bags."""
        return tuple(
            serial
            for serial, item in self.items.items()
            if serial != container
            and self.inside(serial, container)
            and (graphics is None or item.graphic in graphics)
        )

    def count(self, container, graphic, *, hue=None):
        """Match inventory.count_units()."""
        found = [self.items[s] for s in self.find_ids(container, (graphic,))]
        return sum(i.quantity for i in found if hue is None or i.hue == hue)

    def move(self, serial, quantity, target, **_options):
        """Match inventory.move_stack(), merging stacks like the server."""
        if self.on_move:
            self.on_move(serial)
        if target in self.full or serial not in self.items:
            return False
        item = self.items[serial]
        for other in self.items.values():
            same = (other.graphic, other.hue) == (item.graphic, item.hue)
            if other.holder == target and same and item.graphic == INGOT:
                other.quantity += quantity
                del self.items[serial]
                return False  # The serial is gone, so its parent never matches.
        item.holder = target
        return True


class TidyingCase(TrainerTestCase):
    """Route the module's client calls to a fresh world."""

    def setUp(self):
        """Replace every client call used while tidying."""
        super().setUp()
        from packages import tidying

        self.tidying = tidying
        world = self.world = World()
        self.identity = MagicMock(return_value="TestShard:1")
        self.dead = MagicMock(return_value=False)
        self.connected = MagicMock(return_value=True)
        self.hidden = MagicMock(return_value=[])
        self.flags = {}

        def read(field):
            """Read one attribute by serial."""
            return lambda serial: getattr(world.items[serial], field)

        targets = (
            (
                tidying,
                {
                    "Backpack": lambda: PACK,
                    "BankLayer": lambda: 0x1D,
                    "GetColor": read("hue"),
                    "GetDistance": lambda _serial: world.distance,
                    "GetParent": world.holder,
                    "GetQuantity": read("quantity"),
                    "GetStaticTileData": lambda graphic: {
                        "Flags": self.flags.get(graphic, 0)
                    },
                    "GetType": read("graphic"),
                    "IsContainer": lambda s: s in (PACK, BAG, BOX, CHEST),
                    "ObjAtLayer": lambda _layer: 0,
                    "Self": lambda: SELF,
                    "UseObject": world.opened.append,
                    "_hidden_bags": self.hidden,
                    "_item_name": lambda s: world.items[s].name.capitalize(),
                    "tooltip": lambda s: dict(world.items[s].lines),
                    "sleep": lambda _seconds: None,
                    "MOVE_PAUSE_SECONDS": 0,
                },
            ),
            (
                tidying.inventory,
                {
                    "find_ids": world.find_ids,
                    "count_units": world.count,
                    "move_stack": world.move,
                    "matches": lambda s, graphics: (
                        s in world.items and world.items[s].graphic in graphics
                    ),
                },
            ),
            (
                tidying.character,
                {
                    "identity": self.identity,
                    "dead": self.dead,
                    "connected": self.connected,
                },
            ),
        )
        for target, values in targets:
            patcher = patch.multiple(target, **values)
            patcher.start()
            self.addCleanup(patcher.stop)

    def listed(self):
        """Scan the backpack and return its items by serial."""
        items, _bags, _closed = self.tidying.scan(threading.Event())
        return {item.serial: item for item in items}

    def tidy(self, *serials, to=CHEST):
        """Move items to one destination and return the finished run."""
        listed = self.listed()
        target = self.tidying.destination(to)
        run = self.tidying.Tidy(
            [(listed[serial], target) for serial in serials],
            character_id="TestShard:1",
        )
        run.run()
        return run


class CategoryTests(TidyingCase):
    """Check where items are listed and what is kept."""

    def test_common_items_land_in_their_category(self):
        """Graphics decide first, then the tooltip and the tile's flags."""
        self.flags[0x1515] = 0x00400000
        for graphic, lines, expected in (
            (PICKAXE, (), "tools"),
            (0x1234, (1060584,), "tools"),
            (0x0E9B, (), "tools"),
            (0x1034, (), "tools"),
            (0x0EFA, (), "books"),
            (0x1F2E, (), "books"),
            (0x14EC, (), "books"),
            (0x0F7A, (), "potions"),
            (0x0F0C, (), "potions"),
            (0x0E21, (), "potions"),
            (INGOT, (), "materials"),
            (0x1BDD, (), "materials"),
            (0x0F7E, (), "materials"),
            (0x1EB1, (), "materials"),
            (0x09CC, (), "food"),
            (0x097B, (), "food"),
            (ARROW, (), "wearables"),
            (0x13C7, (1060448,), "wearables"),
            (0x1515, (), "wearables"),
            (0x1234, (), "other"),
        ):
            with self.subTest(graphic=hex(graphic)):
                self.assertEqual(self.tidying.categorize(graphic, lines), expected)

    def test_graphics_belong_to_one_category(self):
        """An overlap would make the category depend on table order."""
        seen = {}
        for category, graphics in self.tidying._GRAPHICS.items():
            for graphic in graphics:
                self.assertNotIn(graphic, seen, f"{category} {graphic:#x}")
                seen[graphic] = category

    def test_scan_keeps_protected_items_and_skips_gold_and_bags(self):
        """Blessed, insured, quest and unreadable items can never move."""
        world = self.world
        world.add(GOLD, quantity=500)
        loose = world.add(PICKAXE, name="pickaxe")
        bagged = world.add(INGOT, BAG, quantity=20)
        kept = {
            world.add(0x0EFA, lines={1038021: ()}): "blessed",
            world.add(0x13C7, lines={1061682: ()}): "insured",
            world.add(0x1234, lines={1072351: ()}): "quest item",
            world.add(0x1235, lines={}): "unreadable",
        }
        items = self.listed()
        self.assertEqual(set(items), {loose, bagged, *kept})
        self.assertEqual({s: items[s].problem for s in kept}, kept)
        self.assertEqual((items[loose].place, items[bagged].place), ("", "Bag"))

    def test_only_soft_bags_are_opened(self):
        """A closed box may be trapped, so it is reported instead."""
        self.hidden.side_effect = [[BAG, BOX], [BOX], [BOX]]
        with patch.object(self.tidying, "UseObject") as use:
            closed = self.tidying.open_bags(MagicMock(wait=lambda _s: False))
        use.assert_called_once_with(BAG)
        self.assertEqual(closed, ["Wooden box"])


class DestinationTests(TidyingCase):
    """Only containers that keep items safe are accepted."""

    def refused(self, serial=CHEST):
        """Return why a destination is refused."""
        with self.assertRaises(self.tidying.TidyStopped) as caught:
            self.tidying.destination(serial)
        return str(caught.exception)

    def test_accepts_bags_and_reachable_chests(self):
        """Bags in the pack are inside; a chest beside you is outside."""
        self.assertTrue(self.tidying.destination(BAG).in_backpack)
        self.assertFalse(self.tidying.destination(CHEST).in_backpack)

    def test_refuses_unusable_containers(self):
        """The backpack, ordinary items and distant chests are refused."""
        self.assertIn("main backpack", self.refused(PACK))
        self.assertIn("not a container", self.refused(self.world.add(INGOT)))
        self.world.distance = 3
        self.assertIn("tiles away", self.refused())
        self.world.distance = -1
        self.assertIn("tiles away", self.refused())

    def test_refuses_anything_that_may_destroy_items(self):
        """A trash chest looks like a metal chest but has no weight limit."""
        chest = self.world.items[CHEST]
        chest.lines = {1072241: ("0", "125", "0", "0")}
        self.assertIn("may destroy", self.refused())
        chest.lines, chest.name = LIMITED, "trash barrel"
        self.assertIn("may destroy", self.refused())
        chest.name, chest.graphic, chest.lines = "barrel", 0x0E77, {WEIGHT: ()}
        self.assertIn("may destroy", self.refused())
        chest.lines = {}
        self.assertIn("could not be checked", self.refused())
        chest.graphic, chest.lines = 0x0E41, {1073841: ("0", "125", "0")}
        self.assertEqual(self.tidying.destination(CHEST).serial, CHEST)

    def test_pick_returns_nothing_when_cancelled(self):
        """A cancelled or timed-out cursor changes nothing."""
        for received, response, expected in (
            (False, None, None),
            (True, {"ID": 0}, None),
            (True, {"ID": BAG}, BAG),
        ):
            with self.subTest(response=response), patch.multiple(
                self.tidying,
                ClientRequestObjectTarget=MagicMock(),
                WaitForClientTargetResponse=lambda _ms, received=received: received,
                ClientTargetResponse=lambda response=response: response,
            ):
                picked = self.tidying.pick_destination(threading.Event())
                self.assertEqual(picked and picked.serial, expected)


class TidyTests(TidyingCase):
    """Moves are confirmed at the destination, and trouble ends the run."""

    def test_moves_and_merges_are_confirmed(self):
        """A merged stack loses its serial but still counts as moved."""
        self.world.add(INGOT, CHEST, quantity=5)
        ingots = self.world.add(INGOT, BAG, quantity=20)
        tool = self.world.add(PICKAXE)
        run = self.tidy(ingots, tool)
        self.assertEqual((run.moved, run.stop_detail), (2, ""))
        self.assertEqual(self.world.count(CHEST, INGOT), 25)
        self.assertEqual(self.world.opened, [CHEST])

    def test_items_changed_since_the_scan_stay(self):
        """Protection, location and the destination are checked again."""
        blessed, gone, there = (self.world.add(0x1234) for _ in range(3))

        def change(_serial):
            """Change the items while the first one is moving."""
            self.world.items[blessed].lines = {1038021: ()}
            self.world.items[gone].holder = 0
            self.world.items[there].holder = CHEST
            self.world.on_move = None

        first = self.world.add(PICKAXE)
        self.world.on_move = change
        run = self.tidy(first, blessed, gone, there)
        reasons = [result.reason for result in run.results]
        self.assertEqual(reasons[:3], ["", "blessed", "no longer in your backpack"])
        self.assertEqual(self.world.items[blessed].holder, PACK)

    def test_items_already_inside_the_destination_stay(self):
        """Nothing is lifted out of a bag nested in the destination."""
        item = self.world.add(PICKAXE, BAG)
        run = self.tidy(item, to=BAG)
        self.assertEqual(run.results[0].reason, "already there")

    def test_full_container_is_given_up_after_two_refusals(self):
        """Later items are not even lifted."""
        items = [self.world.add(0x1234 + n) for n in range(4)]
        self.world.full.add(CHEST)
        moves = []
        self.world.on_move = moves.append
        run = self.tidy(*items)
        self.assertEqual((run.moved, len(moves), run.stop_detail), (0, 2, ""))
        self.assertIn("not accepting", run.results[-1].reason)

    def test_vanished_item_stops_everything(self):
        """An item in neither place means the destination is not safe."""
        first, second = self.world.add(PICKAXE), self.world.add(0x1234)
        self.world.on_move = self.world.items.pop
        run = self.tidy(first, second)
        self.assertIn("did not arrive", run.stop_detail)
        self.assertIn(second, self.world.items)
        self.assertEqual(run.results[-1].reason, "not reached")

    def test_leaving_the_chest_stops_the_run(self):
        """Each move checks the distance again."""
        first, second = self.world.add(PICKAXE), self.world.add(0x1234)
        self.world.on_move = lambda _serial: setattr(self.world, "distance", 5)
        run = self.tidy(first, second)
        self.assertEqual(run.moved, 1)
        self.assertIn("tiles away", run.stop_detail)

    def test_stop_during_move_pause_preserves_confirmed_result(self):
        """The confirmed count is visible before the next lift is allowed."""
        items = [self.world.add(PICKAXE), self.world.add(0x1234)]
        listed = self.listed()
        target = self.tidying.destination(BAG)
        run = self.tidying.Tidy(
            [(listed[serial], target) for serial in items],
            character_id="TestShard:1",
        )
        counts = []

        def stop_during_pause(_seconds):
            """Simulate a Stop click during the server delay."""
            counts.append(run.moved)
            run.terminate()
            return True

        with patch.object(run._stop_event, "wait", stop_during_pause):
            run.run()
        self.assertEqual(counts, [1])
        self.assertEqual(run.stop_detail, "stopped")
        self.assertEqual(self.world.items[items[1]].holder, PACK)

    def test_stop_during_second_progress_message(self):
        """Stopping before the next move must not count as a refusal."""
        items = [self.world.add(PICKAXE), self.world.add(0x1234)]
        listed = self.listed()
        target = self.tidying.destination(BAG)

        def stop_after_first(_message):
            """Request Stop when the second item is announced."""
            if run.results:
                run.terminate()

        run = self.tidying.Tidy(
            [(listed[serial], target) for serial in items],
            character_id="TestShard:1",
            emit=stop_after_first,
        )
        run.run()
        self.assertEqual(run.stop_detail, "stopped")
        self.assertEqual(run.moved, 1)
        self.assertEqual(run.results[1].reason, "not reached")
        self.assertEqual(self.world.items[items[1]].holder, PACK)

    def test_stop_and_character_problems_end_the_run(self):
        """Nothing else moves after a stop, death, switch or disconnect."""
        for change, expected in (
            (
                lambda: setattr(self.identity, "return_value", "TestShard:2"),
                ("character_changed", "the character changed"),
            ),
            (
                lambda: setattr(self.dead, "return_value", True),
                ("dead", "the character died"),
            ),
            (
                lambda: setattr(self.connected, "return_value", False),
                ("disconnected", "Stealth disconnected"),
            ),
            (lambda: self.run_.terminate(), ("manual", "stopped")),
            (
                lambda: self.run_.terminate("window_closed"),
                ("window_closed", "stopped"),
            ),
        ):
            with self.subTest(expected=expected):
                self.identity.return_value = "TestShard:1"
                self.dead.return_value = False
                self.connected.return_value = True
                items = [self.world.add(PICKAXE), self.world.add(0x1234)]
                listed = self.listed()
                target = self.tidying.destination(BAG)
                self.run_ = self.tidying.Tidy(
                    [(listed[serial], target) for serial in items],
                    character_id="TestShard:1",
                )
                self.world.on_move = lambda _serial, change=change: change()
                self.run_.run()
                self.assertEqual(self.run_.moved, 1)
                self.assertEqual(
                    (self.run_.stop_reason, self.run_.stop_detail), expected
                )
                self.assertEqual(self.world.items[items[1]].holder, PACK)


class TidyResumeTests(TidyingCase):
    """A reconnected run moves only what is left, and only when it is safe."""

    def drop_after_first(self, *serials, to=CHEST, wait=None):
        """Lose the connection after the first move, then ask to resume."""
        listed = self.listed()
        target = self.tidying.destination(to)
        reconnector = MagicMock()

        def back_online(_stop_event, _name, *, check):
            """Reconnect, then report what the run says is missing."""
            self.connected.return_value = True
            problem = check()
            return ("disconnected", problem) if problem else ("", "")

        reconnector.wait.side_effect = wait or back_online
        run = self.tidying.Tidy(
            [(listed[serial], target) for serial in serials],
            character_id="TestShard:1",
            reconnector=reconnector,
        )

        def drop(_serial):
            """Disconnect once, after this move."""
            self.connected.return_value = False
            self.world.on_move = None

        self.world.on_move = drop
        return run, reconnector

    def test_resumes_with_the_remaining_items(self):
        """Moved items keep their result and the chest is opened again."""
        items = [self.world.add(0x1234 + n) for n in range(3)]
        run, reconnector = self.drop_after_first(*items)
        self.assertEqual(run.run(), "completed")
        reconnector.wait.assert_called_once()
        self.assertEqual((run.moved, len(run.results)), (3, 3))
        self.assertEqual(self.world.opened, [CHEST, CHEST])
        self.assertEqual(run.alert(), "Tidy finished")
        self.assertEqual(run.summary(), "Tidy: moved 3 of 3")

    def test_closed_bank_is_not_resumed(self):
        """Anything carried outside the backpack is behind the closed bank."""
        items = [self.world.add(0x1234 + n) for n in range(2)]
        run, reconnector = self.drop_after_first(*items)
        original = self.tidying.holders

        def in_bank(serial):
            """Put the chest in the bank."""
            return (0xB0B, SELF) if serial == CHEST else original(serial)

        with patch.object(self.tidying, "holders", in_bank):
            self.assertEqual(run.run(), "disconnected")
        reconnector.wait.assert_called_once()  # A refusal is never retried.
        self.assertIn("in the bank", run.stop_detail)
        self.assertEqual(run.results[1].reason, "not reached")
        self.assertEqual(run.alert(), "Tidy stopped")

    def test_unreachable_chest_is_not_resumed(self):
        """The chest is checked again before anything else moves."""
        items = [self.world.add(0x1234 + n) for n in range(2)]
        run, _reconnector = self.drop_after_first(*items)
        drop = self.world.on_move

        def drop_and_drift(serial):
            """Come back online too far from the chest."""
            drop(serial)
            self.world.distance = 9

        self.world.on_move = drop_and_drift
        self.assertEqual(run.run(), "disconnected")
        self.assertIn("tiles away", run.stop_detail)
        self.assertEqual(self.world.items[items[1]].holder, PACK)

    def test_stop_while_offline_is_the_users_stop(self):
        """Stop ends the wait and is not reported as a disconnect."""
        items = [self.world.add(0x1234 + n) for n in range(2)]

        def stop(_stop_event, _name, **_options):
            """Click Stop while waiting."""
            run.terminate()
            return "manual", "stopped while waiting to reconnect"

        run, _reconnector = self.drop_after_first(*items, wait=stop)
        self.assertEqual(run.run(), "manual")
        self.assertEqual(run.moved, 1)

    def test_only_moves_with_a_known_result_are_settled(self):
        """A refused item was seen to stay; a vanished one remains in doubt."""
        inventory = self.tidying.inventory
        self.addCleanup(inventory.forget_unconfirmed_moves)
        for on_move, full, in_doubt in (
            (None, True, False),
            (None, False, False),
            (self.world.items.pop, False, True),
        ):
            with self.subTest(full=full, in_doubt=in_doubt):
                item = self.world.add(0x1234)
                self.world.full = {CHEST} if full else set()

                def sent(serial, on_move=on_move):
                    """Leave the move unconfirmed, as a slow server would."""
                    inventory._moves.unconfirmed = {serial}
                    if on_move:
                        on_move(serial)

                self.world.on_move = sent
                self.tidy(item)
                self.assertEqual(
                    inventory.unconfirmed_moves(), {item} if in_doubt else set()
                )


class TidyWindowTests(TidyingCase):
    """Check the window's rules, saved choices and button without Tk."""

    def make_app(self):
        """Create a controller without reading saved preferences."""
        import uuot

        from gui.settings import Settings

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Tailoring"
        settings = MagicMock(spec=Settings)
        settings.last_skill.return_value = ""
        settings.containers.return_value = {}
        settings.stat_limits.return_value = {}
        settings.walk_radius.return_value = 10
        return uuot.UltimateUOTrainer(window, settings), window, elements

    def test_button_opens_the_window_and_close_abandons_it(self):
        """The window gets the current character and the saved choices."""
        app, window, _elements = self.make_app()
        app._on_tidy()
        window.open_tidy_window.assert_called_once_with(
            app.selection.character_id, app._settings, ANY
        )
        app._on_close()
        window.open_tidy_window.return_value.abandon.assert_called_once_with()

    def run_from_window(self, app, window):
        """Start one move as the Tidy window does and wait for its end."""
        serial = self.world.add(PICKAXE)
        item = self.listed()[serial]
        app._on_tidy()
        start = window.open_tidy_window.call_args.args[2]
        events, ended = [], []
        target = self.tidying.destination(BAG)
        create = partial(self.tidying.Tidy, [(item, target)])
        tidy = start(create, events.append, ended.append)
        app._thread.join(timeout=2)
        self.assertEqual(ended, [tidy])
        return tidy, [event.message for event in events]

    def test_moves_run_as_the_trainers_own_run(self):
        """Both windows see progress, and the end unlocks and alerts."""
        app, window, elements = self.make_app()
        window.get_resume.return_value = False
        tidy, messages = self.run_from_window(app, window)
        self.assertIs(app._run, tidy)
        self.assertIsNone(tidy._reconnector)
        self.assertEqual(messages, ["Moving Thing (1 of 1)…"])
        shown = [call.args[0] for call in elements["status_bar"].Update.call_args_list]
        self.assertEqual(shown[-2:], [*messages, "Tidy: moved 1 of 1"])
        locks = [call.kwargs for call in elements["tidy"].Update.call_args_list]
        self.assertEqual(locks[-2:], [{"disabled": True}, {"disabled": False}])
        elements["alert"].Update.assert_called_once_with("Tidy finished")

    def test_moves_resume_only_when_opted_in(self):
        """The Setup option also covers tidying."""
        app, window, _elements = self.make_app()
        window.get_resume.return_value = True
        tidy, _messages = self.run_from_window(app, window)
        self.assertIsNotNone(tidy._reconnector)

    def test_button_refuses_while_running_or_disconnected(self):
        """Training and tidying must never share the client."""
        app, window, _elements = self.make_app()
        app._thread = MagicMock(spec=threading.Thread)
        app._thread.is_alive.return_value = True
        app._on_tidy()
        app._thread = None
        self.identity.return_value = ""
        app._on_tidy()
        window.open_tidy_window.assert_not_called()

    def test_training_disables_the_button(self):
        """The Tidy button follows the other setup controls."""
        from gui.controls import set_training

        window, elements = _make_mock_window()
        set_training(window, True)
        elements["tidy"].Update.assert_called_once_with(disabled=True)

    def test_notes_labels_and_summary(self):
        """Every row says what will happen, and same-named bags differ."""
        from gui.tidy import destination_labels, item_note, tidy_summary

        Destination = self.tidying.Destination
        labels = destination_labels(
            [Destination(1, "Bag"), Destination(2, "Bag"), Destination(3, "Bag", False)]
        )
        self.assertEqual(labels, {1: "Bag", 2: "Bag #2", 3: "Bag (outside)"})
        item = self.tidying.Item(9, 1, 0, 1, "Hat", "other", "", (BAG, PACK))
        self.assertEqual(item_note(item, CHEST, "Chest", True), "Moves to Chest")
        self.assertEqual(item_note(item, CHEST, "Chest", False), "Stays")
        self.assertEqual(item_note(item, 0, "", True), "Stays")
        self.assertEqual(item_note(item, BAG, "Bag", True), "Already there")
        kept = item._replace(problem="blessed")
        self.assertEqual(item_note(kept, CHEST, "Chest", True), "Stays: blessed")
        run = SimpleNamespace(moved=1, results=[1, 2], stop_detail="stopped")
        self.assertEqual(tidy_summary(run), "Moved 1 of 2. Ended early: stopped.")

    def test_only_ticked_items_with_a_usable_destination_move(self):
        """Without a choice, or with its chest out of reach, nothing moves."""
        from gui.tidy import TidyWindow

        ticked, unticked = self.world.add(PICKAXE), self.world.add(PICKAXE)
        self.world.add(INGOT)
        self.world.add(PICKAXE, lines={1038021: ()})
        window = TidyWindow.__new__(TidyWindow)
        window._items = self.listed()
        window._unticked = {unticked}
        window._targets = {}
        window._destinations = {CHEST: self.tidying.destination(CHEST)}
        self.assertEqual(window._moves(), [])
        window._targets = {"tools": CHEST, "materials": 0xDEAD}
        self.assertEqual([item.serial for item, _ in window._moves()], [ticked])

    def test_failed_refresh_keeps_items_unticked(self):
        """A dropped connection must not tick items the player unticked."""
        from gui import tidy

        unticked, ticked = self.world.add(PICKAXE), self.world.add(PICKAXE)
        window = tidy.TidyWindow.__new__(tidy.TidyWindow)
        window._character_id = "TestShard:1"
        window._stop = threading.Event()
        window._targets = {"tools": CHEST}
        window._unticked = {unticked}
        window._summary = ""
        window._status = MagicMock()
        window._updates = MagicMock()
        for name in ("_show_choices", "_show_items", "_sync"):
            setattr(window, name, MagicMock())

        def refresh():
            """Scan and show the result as the Tk thread would."""
            window._scan(dict(window._targets))
            window._show_scan(*window._updates.post.call_args.args[1])

        with patch.object(tidy, "ObjAtLayer", return_value=0):
            with patch.object(tidy, "scan", side_effect=ConnectionError):
                refresh()
            self.assertEqual(window._moves(), [])
            refresh()
        self.assertEqual([item.serial for item, _ in window._moves()], [ticked])

    def test_choices_are_saved_per_character(self):
        """Choices survive a restart, and Leave forgets them."""
        from gui.settings import Settings

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            settings = Settings(path)
            self.assertEqual(settings.tidy("A"), {})
            self.assertTrue(settings.save_tidy("A", "tools", BAG))
            settings.save_tidy("B", "tools", CHEST)
            self.assertEqual(Settings(path).tidy("A"), {"tools": BAG})
            settings.save_tidy("A", "tools", 0)
            self.assertEqual(settings.tidy("A"), {})
            self.assertEqual(settings.tidy("B"), {"tools": CHEST})
            self.assertFalse(settings.save_tidy("", "tools", BAG))
            path.write_text(json.dumps({"tidy": {"A": {"tools": "x", "food": True}}}))
            self.assertEqual(settings.tidy("A"), {})

    def test_failed_tidy_launch_unlocks_both_windows(self):
        """A worker launch failure rolls back both main and Tidy windows."""
        from gui.controller import UltimateUOTrainer
        from gui.settings import Settings
        from gui.tidy import TidyWindow

        self.world.add(PICKAXE)
        with tempfile.TemporaryDirectory() as folder:
            window, elements = _make_mock_window()
            window.get_skill_choice.return_value = "Hiding"
            app = UltimateUOTrainer(
                window=window, settings=Settings(Path(folder) / "state.json")
            )
            app._on_tidy()
            start = window.open_tidy_window.call_args.args[2]

            dialog = TidyWindow.__new__(TidyWindow)
            dialog._start_run = start
            dialog._items = self.listed()
            dialog._unticked = set()
            dialog._targets = {"tools": CHEST}
            dialog._destinations = {CHEST: self.tidying.destination(CHEST)}
            dialog._notes = {}
            dialog._tidy = None
            dialog.worker = None
            dialog._status = MagicMock()
            dialog._updates = MagicMock()
            dialog._sync = MagicMock()

            with patch(
                "gui.controller.threading.Thread.start", side_effect=RuntimeError
            ):
                dialog._on_tidy()

            self.assertIsNone(app._run)
            self.assertIsNone(app._thread)
            self.assertIsNone(dialog._tidy)
            self.assertFalse(dialog.busy)
            locks = [c.kwargs for c in elements["tidy"].Update.call_args_list]
            self.assertEqual(locks[-2:], [{"disabled": True}, {"disabled": False}])
            self.assertIn("Could not start", dialog._status.set.call_args.args[0])

    def test_failed_scan_launch_clears_worker(self):
        """A scan thread launch failure must not leave Tidy stuck busy."""
        from gui.tidy import TidyWindow

        dialog = TidyWindow.__new__(TidyWindow)
        dialog._tidy = None
        dialog.worker = None
        dialog._status = MagicMock()
        dialog._sync = MagicMock()

        with patch("gui.tidy.threading.Thread.start", side_effect=RuntimeError):
            dialog._start(lambda: None)

        self.assertIsNone(dialog.worker)
        self.assertFalse(dialog.busy)
        self.assertEqual(dialog._sync.call_count, 2)
        self.assertIn("Could not start", dialog._status.set.call_args.args[0])

    def test_disconnected_refresh_reports_disconnect(self):
        """Refreshing Tidy while disconnected reports disconnect, not char switch."""
        from gui import tidy

        dialog = tidy.TidyWindow.__new__(tidy.TidyWindow)
        dialog._character_id = "TestShard:1"
        dialog._stop = threading.Event()
        dialog._updates = MagicMock()
        with patch.object(tidy.character, "identity", return_value=""):
            dialog._scan({})
        items, found, problems = dialog._updates.post.call_args.args[1]
        self.assertEqual((items, found, problems), ([], {}, "Stealth disconnected."))
