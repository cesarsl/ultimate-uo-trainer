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
        self.trainer._effective = 54.9
        self.trainer._output_container_id = 0xCAFE
        self.trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetGumpsCount.return_value = 1
        self.items = {}
        self.stealth_mock.GetType.side_effect = self.items.__getitem__
        self.stealth_mock.GetQuantity.return_value = 1
        scan = patch("packages.crafting.outputs.find_ids", side_effect=self._find)
        scan.start()
        self.addCleanup(scan.stop)

    def test_blocked_crafts_stop_before_another_tool_use(self):
        """A regular failure breaks a run of blocked requests."""
        stats = self.trainer._craft_stats
        for result in ["blocked"] * 4 + ["failed"] + ["blocked"] * 5:
            stats.begin("Scissors", {})
            stats.record_result(result, ())
        self.assertEqual(stats.blocked_streak, 5)
        with patch("packages.crafting.trainer.log_event") as log:
            self.trainer.perform_skill()
        self.assertTrue(self.trainer._stop_event.is_set())
        self.stealth_mock.UseObject.assert_not_called()
        self.assertEqual(log.call_args.args[0], "craft.stopped")
        self.assertIn("5 blocked", log.call_args.kwargs["reason"])

    def test_stuck_crafting_stops_after_five_minutes(self):
        """Silent clicks alone cannot keep a recipe session running."""
        with patch("packages.crafting.trainer.monotonic", return_value=0) as clock:
            self.trainer.perform_skill()
            clock.return_value = 299
            self.trainer.perform_skill()
            self.assertFalse(self.trainer._stop_event.is_set())
            clock.return_value = 300
            self.trainer.perform_skill()
        self.assertTrue(self.trainer._stop_event.is_set())
        self.assertEqual(self.trainer._craft_stats.attempts, 2)

    def test_watchdog_activity(self):
        """Consumption, successes and skill gains reset the inactivity timer."""
        check = self.trainer._watchdog.check
        stats = self.trainer._craft_stats
        self.assertIsNone(check(0, stats, 0, False, True))
        stats.consumed["0x1bf2"] += 1
        self.assertIsNone(check(300, stats, 0, False, True))
        stats.successes += 1
        self.assertIsNone(check(600, stats, 0, True, True))
        self.assertIsNone(check(900, stats, 900, False, True))

    def test_watchdog_failures_need_a_stall(self):
        """Ordinary failures and long dry spells alone are safe."""
        check = self.trainer._watchdog.check
        stats = self.trainer._craft_stats
        self.assertIsNone(check(0, stats, 0, False, True))
        stats.failures = 30
        self.assertIsNone(check(200, stats, 0, False, True))
        stats.successes = 1
        self.assertIsNone(check(400, stats, 0, False, True))
        stats.failures += 29
        self.assertIsNone(check(600, stats, 0, True, True))
        stats.failures += 1
        self.assertIn("30 failures", check(610, stats, 0, True, True))

    def _find(self, backpack, graphics=None):
        return [i for i, g in self.items.items() if not graphics or g in graphics]

    def _tailoring_run(self, index):
        """Start with one existing garment and simulate a late second one."""
        from packages.crafting import Tailoring

        trainer = Tailoring(_make_mock_window()[0])
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        types = trainer._RECIPES[index].output_types
        self.items[1] = types[0]
        trainer._refresh_outputs((), baseline_types=types)
        trainer._last_output_types = types
        self.items[2] = types[0]
        return trainer

    @patch("packages.crafting.outputs.find_first", return_value=99)
    @patch("packages.crafting.outputs.count_units", side_effect=[0, 1])
    def test_full_backpack_recycles_late_output(self, count, scissors):
        """Find late products before choosing between scissors and deposit."""
        trainer = self._tailoring_run(0)
        self.stealth_mock.GetParent.side_effect = [0xAAAA, 0]
        self.assertTrue(trainer._deposit_if_needed(force=True))
        self.stealth_mock.TargetToObject.assert_called_once_with(2)
        self.assertFalse(trainer._pending_outputs)
        self.assertEqual(trainer._craft_stats.recycled, {hex(self.items[2]): 1})

    @patch("packages.crafting.outputs.find_first", return_value=99)
    @patch("packages.crafting.outputs.count_units")
    def test_recycle_final_garment(self, count, scissors):
        """Recover cloth and leather only from newly crafted items."""
        client = self.stealth_mock
        for index, material, amount in [(1, 0x1766, 4), (4, 0x1081, 3)]:
            trainer = self._tailoring_run(index)
            client.TargetToObject.reset_mock()
            client.GetParent.side_effect = [0xAAAA, 0, 0]
            count.side_effect = [10, 10, 10 + amount]
            trainer._on_skill_cap()
            client.TargetToObject.assert_called_once_with(2)
            self.assertEqual(trainer._craft_stats.recovered, {hex(material): amount})
            self.assertFalse(trainer._pending_outputs)
            self.assertFalse(trainer._craft_stats.deposited)

    @patch("packages.crafting.outputs.find_first", return_value=99)
    @patch("packages.crafting.outputs.count_units", return_value=10)
    def test_unverified_cut_stops_before_next_craft(self, count, scissors):
        """Never deposit or retry after an uncertain cut."""
        trainer = self._tailoring_run(0)
        self.stealth_mock.GetParent.return_value = 0xAAAA
        trainer.perform_skill()
        self.stealth_mock.TargetToObject.assert_called_once_with(2)
        self.assertTrue(trainer._stop_event.is_set())
        self.assertFalse(trainer._craft_stats.recycled)
        self.assertFalse(trainer._craft_stats.deposited)

    @patch("packages.crafting.outputs.find_first", return_value=0)
    @patch("packages.crafting.outputs.move_stack", return_value=True)
    def test_no_scissors_deposits_normally(self, move, scissors):
        """Preserve normal output handling without scissors."""
        trainer = self._tailoring_run(0)
        trainer._on_skill_cap()
        self.stealth_mock.TargetToObject.assert_not_called()
        self.assertEqual(move.call_args.args, (2, 1, 0xCAFE))

    def test_deposit_limits_and_status_follow_configuration(self):
        """Deposit at either threshold and report the limit still exceeded."""
        from packages.crafting import materials

        self.items[1] = 0x0F9F
        client = self.stealth_mock
        client.MaxWeight.return_value = 100
        client.Weight.return_value = 69
        with (
            patch.multiple(materials, WEIGHT_LIMIT_RATIO=0.70, BACKPACK_ITEM_LIMIT=3),
            patch("packages.crafting.outputs.move_stack", return_value=True) as move,
        ):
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

    def test_refill_deposits_before_sizing_even_when_one_craft_fits(self):
        """Size the refill using the weight after a verified deposit."""
        self.items[1] = 0x0F9F
        self.trainer._record_crafted_outputs((0x0F9F,))
        self.stealth_mock.Weight.return_value = 59

        def deposit(*args, **kwargs):
            """Simulate the weight change after a deposit."""
            self.stealth_mock.Weight.return_value = 20
            return True

        with patch("packages.crafting.outputs.move_stack", side_effect=deposit) as move:
            self.assertEqual(self.trainer._refill_capacity(100, 1), 40)
            self.assertEqual(move.call_args.args, (1, 1, 0xCAFE))

    def test_no_output_container_keeps_available_refill_room(self):
        """Use available capacity when deposits are disabled."""
        self.trainer._output_container_id = 0
        self.items[1] = 0x0F9F
        self.trainer._record_crafted_outputs((0x0F9F,))
        self.stealth_mock.Weight.return_value = 59
        self.assertEqual(self.trainer._refill_capacity(100, 1), 1)
        self.assertFalse(self.trainer._stop_event.is_set())

    def test_late_scissors_before_switch_and_existing_pen(self):
        """Credit late scissors and a new pen, never a previously owned pen."""
        self.items[1] = 0x0FBF
        self.trainer.perform_skill()
        self.assertFalse(self.trainer._pending_outputs)
        self.items[2] = 0x0F9F
        self.trainer._effective = 55.0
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

    def test_localized_failure_and_delayed_loss(self):
        """Count partial material loss once, even after a late inventory update."""
        client = self.stealth_mock
        client.GetGumpFullLines.return_value = ["Falha na criação."]
        client.FindFullQuantity.side_effect = [10, 10, 9]
        with patch(
            "packages.client.gumps.localized_text",
            side_effect=lambda key: "Falha na criação." if key == 1044043 else "",
        ):
            self.trainer.perform_skill()
        self.trainer._on_skill_cap()
        stats = self.trainer._craft_stats.fields()
        self.assertEqual(stats["craft_failures"], 1)
        self.assertEqual(stats["craft_unconfirmed"], 0)
        self.assertEqual(stats["materials_consumed"], {"0x1bf2": 1})

    def test_failure_is_read_from_new_journal_lines(self):
        """Recognize a craft failure reported outside the crafting gump."""
        with patch(
            "packages.client.journal.lines_since",
            return_value=(
                "You failed to create the item, but no materials were lost.",
            ),
        ):
            self.trainer.perform_skill()
        stats = self.trainer._craft_stats.fields()
        self.assertEqual(stats["craft_failures"], 1)
        self.assertEqual(stats["craft_unconfirmed"], 0)

    def test_missing_feedback_then_explicit_success(self):
        """A later success cannot also confirm a silent attempt at the same item."""
        self.trainer.perform_skill()
        self.stealth_mock.GetGumpFullLines.return_value = ["You create the item."]
        self.stealth_mock.GetQuantity.return_value = 2
        with patch("packages.crafting.outputs.find_ids", side_effect=[[], [1], [1]]):
            self.items[1] = 0x0F9F
            self.trainer.perform_skill()
        stats = self.trainer._craft_stats.fields()
        self.assertEqual(stats["craft_successes"], 1)
        self.assertEqual(stats["craft_unconfirmed"], 1)

    def _add_pen(self, _index):
        self.items[3] = 0x0FBF
        return ""

    def test_last_scissors_arrive_during_first_pen_craft(self):
        """The first post-switch scan can still see the previous product."""
        self.trainer.perform_skill()
        self.trainer._effective = 55.0

        def finish_both(index):
            """Deliver updates for both recipes together."""
            self.items[2] = 0x0F9F
            return self._add_pen(index)

        with patch.object(
            self.trainer._gump, "craft_gump_text", side_effect=finish_both
        ):
            self.trainer.perform_skill()
        self.assertEqual(self.trainer._pending_outputs, {2: 1, 3: 1})
        self.assertEqual(self.trainer._craft_stats.successes, 2)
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
