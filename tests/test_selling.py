"""Selling rules: plain items only, verified results and tidy cleanup."""

import threading
from functools import partial
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window

PACK, CHEST, VENDOR, BAG = 0xAAAA, 0xC000, 0xF000, 0xB000
DAGGER, INGOT, GOLD = 0x0F52, 0x1BF2, 0x0EED
PLAIN = {1023922: (), 1072788: ("1",), 1060639: ("39", "39")}


def make_app():
    """Create a controller without reading saved preferences."""
    import uuot

    from gui.settings import Settings

    window, elements = _make_mock_window()
    window.get_skill_choice.return_value = "Tailoring"
    settings = MagicMock(spec=Settings)
    settings.last_skill.return_value = ""
    settings.containers.return_value = {"output_container": CHEST}
    settings.stat_limits.return_value = {}
    settings.walk_radius.return_value = 10
    return uuot.UltimateUOTrainer(window, settings), window, elements


class World:
    """A small backpack, container and vendor that sells like Stealth does."""

    def __init__(self):
        self.items = {}
        self.next = 0x4000
        self.rules = {}
        self.hook = (0, 0)
        self.buys = {DAGGER: 10, INGOT: 3}
        self.sale_sizes = []
        self.on_sale = None
        self.on_move = None
        self.max_weight = 1000
        self.add(GOLD, PACK, 1000)

    def add(self, graphic, holder, quantity=1, hue=0, lines=None, weight=1):
        """Place one stack and return its serial."""
        self.next += 1
        self.items[self.next] = SimpleNamespace(
            graphic=graphic,
            holder=holder,
            quantity=quantity,
            hue=hue,
            lines=dict(PLAIN if lines is None else lines),
            weight=weight,
        )
        return self.next

    def find_ids(self, holder, graphics=None, *, hue=None):
        """Match inventory.find_ids()."""
        return tuple(
            serial
            for serial, item in self.items.items()
            if item.holder == holder
            and (graphics is None or item.graphic in graphics)
            and (hue is None or item.hue == hue)
        )

    def count(self, holder, graphic, *, hue=None):
        """Match inventory.count_units()."""
        found = self.find_ids(holder, (graphic,), hue=hue)
        return sum(self.items[serial].quantity for serial in found)

    def stacks(self, holder, graphics, *, hue=None):
        """Match inventory.stacks()."""
        for serial in self.find_ids(holder, graphics, hue=hue):
            item = self.items[serial]
            yield SimpleNamespace(serial=serial, quantity=item.quantity)

    def move(self, serial, quantity, holder, *, stop_event, **options):
        """Match inventory.move_stack()."""
        if stop_event.is_set() and not options.get("allow_after_stop"):
            return False
        item = self.items[serial]
        if quantity < item.quantity:
            item.quantity -= quantity
            self.add(item.graphic, holder, quantity, item.hue, item.lines, item.weight)
        else:
            item.holder = holder
        if self.on_move:
            self.on_move()
        return True

    def request_menu(self, serial):
        """Open the menu, or sell when a hook is waiting for it."""
        if self.hook[0] != serial:
            return
        sizes = 0
        for (graphic, hue), left in tuple(self.rules.items()):
            for item_id in self.find_ids(PACK, (graphic,), hue=hue):
                item = self.items[item_id]
                taken = min(left, item.quantity)
                if not taken or graphic not in self.buys:
                    continue
                left -= taken
                sizes += 1
                item.quantity -= taken
                if not item.quantity:
                    del self.items[item_id]
                self.add(GOLD, PACK, taken * self.buys[graphic])
        self.sale_sizes.append(sizes)
        if self.on_sale:
            self.on_sale()

    def rule(self, graphic, hue, quantity):
        """Match AutoSell(), where a zero quantity removes a rule."""
        if quantity:
            self.rules[graphic, hue] = quantity
        else:
            self.rules.pop((graphic, hue), None)


