"""Regression tests for production reported across recipe changes."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_events


class OutputTests(TrainerTestCase):
    """Run real crafting ticks against a simulated backpack."""

    def setUp(self):
        """Start just below the transition from Scissors to Scribe's Pen."""
        super().setUp()
        from packages.crafting import Tinkering

        emit, self.elements = _make_mock_events()
        self.trainer = Tinkering(emit)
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
        clock = patch("packages.crafting.outputs.monotonic", return_value=100.0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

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

        trainer = Tailoring(_make_mock_events()[0])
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
        with patch.multiple(
                    materials, WEIGHT_LIMIT_RATIO=0.70, BACKPACK_ITEM_LIMIT=3
                ), \
                patch(
                    "packages.crafting.outputs.move_stack", return_value=True
                ) as move:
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
                self.trainer._observed_outputs.clear()
                self.trainer._pending_outputs.clear()
                self.trainer._lower_output_scans.clear()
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
        self.assertEqual(self.trainer._pending_outputs, {1: 4})
        self.clock.return_value += 1
        self.trainer._refresh_outputs((lockpick,))
        self.assertEqual(self.trainer._pending_outputs, {1: 1})
        self.items.clear()
        self.trainer._refresh_outputs((lockpick,))
        self.assertEqual(self.trainer._pending_outputs, {1: 1})
        self.clock.return_value += 1
        self.trainer._refresh_outputs((lockpick,))
        self.assertFalse(self.trainer._pending_outputs)

    def test_back_to_back_empty_scans_never_credit_returning_stock(self):
        """One bad read behind two instant scans is not two observations."""
        graphic = 0x14FC
        self.items[1] = graphic
        self.stealth_mock.GetQuantity.return_value = 5
        self.trainer._refresh_outputs((), baseline_types=(graphic,))
        self.items.clear()
        self.trainer._refresh_outputs((graphic,))
        self.trainer._refresh_outputs((graphic,))
        self.assertEqual(self.trainer._observed_outputs, {1: (graphic, 5)})
        # Even a confirmed absence cannot make the original stack a product.
        self.clock.return_value += 1
        self.trainer._refresh_outputs((graphic,))
        self.assertEqual(self.trainer._observed_outputs, {})
        self.items[1] = graphic
        self.trainer._refresh_outputs((graphic,))
        self.assertFalse(self.trainer._pending_outputs)

    def test_full_backpack_stop_keeps_original_items(self):
        """A bad read at the weight limit cannot deposit the player's stock."""
        graphic = 0x14FC
        self.items.update({1: graphic, 2: graphic})
        self.trainer._refresh_outputs((), baseline_types=(graphic,))
        self.items.clear()

        def recover(_seconds):
            """Restore the backpack while the doubtful scan settles."""
            self.items.update({1: graphic, 2: graphic})
            self.clock.return_value += 1
            return False

        self.trainer._stop_event.wait = MagicMock(side_effect=recover)
        self.stealth_mock.MaxWeight.return_value = 100
        self.stealth_mock.Weight.return_value = 100
        with patch("packages.crafting.outputs.move_stack") as move:
            self.trainer._record_crafted_outputs((graphic,))
            self.assertTrue(self.trainer._stop_event.is_set())
            self.trainer._finish_session()
        move.assert_not_called()

    def test_transient_empty_output_scan_does_not_credit_returning_stock(self):
        """One empty scan preserves the observed quantity and pending state."""
        graphic = 0x14FC
        self.items[1] = graphic
        self.stealth_mock.GetQuantity.return_value = 5
        self.trainer._refresh_outputs((), baseline_types=(graphic,))
        self.items.clear()
        self.trainer._refresh_outputs((graphic,))
        self.items[1] = graphic
        self.trainer._refresh_outputs((graphic,))
        self.assertFalse(self.trainer._pending_outputs)
        self.assertEqual(self.trainer._craft_stats.successes, 0)

    def test_failed_refill_still_baselines_arrived_blank_maps(self):
        """Blank maps that arrived before an unconfirmed move are not products."""
        from packages.client.inventory import Stack
        from packages.crafting import Cartography

        trainer = Cartography(_make_mock_events()[0])
        trainer._resource_container_id = 0xBEEF
        trainer._last_output_types = (0x14EC,)
        self.stealth_mock.GetQuantity.return_value = 20

        def move(*_args, **_kwargs):
            """Deliver one stack, then leave the next move unconfirmed."""
            arrived = bool(self.items)
            self.items[10 + len(self.items)] = 0x14EC
            return not arrived

        with patch.object(trainer, "_source_quantities", return_value={0x14EC: 60}), \
                patch.object(
                    trainer,
                    "_resource_stacks",
                    side_effect=lambda *_a: iter((Stack(9, 0x14EC, 20),)),
                ), \
                patch("packages.crafting.resources.move_stack", side_effect=move):
            self.assertEqual(
                trainer._refill_resources((0x14EC,), ((0x14EC, 1),)), 20
            )
        self.assertTrue(trainer._stop_event.is_set())
        trainer._refresh_outputs((0x14EC,))
        self.assertFalse(trainer._pending_outputs)

    def test_cartography_refill_baseline_keeps_blank_maps_out_of_deposit(self):
        """Refilled blank maps stay baseline while crafted maps are deposited."""
        from types import SimpleNamespace

        from packages.crafting import Cartography

        trainer = Cartography(_make_mock_events()[0])
        trainer._output_container_id = 0xCAFE
        trainer._resource_container_id = 0xBEEF
        trainer._last_output_types = (0x14EC,)
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.items.clear()
        quantities = {10: 60}

        def refill_move(item_id, amount, dest, **kwargs):
            """Place the refilled blank map stack into the backpack."""
            self.items[10] = 0x14EC
            return True

        with patch.object(
                    trainer, "_source_quantities", return_value={0x14EC: 60}
                ), \
                patch.object(
                    trainer,
                    "_resource_stacks",
                    side_effect=lambda *a: iter(
                        (SimpleNamespace(serial=10, graphic=0x14EC, quantity=60),)
                    ),
                ), \
                patch.object(
                    self.stealth_mock, "GetQuantity", side_effect=quantities.__getitem__
                ), \
                patch(
                    "packages.crafting.resources.move_stack",
                    side_effect=refill_move,
                ):
            moved = trainer._refill_resources((0x14EC,), ((0x14EC, 1),))
        self.assertGreater(moved, 0)
        # Even with empty tooltips, refill re-baselining keeps blanks out of pending.
        with patch.object(
            self.stealth_mock, "GetQuantity", side_effect=quantities.__getitem__
        ):
            trainer._refresh_outputs((0x14EC,))
        self.assertFalse(trainer._pending_outputs)

        # With tooltips present, crafted maps are tracked and blank maps ignored.
        self.items[11] = 0x14EC
        quantities[11] = 1
        quantities[10] = 65
        with patch.object(
                    self.stealth_mock, "GetQuantity", side_effect=quantities.__getitem__
                ), \
                patch(
                    "packages.crafting.outputs.GetTooltipRec",
                    side_effect=lambda serial: (
                        [{"Cliloc_ID": 1025356}]
                        if serial == 10
                        else [{"Cliloc_ID": 1015230}]
                    ),
                ):
            trainer._refresh_outputs((0x14EC,))
        self.assertEqual(trainer._pending_outputs, {11: 1})
        with patch.object(
                    self.stealth_mock, "GetQuantity", side_effect=quantities.__getitem__
                ), \
                patch(
                    "packages.crafting.outputs.move_stack", return_value=True
                ) as move:
            self.assertTrue(trainer._deposit_pending_outputs())
        self.assertEqual(move.call_args.args[:2], (11, 1))

    def test_automatic_crafting_stop_deposits_pending_without_clearing_status(self):
        """Out-of-materials stop deposits tracked items while keeping its status."""
        graphic = 0x14FC
        self.items[1] = graphic
        self.stealth_mock.GetQuantity.return_value = 3
        self.trainer._record_crafted_outputs((graphic,))
        self.trainer._stop_crafting("out of ingots; check resource container")
        self.elements["status_bar"].Update.reset_mock()
        with patch("packages.crafting.outputs.move_stack", return_value=True) as move:
            self.trainer._finish_session()
        move.assert_called_once()
        self.assertEqual(move.call_args.args[:3], (1, 3, 0xCAFE))
        self.elements["status_bar"].Update.assert_not_called()

    def test_automatic_stop_skips_deposit_after_uncertain_transfer(self):
        """Never retry a deposit on automatic stop when an output is uncertain."""
        graphic = 0x14FC
        self.items[1] = graphic
        self.stealth_mock.GetQuantity.return_value = 3
        self.trainer._record_crafted_outputs((graphic,))
        self.trainer._uncertain_output_ids.add(1)
        self.trainer._stop_crafting("could not confirm deposit of crafted item 0x1")
        with patch("packages.crafting.outputs.move_stack", return_value=True) as move:
            self.trainer._finish_session()
        move.assert_not_called()

    def test_stop_then_close_skips_final_craft_deposit(self):
        """Closing after Stop skips both final observation and deposit."""
        graphic = 0x14FC
        self.items[1] = graphic
        self.stealth_mock.GetQuantity.return_value = 2
        self.trainer._record_crafted_outputs((graphic,))
        self.trainer._submitted_at = 0
        self.trainer.terminate()
        self.trainer.terminate("window_closed")
        with patch.object(self.trainer, "_observe_final_craft") as observe, patch(
            "packages.crafting.outputs.move_stack", return_value=True
        ) as move:
            self.trainer._finish_session()
        observe.assert_not_called()
        move.assert_not_called()

    def test_close_during_cleanup_wait_aborts_deposit(self):
        """Closing while waiting for the last craft cancels the wait and deposit."""
        graphic = 0x14FC
        self.items[1] = graphic
        self.stealth_mock.GetQuantity.return_value = 2
        self.trainer._record_crafted_outputs((graphic,))
        self.trainer._submitted_at = 100.0
        self.trainer.terminate()

        def close_during_wait(_timeout):
            """Close the trainer while cleanup is waiting for the last craft."""
            self.trainer.terminate("window_closed")
            return True

        self.trainer._close_event.wait = close_during_wait
        with patch(
            "packages.crafting.trainer.monotonic", return_value=100.0
        ), patch.object(self.trainer, "_observe_final_craft") as observe, patch(
            "packages.crafting.outputs.move_stack", return_value=True
        ) as move:
            self.trainer._finish_session()
        observe.assert_not_called()
        move.assert_not_called()

    def test_close_between_deposits_stops_remaining_transfers(self):
        """Closing during Stop cleanup prevents further item transfers."""
        graphic = 0x14FC
        self.items[1] = graphic
        self.items[2] = graphic
        self.stealth_mock.GetQuantity.return_value = 1
        self.trainer._record_crafted_outputs((graphic,))
        self.trainer.terminate()

        def close_after_first(*_args, **_kwargs):
            """Close the trainer as soon as the first item moves."""
            self.trainer.terminate("window_closed")
            return True

        with patch(
            "packages.crafting.outputs.move_stack", side_effect=close_after_first
        ) as move:
            self.trainer._finish_session()
        move.assert_called_once()
        self.assertEqual(list(self.trainer._pending_outputs), [2])
