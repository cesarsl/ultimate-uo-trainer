"""Regression tests for production reported across recipe changes."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window


class OutputTests(TrainerTestCase):
    """Run real crafting ticks against a simulated backpack."""

    def setUp(self):
        """Start just below the transition from Scissors to Scribe's Pen."""
        super().setUp()
        from packages.crafting import Tinkering

        window, self.elements = _make_mock_window()
        self.trainer = Tinkering(window)
        self.trainer._current = 54.9
        self.trainer._output_container_id = 0xCAFE
        self.trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetGumpsCount.return_value = 1
        self.items = {}
        self.stealth_mock.GetType.side_effect = self.items.__getitem__
        self.stealth_mock.GetQuantity.return_value = 1
        scan = patch("packages.crafting.outputs.find_ids", side_effect=self._find)
        scan.start()
        self.addCleanup(scan.stop)

    def _find(self, backpack, graphics=None):
        return [i for i, g in self.items.items() if not graphics or g in graphics]

    def test_deposit_limits_and_status_follow_configuration(self):
        """Deposit at either threshold and report the limit still exceeded."""
        from packages.crafting import materials

        self.items[1] = 0x0F9F
        client = self.stealth_mock
        client.MaxWeight.return_value = 100
        client.Weight.return_value = 69
        with patch.multiple(
            materials, WEIGHT_LIMIT_RATIO=0.70, BACKPACK_ITEM_LIMIT=3
        ), patch("packages.crafting.outputs.move_stack", return_value=True) as move:
            self.trainer._record_crafted_outputs((0x0F9F,))
            move.assert_not_called()
            client.Weight.side_effect = [70, 74]
            self.assertTrue(self.trainer._deposit_if_needed())
            status = self.elements["status_bar"].Update
            self.assertIn("at or above 70%", status.call_args.args[0])
            client.Weight.side_effect = None
            self.items.update({2: 0x0F9F, 3: 0x1234})
            self.trainer._record_crafted_outputs((0x0F9F,))
            self.assertIn("at least 3 items", status.call_args.args[0])
            self.assertEqual([c.args[0] for c in move.call_args_list], [1, 2])

    def test_late_scissors_before_switch_and_existing_pen(self):
        """Credit late scissors and a new pen, never a previously owned pen."""
        self.items[1] = 0x0FBF
        self.trainer.perform_skill()
        self.assertFalse(self.trainer._pending_outputs)
        self.items[2] = 0x0F9F
        self.trainer._current = 55.0
        with patch.object(
            self.trainer._gump, "craft_gump_text", side_effect=self._add_pen
        ):
            self.trainer.perform_skill()
        self.assertEqual(self.trainer._pending_outputs, {2: 1, 3: 1})
        with patch("packages.crafting.outputs.move_stack", return_value=True) as move:
            self.trainer._on_skill_cap()
        self.assertCountEqual(
            [c.args for c in move.call_args_list], [(2, 1, 0xCAFE), (3, 1, 0xCAFE)]
        )

    def _add_pen(self, _index):
        self.items[3] = 0x0FBF
        return ""

    def test_last_scissors_arrive_during_first_pen_craft(self):
        """The first post-switch scan can still see the previous product."""
        self.trainer.perform_skill()
        self.trainer._current = 55.0

        def finish_both(index):
            """Deliver updates for both recipes together."""
            self.items[2] = 0x0F9F
            return self._add_pen(index)

        with patch.object(
            self.trainer._gump, "craft_gump_text", side_effect=finish_both
        ):
            self.trainer.perform_skill()
        self.assertEqual(self.trainer._pending_outputs, {2: 1, 3: 1})
        self.items[4] = 0x0F9F
        self.trainer.perform_skill()
        self.assertEqual(self.trainer._pending_outputs, {2: 1, 3: 1})

    def test_late_lockpick_after_partial_deposit(self):
        """Protect ten original units even if ServUO renumbers the remainder."""
        lockpick = 0x14FC
        client = self.stealth_mock
        for remainder in (1, 2):
            with self.subTest(remainder=remainder):
                self.items.clear()
                self.items[1] = lockpick
                client.GetQuantity.return_value = 10
                self.trainer._refresh_outputs((), baseline_types=(lockpick,))
                client.GetQuantity.return_value = 14
                self.trainer._record_crafted_outputs((lockpick,))

                def split(*args, serial=remainder):
                    """Simulate the stack left in the backpack after the move."""
                    self.items.clear()
                    self.items[serial] = lockpick
                    client.GetQuantity.return_value = 10
                    return True

                client.MoveItem.reset_mock()
                client.MoveItem.side_effect = split
                client.FindFullQuantity.side_effect = [14, 10]
                self.assertTrue(self.trainer._deposit_if_needed(force=True))
                client.MoveItem.assert_called_once_with(1, 4, 0xCAFE, 0, 0, 0)
                self.assertFalse(self.trainer._pending_outputs)

                client.GetQuantity.return_value = 11
                self.trainer._refresh_outputs((lockpick,))
                self.assertEqual(self.trainer._pending_outputs, {remainder: 1})

    def test_stack_loss_and_missing_serial_reduce_pending_amount(self):
        """Never replace lost production with units from the original stack."""
        lockpick = 0x14FC
        self.items[1] = lockpick
        self.stealth_mock.GetQuantity.return_value = 10
        self.trainer._refresh_outputs((), baseline_types=(lockpick,))
        self.stealth_mock.GetQuantity.return_value = 14
        self.trainer._record_crafted_outputs((lockpick,))
        self.stealth_mock.GetQuantity.return_value = 11
        self.trainer._refresh_outputs((lockpick,))
        self.assertEqual(self.trainer._pending_outputs, {1: 1})
        self.items.clear()
        self.trainer._refresh_outputs((lockpick,))
        self.assertFalse(self.trainer._pending_outputs)