class SellingCase(TrainerTestCase):
    """Route the selling module to a simulated vendor."""

    def setUp(self):
        """Route the module's client calls to a fresh world."""
        super().setUp()
        from packages import selling

        self.selling = selling
        world = self.world = World()

        def read(field):
            """Read one attribute by serial."""
            return lambda serial: getattr(world.items[serial], field)

        def set_hook(serial, entry):
            """Match SetContextMenuHook()."""
            world.hook = (serial, entry)

        menu = {
            "ID": VENDOR,
            "Entries": [
                {"Tag": 0, "IntLocID": 3006103},
                {"Tag": 2, "IntLocID": 3006104},
            ],
        }
        self.menu = MagicMock(return_value=menu)
        self.distance = MagicMock(return_value=2)
        self.identity = MagicMock(return_value="TestShard:1")
        self.use = MagicMock()
        self.connected = MagicMock(return_value=True)
        self.carried = MagicMock(return_value=False)
        clock = iter(range(10**9))
        changes = {
            "AutoSell": world.rule,
            "Backpack": lambda: PACK,
            "ClearContextMenu": MagicMock(),
            "GetColor": read("hue"),
            "GetContextMenuRec": self.menu,
            "GetDistance": self.distance,
            "GetQuantity": read("quantity"),
            "GetTooltip": lambda serial: "dagger|Weight: 1 stone",
            "GetType": read("graphic"),
            "IsContainer": lambda serial: serial in (BAG, CHEST),
            "ObjAtLayer": lambda _layer: 0,
            "RequestContextMenu": world.request_menu,
            "SetContextMenuHook": set_hook,
            "UseObject": self.use,
            "on_character": self.carried,
            "tooltip": lambda serial: dict(world.items[serial].lines),
            "sleep": lambda _seconds: None,
            "monotonic": lambda: next(clock) / 10,
            "MENU_WAIT_SECONDS": 0.5,
        }
        inventory = {
            "find_ids": world.find_ids,
            "count_units": world.count,
            "stacks": world.stacks,
            "move_stack": world.move,
            "weight": lambda serial: world.items[serial].weight,
            "tooltip_ids": lambda serial: frozenset(world.items[serial].lines),
        }
        character = {
            "identity": lambda: self.identity() if self.connected() else "",
            "connected": self.connected,
            "dead": lambda: False,
            "weight": lambda: sum(
                item.weight
                for item in world.items.values()
                if item.holder == PACK and item.graphic != GOLD
            ),
            "max_weight": lambda: world.max_weight,
        }
        for target, values in (
            (selling, changes),
            (selling.inventory, inventory),
            (selling.character, character),
        ):
            patcher = patch.multiple(target, **values)
            patcher.start()
            self.addCleanup(patcher.stop)

    def scan(self):
        """List the groups in both places."""
        return self.selling.scan(CHEST, SimpleNamespace(
            wait=lambda _seconds: False, is_set=lambda: False
        ))

    def sale(self, groups=None, container=CHEST, **options):
        """Prepare a sale whose pauses do not wait."""
        groups = groups or [group for group in self.scan() if not group.problem]
        vendor = self.selling.Vendor(VENDOR, "Lars", 2)
        sale = self.selling.Sale(
            groups, vendor, container, character_id="TestShard:1", **options
        )
        stop = sale._stop_event
        stop.wait = lambda _seconds: stop.is_set()
        return sale

    def assert_clean(self):
        """No sell rule or menu hook may outlive a sale."""
        self.assertEqual(self.world.rules, {})
        self.assertEqual(self.world.hook, (0, 0))


