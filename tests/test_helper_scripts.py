"""Unit tests for standalone item-moving and GM stocking helper scripts."""

import importlib
from unittest.mock import patch

from tests.trainer_support import TrainerTestCase


class HelperScriptsTests(TrainerTestCase):
    """Verify safety guards on standalone scripts under scripts/."""

    def setUp(self):
        """Ensure Stealth client helpers used by standalone scripts are ready."""
        super().setUp()
        self.stealth_mock.ClientPrint.reset_mock()
        self.stealth_mock.UOSay.reset_mock()
        self.stealth_mock.Wait.reset_mock()
        self.stealth_mock.MoveItem.reset_mock()
        self.stealth_mock.MoveItem.return_value = True
        self.stealth_mock.MoveItem.side_effect = None
        self.stealth_mock.WaitForTarget.return_value = True
        self.stealth_mock.WaitForTarget.side_effect = None
        self.stealth_mock.GetParent.side_effect = None
        self.stealth_mock.GetFindedList.side_effect = None
        self.stealth_mock.FindTypeEx.side_effect = None
        self.stealth_mock.IsContainer.side_effect = None
        self.stealth_mock.IsContainer.return_value = True
        self.stealth_mock.ClientTargetResponse.side_effect = None
        orig_find_type_ex = self.stealth_mock.FindTypeEx.return_value
        orig_finded = self.stealth_mock.GetFindedList.return_value
        orig_backpack = self.stealth_mock.Backpack.return_value
        self.addCleanup(
            setattr, self.stealth_mock.FindTypeEx, "return_value", orig_find_type_ex
        )
        self.addCleanup(
            setattr, self.stealth_mock.GetFindedList, "return_value", orig_finded
        )
        self.addCleanup(
            setattr, self.stealth_mock.Backpack, "return_value", orig_backpack
        )
        self.addCleanup(setattr, self.stealth_mock.FindTypeEx, "side_effect", None)
        self.addCleanup(setattr, self.stealth_mock.GetFindedList, "side_effect", None)
        self.addCleanup(setattr, self.stealth_mock.GetParent, "side_effect", None)
        self.addCleanup(setattr, self.stealth_mock.IsContainer, "side_effect", None)
        self.addCleanup(setattr, self.stealth_mock.MoveItem, "side_effect", None)
        self.addCleanup(
            setattr, self.stealth_mock.ClientTargetResponse, "side_effect", None
        )
        self.addCleanup(setattr, self.stealth_mock.ShardName, "side_effect", None)
        self.addCleanup(setattr, self.stealth_mock.UOSay, "side_effect", None)
        printer = patch("builtins.print")
        self.print_mock = printer.start()
        self.addCleanup(printer.stop)
        self.addCleanup(setattr, self.stealth_mock.ClientPrint, "side_effect", None)
        self.addCleanup(setattr, self.stealth_mock.Connected, "side_effect", None)

    def _reload(self, name: str):
        module = importlib.import_module(name)
        return importlib.reload(module)

    def test_empty_bank_moves_nested_items_inside_out(self):
        """Move deepest items before their parent bags after double confirmation."""
        empty_bank = self._reload("empty_bank")
        bank, trash, bag, gem = 0xB000, 0x7000, 0xB001, 0xB002
        parents = {bag: bank, gem: bag, trash: 0}

        self.stealth_mock.ObjAtLayer.return_value = bank
        self.stealth_mock.ClientTargetResponse.side_effect = [
            {"ID": trash},
            {"ID": trash},
        ]
        # First scan returns [bag, gem] (bag via FindTypeEx first, gem via list).
        # Final scan after emptying returns nothing.
        self.stealth_mock.FindTypeEx.side_effect = [bag, 0]
        self.stealth_mock.GetFindedList.side_effect = [[gem], []]
        self.stealth_mock.GetParent.side_effect = lambda s: parents.get(s, 0)

        moved_order = []

        def _move(serial, amount, dest, _x, _y, _z):
            moved_order.append((serial, amount, dest))
            parents[serial] = dest
            return True

        self.stealth_mock.MoveItem.side_effect = _move
        with patch.object(empty_bank, "sleep"):
            empty_bank.main()

        self.assertEqual(moved_order, [(gem, 0, trash), (bag, 0, trash)])
        self.assertIn(
            "Bank emptied: 2 items moved or deleted",
            self.stealth_mock.ClientPrint.call_args.args[0],
        )

    def test_empty_bank_cancels_on_mismatch_or_character_switch(self):
        """Refuse to move items if confirmation differs or profile changes."""
        empty_bank = self._reload("empty_bank")
        bank, trash = 0xB000, 0x7000
        self.stealth_mock.ObjAtLayer.return_value = bank
        self.stealth_mock.FindTypeEx.return_value = 0xB001
        self.stealth_mock.GetFindedList.return_value = [0xB001]
        self.stealth_mock.GetParent.side_effect = {0xB001: bank, trash: 0}.get

        # Mismatched confirmation target.
        self.stealth_mock.ClientTargetResponse.side_effect = [
            {"ID": trash},
            {"ID": 0x7001},
        ]
        empty_bank.main()
        self.stealth_mock.MoveItem.assert_not_called()

        # Profile switch during confirmation.
        self.stealth_mock.ClientTargetResponse.side_effect = [
            {"ID": trash},
            {"ID": trash},
        ]
        self.stealth_mock.ShardName.side_effect = [
            "TestShard",
            "TestShard",
            "OtherShard",
        ]
        empty_bank.main()
        self.stealth_mock.ShardName.side_effect = None
        self.stealth_mock.MoveItem.assert_not_called()
        self.assertIn(
            "Character changed or disconnected",
            self.stealth_mock.ClientPrint.call_args.args[0],
        )

    def test_empty_bank_stops_cleanly_on_connection_error(self):
        """A disconnect during verification must abort instead of counting as moved."""
        empty_bank = self._reload("empty_bank")
        bank, trash, item = 0xB000, 0x7000, 0xB001
        self.stealth_mock.ObjAtLayer.return_value = bank
        self.stealth_mock.ClientTargetResponse.side_effect = [
            {"ID": trash},
            {"ID": trash},
        ]
        self.stealth_mock.FindTypeEx.return_value = item
        self.stealth_mock.GetFindedList.return_value = [item]

        calls = {"count": 0}

        def _parent(serial):
            if serial == trash:
                return 0
            calls["count"] += 1
            # 1: initial depth map, 2: pre-move recheck, 3+: verify_left_bank drops.
            if calls["count"] >= 3:
                self.stealth_mock.ClientPrint.side_effect = ConnectionError("dead")
                raise ConnectionError("lost connection")
            return bank

        self.stealth_mock.GetParent.side_effect = _parent
        with patch.object(empty_bank, "sleep"):
            empty_bank.main()

        self.assertEqual(
            self.print_mock.call_args.args[0],
            "Stopped: client disconnected.",
        )

    def test_empty_bank_does_not_report_emptied_on_silent_disconnect(self):
        """Game disconnect on the last item must not print 'Bank emptied'."""
        empty_bank = self._reload("empty_bank")
        bank, trash, item = 0xB000, 0x7000, 0xB001
        self.stealth_mock.ObjAtLayer.return_value = bank
        self.stealth_mock.ClientTargetResponse.side_effect = [
            {"ID": trash},
            {"ID": trash},
        ]
        self.stealth_mock.FindTypeEx.side_effect = [item, 0]
        self.stealth_mock.GetFindedList.side_effect = [[item], []]

        # Connected during setup/confirm/pre-move, then drops during verify_left_bank.
        connected = iter([True, True, True, True, False, False])
        self.stealth_mock.Connected.side_effect = lambda: next(connected, False)
        parent_calls = {"count": 0}

        def _parent(serial):
            if serial == trash:
                return 0
            parent_calls["count"] += 1
            return bank if parent_calls["count"] <= 2 else 0

        self.stealth_mock.GetParent.side_effect = _parent
        with patch.object(empty_bank, "sleep"):
            empty_bank.main()

        self.assertIn(
            "Stopped after 0 moved: character changed or disconnected.",
            self.stealth_mock.ClientPrint.call_args.args[0],
        )

    def test_move_imbued_daggers_filters_and_aborts_on_unavailable_dest(self):
        """Move only imbued daggers and stop early if destination closes."""
        mod = self._reload("move_imbued_daggers")
        bp, dest = 0xAAAA, 0xBEEF
        plain, imbued1, imbued2 = 0xD001, 0xD002, 0xD003
        self.stealth_mock.Backpack.return_value = bp
        self.stealth_mock.ClientTargetResponse.return_value = {"ID": dest}
        self.stealth_mock.FindTypeEx.side_effect = [plain, 0]
        self.stealth_mock.GetFindedList.side_effect = [[imbued1, imbued2], []]
        tooltips = {
            plain: [{"Cliloc_ID": 1023921}],
            imbued1: [{"Cliloc_ID": mod.IMBUED_CLILOC}],
            imbued2: [{"Cliloc_ID": mod.IMBUED_CLILOC}],
        }
        self.stealth_mock.GetTooltipRec.side_effect = tooltips.get
        parents = {imbued1: bp, imbued2: bp}
        self.stealth_mock.GetParent.side_effect = lambda s: parents.get(s, 0)

        container_checks = iter([True, True, False])
        self.stealth_mock.IsContainer.side_effect = lambda _s: next(
            container_checks, False
        )

        def _move(serial, _amount, target, _x, _y, _z):
            parents[serial] = target
            return True

        self.stealth_mock.MoveItem.side_effect = _move
        mod.main()

        # Only imbued1 moved before destination became unavailable; plain untouched.
        self.stealth_mock.MoveItem.assert_called_once_with(imbued1, 0, dest, 0, 0, 0)
        self.assertIn(
            "Stopped after 1 moved: destination container is unavailable.",
            self.stealth_mock.ClientPrint.call_args.args[0],
        )

    def test_gm_stocking_scripts_stop_on_character_switch_or_disconnect(self):
        """All three GM stocking scripts abort cleanly on switch or ConnectionError."""
        for name in ("prepare_imbuing", "prepare_jingasas", "restock_imbuing"):
            with self.subTest(script=name):
                mod = self._reload(name)
                self.stealth_mock.UOSay.reset_mock()
                self.stealth_mock.ClientTargetResponse.return_value = {"ID": 0xCAFE}
                self.stealth_mock.ShardName.side_effect = ["TestShard", "OtherShard"]
                mod.main()
                self.stealth_mock.ShardName.side_effect = None
                self.stealth_mock.UOSay.assert_not_called()
                self.assertIn(
                    "Character changed or disconnected",
                    self.stealth_mock.ClientPrint.call_args.args[0],
                )

                self.stealth_mock.UOSay.side_effect = ConnectionError("drop")
                self.stealth_mock.ClientPrint.side_effect = (
                    lambda msg: (_ for _ in ()).throw(ConnectionError("dead"))
                    if "Stopped" in msg
                    else None
                )
                mod.main()
                self.stealth_mock.UOSay.side_effect = None
                self.stealth_mock.ClientPrint.side_effect = None
                self.assertEqual(
                    self.print_mock.call_args.args[0],
                    "Stopped: client disconnected.",
                )