class SellingTests(SellingCase):
    """Exercise scanning and sales against the simulated vendor."""

    def test_scan_groups_by_type_and_colour_and_hides_gold(self):
        """Backpack and container quantities share one row per type and hue."""
        self.world.add(DAGGER, PACK)
        self.world.add(DAGGER, CHEST, 2)
        self.world.add(DAGGER, CHEST, hue=33)
        found = {(g.hue, g.in_backpack, g.in_container) for g in self.scan()}
        self.assertEqual(found, {(0, 1, 2), (33, 0, 1)})

    def test_one_special_item_keeps_the_whole_group(self):
        """Stealth can't choose between items of the same type and colour."""
        self.world.add(DAGGER, PACK)
        self.world.add(DAGGER, CHEST, lines={**PLAIN, 1060400: ("5",)})
        (group,) = self.scan()
        self.assertEqual(group.problem, "special properties")

    def test_sale_problem_covers_items_worth_keeping(self):
        """Only fully recognised tooltips are plain."""
        name = {1023922: ()}
        cases = (
            ({}, "unreadable"),
            ({**name, 1038021: ()}, "blessed"),
            ({**name, 1061682: ()}, "insured"),
            ({**name, 1060584: ("50",)}, "tool in use"),
            ({**name, 1073841: ("2", "125", "4")}, "not empty"),
            ({**name, 1073841: ("0", "125", "0")}, ""),
            ({**name, 1060401: ("35",)}, "special properties"),
            ({**name, 1060401: ("35",), 1060636: ()}, ""),
            ({1042971: ("Bob's dagger",)}, "special properties"),
            ({1050039: ("5", "#1027154")}, ""),
            ({1050039: ("5", "lucky ingots")}, "special properties"),
            ({1053099: ("#1053101", "#1025141")}, ""),
            ({1053099: ("#1053101", "Bob's tunic")}, "special properties"),
        )
        for lines, expected in cases:
            with self.subTest(lines=lines):
                serial = self.world.add(DAGGER, PACK, lines=lines)
                self.assertEqual(self.selling.sale_problem(serial), expected)

    def test_closed_bag_blocks_selling(self):
        """ServUO sells from bags whose contents Stealth cannot check."""
        bag = self.world.add(0xE76, PACK, lines={1: (), 1073841: ("3", "125", "3")})
        with patch.object(self.selling, "IsContainer", lambda serial: serial == bag):
            with self.assertRaises(self.selling.HiddenContents):
                self.scan()
            self.use.assert_called_with(bag)
            dagger = self.selling.ItemGroup(DAGGER, 0, "Dagger", 1, 0)
            sale = self.sale([dagger])
            sale.run()
        self.assertIn("could not see inside", sale.stop_detail)
        self.assertEqual(self.world.sale_sizes, [])

    def test_sells_from_both_places(self):
        """Every unit is sold, with matching gold and no leftovers."""
        self.world.add(DAGGER, PACK)
        self.world.add(DAGGER, CHEST)
        self.world.add(INGOT, CHEST, 20)
        sale = self.sale()
        sale.run()
        self.assertEqual((sale.gold, sale.stop_detail), (80, ""))
        self.assertEqual(sorted(r.sold for r in sale.results), [2, 20])
        self.assert_clean()

    def test_large_group_stays_below_the_server_limit(self):
        """ServUO ignores a sale listing 100 or more stacks."""
        for _ in range(150):
            self.world.add(DAGGER, PACK)
        sale = self.sale()
        sale.run()
        self.assertEqual(self.world.sale_sizes, [90, 60])
        self.assertEqual(sale.results[0].sold, 150)

    def test_weight_limit_splits_loads(self):
        """A heavy stack is carried and sold in parts."""
        self.world.max_weight = 50
        self.world.add(INGOT, CHEST, 100, weight=100)
        with patch.object(
            self.selling.inventory, "weight", lambda _serial: None
        ), patch.object(
            self.selling, "unit_weight", lambda _graphic: 1
        ), patch.object(
            self.selling.character, "weight", lambda: self.world.count(PACK, INGOT)
        ):
            sale = self.sale()
            sale.run()
        self.assertEqual(sale.results[0].sold, 100)
        self.assertEqual(len(self.world.sale_sizes), 3)

    def test_refused_items_return_to_the_container(self):
        """Backpack units stay, and borrowed units go back."""
        self.world.buys = {}
        self.world.add(DAGGER, PACK)
        self.world.add(DAGGER, CHEST)
        sale = self.sale()
        sale.run()
        self.assertEqual(sale.results[0].reason, "refused by the vendor")
        self.assertEqual(self.world.count(PACK, DAGGER), 1)
        self.assertEqual(self.world.count(CHEST, DAGGER), 1)
        self.assert_clean()

    def test_stop_while_collecting_returns_items(self):
        """Stop sells nothing more and undoes the unfinished load."""
        self.world.add(DAGGER, CHEST)
        self.world.add(DAGGER, CHEST)
        sale = self.sale()
        self.world.on_move = sale.terminate
        sale.run()
        self.assertEqual(sale.stop_detail, "stopped")
        self.assertEqual(self.world.count(CHEST, DAGGER), 2)
        self.assertEqual(self.world.sale_sizes, [])

    def test_stop_waits_for_a_move_still_in_flight(self):
        """Late arrivals and one rejected return still end in the container."""
        dagger = self.world.add(DAGGER, CHEST)
        sale = self.sale()
        real_move, returns = self.world.move, []

        def move(serial, quantity, holder, **options):
            """Leave the pickup in flight, then reject the first return."""
            if holder == PACK:
                sale.terminate()
                return False
            returns.append(serial)
            return len(returns) > 1 and real_move(serial, quantity, holder, **options)

        def settle(_seconds):
            """Deliver the interrupted pickup."""
            if not returns:
                self.world.items[dagger].holder = PACK

        with patch.object(self.selling.inventory, "move_stack", move), patch.object(
            self.selling, "sleep", settle
        ):
            sale.run()
        self.assertEqual(returns, [dagger, dagger])
        self.assertEqual(self.world.count(CHEST, DAGGER), 1)
        self.assertEqual(sale.results[0].reason, "stopped")

    def test_stop_during_a_sale_still_counts_it(self):
        """A sale that already went through is reported."""
        self.world.add(DAGGER, PACK)
        self.world.add(INGOT, PACK, 5)
        sale = self.sale()
        self.world.on_sale = sale.terminate
        sale.run()
        self.assertEqual(sale.stop_detail, "stopped")
        self.assertEqual(sum(1 for r in sale.results if r.sold), 1)
        self.assertEqual(sale.results[1].reason, "not reached")
        self.assertGreater(sale.gold, 0)
        self.assert_clean()

    def test_character_switch_ends_without_moving_anything_back(self):
        """Nothing may act on another character's items."""
        self.world.add(DAGGER, CHEST)
        self.world.add(DAGGER, CHEST)
        sale = self.sale()

        def switch():
            """Switch profiles after the first item moves."""
            self.identity.return_value = "TestShard:2"
            self.world.on_move = MagicMock()

        self.world.on_move = switch
        sale.run()
        self.assertEqual(sale.stop_detail, "the character changed")
        self.world.on_move.assert_not_called()

    def test_item_that_stops_being_plain_ends_the_sale(self):
        """The list can be out of date by the time Sell is clicked."""
        dagger = self.world.add(DAGGER, PACK)
        sale = self.sale()
        self.world.items[dagger].lines[1038021] = ()
        sale.run()
        self.assertIn("item to keep", sale.stop_detail)
        self.assertEqual(self.world.sale_sizes, [])

    def test_unrelated_sale_and_missing_gold_stop(self):
        """Another Stealth rule or an unpaid sale must not go unnoticed."""
        self.world.add(DAGGER, PACK)
        self.world.add(INGOT, PACK, 5)
        self.world.rules[INGOT, 0] = 5
        dagger = self.selling.ItemGroup(DAGGER, 0, "Dagger", 1, 0)
        sale = self.sale([dagger])
        sale.run()
        self.assertIn("own sell rules", sale.stop_detail)

        self.world.rules.clear()
        self.world.add(DAGGER, PACK)
        self.world.buys = {DAGGER: 0}
        sale = self.sale([dagger])
        sale.run()
        self.assertIn("no gold arrived", sale.stop_detail)

    def test_vendor_problems_stop_the_sale(self):
        """Distance, a missing Sell entry and silence are told apart."""
        self.world.add(DAGGER, PACK)
        for distance, menu, expected in (
            (9, None, "too far away"),
            (2, {"ID": VENDOR, "Entries": []}, "does not buy"),
            (2, None, "did not answer"),
        ):
            with self.subTest(expected=expected):
                self.distance.return_value = distance
                self.menu.return_value = menu
                sale = self.sale()
                sale.run()
                self.assertIn(expected, sale.stop_detail)
                self.assert_clean()

    def test_nearby_vendors_are_sorted_npcs_in_range(self):
        """Skip players and anything beyond the Sell entry's range."""
        distances = {1: 5, 2: 2, 3: 9, 4: 1}
        with patch.object(
            self.selling.targeting, "mobile_ids", return_value=(1, 2, 3, 4)
        ), patch.multiple(
            self.selling,
            GetDistance=distances.get,
            IsNPC=lambda serial: serial != 4,
        ):
            found = self.selling.nearby_vendors()
        self.assertEqual([vendor.serial for vendor in found], [2, 1])


class SaleResumeTests(SellingCase):
    """A reconnected sale goes on from what the backpack shows."""

    def resumable(self, groups=None, wait=None):
        """Prepare a sale with a reconnector that restores the connection."""
        reconnector = MagicMock()

        def back_online(_stop_event, _name, *, check):
            """Reconnect, then report what the run says is missing."""
            self.connected.return_value = True
            problem = check()
            return ("disconnected", problem) if problem else ("", "")

        reconnector.wait.side_effect = wait or back_online
        return self.sale(groups, reconnector=reconnector), reconnector

    def drop(self):
        """Lose the connection once."""
        self.connected.return_value = False
        self.world.on_move = self.world.on_sale = None

    def test_drop_during_a_sale_is_counted_once(self):
        """A sale that went through as the client dropped still counts."""
        for _ in range(100):
            self.world.add(DAGGER, PACK)
        sale, reconnector = self.resumable()
        self.world.on_sale = self.drop
        self.assertEqual(sale.run(), "completed")
        reconnector.wait.assert_called_once()
        self.assertEqual(self.world.sale_sizes, [90, 10])
        self.assertEqual((sale.sold, sale.gold), (100, 1000))
        self.assertEqual(sale.results[0].reason, "")
        self.assertEqual(sale.summary(), "Sell: sold 100 items for 1000 gold")
        self.assertEqual(sale.alert(), "Sale finished")
        self.assert_clean()

    def test_drop_while_collecting_remembers_own_items(self):
        """Items carried before the drop still go back if the vendor refuses."""
        self.world.buys = {}
        self.world.add(DAGGER, PACK)
        self.world.add(DAGGER, CHEST)
        self.world.add(DAGGER, CHEST)
        sale, _reconnector = self.resumable()
        self.world.on_move = self.drop
        self.assertEqual(sale.run(), "completed")
        self.use.assert_called_with(CHEST)  # Its contents are unknown after login.
        self.assertEqual(self.world.count(PACK, DAGGER), 1)
        self.assertEqual(self.world.count(CHEST, DAGGER), 2)
        self.assertEqual(sale.results[0].reason, "refused by the vendor")

    def test_an_offline_backpack_is_not_an_empty_one(self):
        """Stealth finds nothing while offline, which must not count as sold."""
        self.world.add(DAGGER, PACK)
        sale, _reconnector = self.resumable()
        real = self.world.count

        def count(*args, **kwargs):
            """Find nothing while disconnected."""
            return real(*args, **kwargs) if self.connected() else 0

        self.world.on_sale = self.drop
        with patch.object(self.selling.inventory, "count_units", count):
            self.assertEqual(sale.run(), "completed")
        self.assertEqual((sale.sold, sale.gold), (1, 10))

    def test_unusable_vendor_or_bank_is_not_resumed(self):
        """A refusal is final, and borrowed items go back when possible."""
        for name, change, expected in (
            ("vendor", lambda: self.distance.configure_mock(return_value=9), "far"),
            ("bank", lambda: self.carried.configure_mock(return_value=True), "bank"),
        ):
            with self.subTest(name):
                self.world.items.clear()
                self.distance.return_value = 2
                self.carried.return_value = False
                self.world.add(DAGGER, CHEST)
                self.world.add(DAGGER, CHEST)
                sale, reconnector = self.resumable()

                def drop(change=change):
                    """Come back online without something the sale needs."""
                    self.drop()
                    change()

                self.world.on_move = drop
                self.assertEqual(sale.run(), "disconnected")
                reconnector.wait.assert_called_once()
                self.assertIn(expected, sale.stop_detail)
                self.assertEqual(self.world.count(CHEST, DAGGER), 2)
                self.assertEqual(sale.alert(), "Sale stopped")

    def test_drop_without_resume_warns_about_what_is_unknown(self):
        """The result names items and gold that could not be checked."""
        self.world.add(DAGGER, CHEST)
        sale = self.sale()
        self.world.on_sale = self.drop
        self.assertEqual(sale.run(), "disconnected")
        self.assertIn("not confirmed", sale.results[0].reason)
        self.assertIn("may still be in your backpack", sale.results[0].reason)

    def test_stop_while_offline_is_the_users_stop(self):
        """Stop ends the wait and is not reported as a disconnect."""
        self.world.add(DAGGER, CHEST)

        def stop(_stop_event, _name, **_options):
            """Click Stop while waiting."""
            sale.terminate()
            return "manual", "stopped while waiting to reconnect"

        sale, _reconnector = self.resumable(wait=stop)
        self.world.on_move = self.drop
        self.assertEqual(sale.run(), "manual")

    def test_closing_overrides_an_earlier_stop(self):
        """Closing the trainer must not wait for leftovers to go back."""
        self.world.add(DAGGER, CHEST)
        sale = self.sale()

        def close():
            """Stop, then close the trainer."""
            sale.terminate()
            sale.terminate("window_closed")

        self.world.on_move = close
        self.assertEqual(sale.run(), "window_closed")
        self.assertEqual(self.world.count(PACK, DAGGER), 1)
        self.assertIn("1 left in backpack", sale.results[0].reason)

    def test_items_gone_since_the_list_was_read_are_reported(self):
        """Selling less than the row showed is never silent."""
        self.world.add(DAGGER, PACK)
        gone = self.world.add(DAGGER, CHEST)
        sale = self.sale()
        del self.world.items[gone]
        self.assertEqual(sale.run(), "completed")
        self.assertEqual(sale.results[0], (sale.results[0].group, 1, "1 not found"))

    def test_sale_runs_as_the_trainers_own_run(self):
        """Both windows see progress, and the end unlocks and alerts."""
        from packages.selling import Sale

        self.world.add(DAGGER, PACK)
        groups, vendor = self.scan(), self.selling.Vendor(VENDOR, "Lars", 2)
        for resume in (False, True):
            with self.subTest(resume=resume):
                app, window, elements = make_app()
                window.get_resume.return_value = resume
                app._on_sell()
                start = window.open_sell_window.call_args.args[2]
                events, ended = [], []
                sale = start(
                    partial(Sale, groups, vendor, 0), events.append, ended.append
                )
                app._thread.join(timeout=5)
                self.assertEqual(ended, [sale])
                self.assertIs(app._run, sale)
                self.assertEqual(sale._reconnector is not None, resume)
                elements["alert"].Update.assert_called_once_with("Sale finished")
                locks = [c.kwargs for c in elements["sell"].Update.call_args_list]
                self.assertEqual(locks[-2:], [{"disabled": True}, {"disabled": False}])
                if not resume:
                    self.assertEqual(events[0].message, "Selling Dagger…")

    def test_failed_sale_launch_unlocks_both_windows(self):
        """A worker launch failure rolls back both main and Sell windows."""
        from gui.sell import SellWindow

        self.world.add(DAGGER, PACK)
        groups, vendor = self.scan(), self.selling.Vendor(VENDOR, "Lars", 2)
        app, window, elements = make_app()
        app._on_sell()
        start = window.open_sell_window.call_args.args[2]

        dialog = SellWindow.__new__(SellWindow)
        dialog._container = 0
        dialog._start_run = start
        dialog._groups = {"k": groups[0]}
        dialog._ticked = {"k"}
        dialog._vendors = [vendor]
        dialog._vendor = MagicMock()
        dialog._vendor.current.return_value = 0
        dialog._notes = {}
        dialog._sale = None
        dialog.worker = None
        dialog._status = MagicMock()
        dialog._updates = MagicMock()
        dialog._sync = MagicMock()

        with patch("gui.controller.threading.Thread.start", side_effect=RuntimeError):
            dialog._on_sell()

        self.assertIsNone(app._run)
        self.assertIsNone(app._thread)
        self.assertIsNone(dialog._sale)
        self.assertFalse(dialog.busy)
        locks = [c.kwargs for c in elements["sell"].Update.call_args_list]
        self.assertEqual(locks[-2:], [{"disabled": True}, {"disabled": False}])
        self.assertIn("Could not start", dialog._status.set.call_args.args[0])

    def test_failed_scan_launch_clears_worker(self):
        """A scan thread launch failure must not leave Sell stuck busy."""
        from gui.sell import SellWindow

        dialog = SellWindow.__new__(SellWindow)
        dialog._sale = None
        dialog.worker = None
        dialog._status = MagicMock()
        dialog._sync = MagicMock()

        with patch("gui.sell.threading.Thread.start", side_effect=RuntimeError):
            dialog._start(lambda: None)

        self.assertIsNone(dialog.worker)
        self.assertFalse(dialog.busy)
        self.assertEqual(dialog._sync.call_count, 2)
        self.assertIn("Could not start", dialog._status.set.call_args.args[0])

    def test_scan_guards_character_identity_and_disconnect(self):
        """Sell refresh must not open bags on another character or keep stale rows."""
        from gui import sell

        self.world.add(DAGGER, PACK)
        dialog = sell.SellWindow.__new__(sell.SellWindow)
        dialog._character_id = "TestShard:1"
        dialog._container = CHEST
        dialog._scan_stop = threading.Event()
        dialog._updates = MagicMock()

        # Disconnected before scanning -> reports disconnect, no container opened.
        self.world.used = []
        with patch.object(sell.character, "identity", return_value=""):
            dialog._scan()
        groups, vendors, error = dialog._updates.post.call_args.args[1]
        self.assertEqual((groups, vendors, error), ([], [], "Stealth disconnected."))

        # Character changed before scanning -> no bags opened, error shown.
        with patch.object(sell.character, "identity", return_value="Other:2"), patch(
            "gui.sell.scan"
        ) as scan_mock:
            dialog._scan()
        scan_mock.assert_not_called()
        groups, vendors, error = dialog._updates.post.call_args.args[1]
        self.assertEqual((groups, vendors), ([], []))
        self.assertIn("character changed", error.casefold())

        # Character changed mid-scan -> stale scan results discarded.
        vendor = self.selling.Vendor(VENDOR, "Lars", 2)
        with patch.object(
            sell.character, "identity", side_effect=["TestShard:1", "Other:2"]
        ), patch("gui.sell.nearby_vendors", return_value=[vendor]), patch(
            "gui.sell.scan", return_value=self.scan()
        ):
            dialog._scan()
        groups, vendors, error = dialog._updates.post.call_args.args[1]
        self.assertEqual((groups, vendors), ([], []))
        self.assertIn("character changed", error.casefold())


class SellButtonTests(TrainerTestCase):
    """Check when the window may open and how it closes."""

    def test_opens_with_the_saved_output_container(self):
        """The window gets the revalidated container and current character."""
        app, window, _elements = make_app()
        app._on_sell()
        window.open_sell_window.assert_called_once()
        self.assertEqual(window.open_sell_window.call_args.args[0], "TestShard:99999")
        self.assertEqual(window.open_sell_window.call_args.args[1], CHEST)
        app._on_close()
        window.open_sell_window.return_value.abandon.assert_called_once_with()

    def test_refuses_while_running_or_disconnected(self):
        """Training and selling must never share the client."""
        app, window, _elements = make_app()
        app._thread = MagicMock(spec=threading.Thread)
        app._thread.is_alive.return_value = True
        app._on_sell()
        app._thread = None
        self.stealth_mock.Connected.return_value = False
        app._on_sell()
        window.open_sell_window.assert_not_called()

    def test_training_disables_the_button(self):
        """The Sell button follows the other setup controls."""
        from gui.controls import set_training

        window, elements = _make_mock_window()
        set_training(window, True)
        elements["sell"].Update.assert_called_once_with(disabled=True)

    def test_rows_and_summary(self):
        """Kept rows have no checkbox, and early stops are visible."""
        from gui.sell import group_row, result_note, sale_summary
        from packages.selling import GroupResult, ItemGroup

        group = ItemGroup(DAGGER, 33, "Dagger", 1, 0)
        self.assertEqual(group_row(group, True), ("☑", "Dagger", "0x0021", 1, "—", ""))
        kept = group._replace(problem="blessed")
        self.assertEqual(group_row(kept)[0], "")
        self.assertEqual(group_row(kept)[-1], "Kept: blessed")
        result = GroupResult(group, 1, "")
        sale = SimpleNamespace(
            results=[result], sold=1, gold=10, stop_detail="stopped"
        )
        self.assertEqual(result_note(result), "Sold 1")
        self.assertEqual(
            sale_summary(sale), "Sold 1 item for 10 gold. Ended early: stopped."
        )

    def test_disconnect_during_sell_group_records_group_reason(self):
        """A disconnect mid-group records a reason on that group's result."""
        from packages.selling import ItemGroup, Sale, Vendor

        group = ItemGroup(DAGGER, 0, "Dagger", 2, 0)
        sale = Sale(
            [group],
            Vendor(VENDOR, "Lars", 2),
            0,
            character_id="TestShard:99999",
        )
        with patch.object(
            sale, "_load", side_effect=ConnectionError("dropped")
        ), patch("packages.selling.reveal_backpack"):
            sale.run()
        self.assertEqual(sale.stop_detail, "Stealth disconnected")
        self.assertEqual(len(sale.results), 1)
        self.assertIn("Stealth disconnected", sale.results[0].reason)

    def test_sell_window_refresh_clears_notes_and_preserves_kept_reason(self):
        """Manual Refresh clears old notes, and Kept reasons are never masked."""
        from gui.sell import SellWindow
        from packages.selling import ItemGroup

        win = SellWindow.__new__(SellWindow)
        win.worker = win._sale = None
        win._notes = {f"{DAGGER}:0": "Not sold: refused by the vendor"}
        win._status = MagicMock()
        win._start = MagicMock()
        win._scan = MagicMock()
        win._refresh()
        self.assertEqual(win._notes, {})

        # Even if a note exists during auto-refresh, Kept: <problem> wins.
        win._notes = {f"{DAGGER}:0": "Not sold: refused by the vendor"}
        win._vendors = []
        win._groups = {}
        win._ticked = set()
        win._summary = ""
        win._vendor = MagicMock()
        win._vendor.current.return_value = -1
        win._tree = MagicMock()
        win._tree.get_children.return_value = ()
        win._sync = MagicMock()
        kept = ItemGroup(DAGGER, 0, "Dagger", 1, 0, "blessed")
        win._show_scan([kept], [], "")
        inserted = win._tree.insert.call_args.kwargs["values"]
        self.assertEqual(inserted[-1], "Kept: blessed")
