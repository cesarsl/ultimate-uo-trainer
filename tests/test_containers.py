"""Shared supply and storage rules for every crafting skill."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_events

BACKPACK = 0xAAAA
SOURCE = 0xCAFE
OUTPUT = 0xBEEF


class ContainerRuleTests(TrainerTestCase):
    """Check fetching from the source and storing into the output container."""

    def setUp(self):
        """Prepare an Imbuing trainer whose waits return immediately."""
        super().setUp()
        from packages.crafting import Imbuing

        self.emit, self.elements = _make_mock_events()
        self.trainer = self._trainer(Imbuing)
        self.stealth_mock.UseObject.reset_mock()

    def _trainer(self, skill):
        trainer = skill(self.emit)
        trainer._stop_event.wait = MagicMock(return_value=False)
        trainer._can_act = MagicMock(return_value=True)
        trainer._can_finalize_action = MagicMock(return_value=True)
        trainer._resource_container_id = SOURCE
        return trainer

    def _moves(self, result=True):
        patcher = patch("packages.client.inventory.move_stack", return_value=result)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _backpack_holds(self, *serials):
        patcher = patch("packages.client.inventory.find_ids", return_value=serials)
        self.addCleanup(patcher.stop)
        patcher.start()

    def _status(self):
        return self.elements["status_bar"].Update.call_args.args[0]

    def test_tool_search_opens_an_unread_source(self):
        """Open the source when its contents have not reached the client."""
        from packages.crafting import Inscription

        trainer = self._trainer(Inscription)
        move = self._moves()
        with patch("packages.client.inventory.equipped", return_value=0), \
                patch("packages.client.inventory.find_first", side_effect=[0, 0, 0, 7]):
            self.assertEqual(trainer._find_tool(), 7)
        self.stealth_mock.UseObject.assert_called_once_with(SOURCE)
        self.assertEqual(move.call_args.args, (7, 1, BACKPACK))

    def test_backpack_items_need_no_source(self):
        """Prefer an item at hand and leave the source alone."""
        move = self._moves()
        self.assertEqual(self.trainer._fetch_item(lambda _: 7, "dagger"), 7)
        move.assert_not_called()

    def test_fetch_respects_backpack_limits(self):
        """Leave the item in the source when the backpack is full or heavy."""
        for count, weight in ((100, 0), (1, 80)):
            with self.subTest(count=count, weight=weight):
                self.trainer._stop_event.clear()
                move = self._moves()
                with patch.object(
                            self.trainer, "_backpack_item_count", return_value=count
                        ), \
                        patch(
                            "packages.client.character.weight", return_value=weight
                        ), \
                        patch("packages.client.character.max_weight", return_value=100):
                    self.assertEqual(
                        self.trainer._fetch_item(
                            lambda box: 7 if box == SOURCE else 0, "dagger"
                        ),
                        0,
                    )
                move.assert_not_called()
                self.assertIn("clear backpack space", self._status())

    def test_fetch_deposits_products_to_make_room(self):
        """Deposit tracked products before giving up on a full backpack."""
        self.trainer._output_container_id = OUTPUT
        self.trainer._pending_outputs = {9: 1}
        with patch.object(
                    self.trainer, "_backpack_item_count", side_effect=[100, 50]
                ), \
                patch.object(
                    self.trainer, "_deposit_if_needed", return_value=True
                ) as deposit:
            self.assertTrue(self.trainer._has_fetch_room("dagger"))
        deposit.assert_called_once_with(force=True)

    def test_storage_tracks_the_backpack_for_trash_barrels(self):
        """Verify by graphic, since a trash barrel deletes what it receives."""
        move = self._moves()
        self._backpack_holds(7)
        self.assertTrue(self.trainer._store_item(7, OUTPUT, "dagger"))
        self.assertEqual(move.call_args.kwargs["graphic"], 0x13B9)

    def test_storage_reports_an_unavailable_container(self):
        """Stop without moving when the destination cannot be used."""
        move = self._moves()
        self._backpack_holds(7)
        with patch("packages.crafting.outputs.IsContainer", return_value=False):
            self.assertFalse(self.trainer._store_item(7, OUTPUT, "dagger"))
        move.assert_not_called()
        self.assertIn("unavailable", self._status())

    def test_cap_stores_the_current_imbuing_item(self):
        """Put away a partly used item once the skill reaches its cap."""
        move = self._moves()
        self._backpack_holds(7)
        self.trainer._item_started = True
        self.trainer._current_item = 7
        self.trainer._output_container_id = OUTPUT
        self.trainer._on_skill_cap()
        self.assertEqual(move.call_args.args, (7, 1, OUTPUT))
        self.assertEqual(self.trainer._current_item, 0)

    def test_cap_keeps_the_storage_failure_message(self):
        """Keep the storage problem visible when the cap deposit fails."""
        self._moves(result=False)
        self._backpack_holds(7)
        self.trainer._item_started = True
        self.trainer._current_item = 7
        self.trainer._output_container_id = OUTPUT
        self.trainer._last_output_types = (0x13B9,)
        self.trainer._on_skill_cap()
        self.assertIn("could not confirm storage", self._status())

    def test_storage_never_repeats_a_move(self):
        """Send one move per item, and none at all after Stop."""
        move = self._moves(result=False)
        self._backpack_holds(7)
        self.assertFalse(self.trainer._store_item(7, OUTPUT, "dagger"))
        self.assertFalse(
            self.trainer._store_item(7, OUTPUT, "dagger", allow_after_stop=True)
        )
        self.assertFalse(self.trainer._store_item(8, OUTPUT, "dagger"))
        move.assert_called_once()

    def test_stop_before_retiring_keeps_the_finished_item(self):
        """Leave a finished item selected so the session end can store it."""
        move = self._moves()
        self._backpack_holds(7)
        self.trainer._item_started = True
        self.trainer._current_item = 7
        self.trainer._output_container_id = OUTPUT
        self.trainer._stop_event.set()
        with patch.object(
                    self.trainer, "_calibrate_open_confirmation", return_value=False
                ), \
                patch.object(self.trainer, "_confirmed_successes", return_value=20):
            self.trainer.perform_skill()
        move.assert_not_called()
        self.assertEqual(self.trainer._current_item, 7)

    def test_manual_stop_stores_the_current_imbuing_item(self):
        """Store the item after Stop, but only for the original character."""
        for same_character in (True, False):
            with self.subTest(same_character=same_character):
                move = self._moves()
                self._backpack_holds(7)
                self.trainer._item_started = True
                self.trainer._current_item = 7
                self.trainer._can_finalize_action.return_value = same_character
                self.trainer._stop_event.set()
                self.trainer._stop_reason = "manual"
                with patch.object(self.trainer, "_wait_for_cleanup", return_value=True):
                    self.trainer._finish_session()
                self.assertEqual(move.called, same_character)
                if same_character:
                    self.assertEqual(move.call_args.args, (7, 1, SOURCE))
                    self.assertTrue(move.call_args.kwargs["allow_after_stop"])

    def test_stop_then_close_skips_imbuing_store(self):
        """Closing after Stop skips waiting for and storing the current item."""
        move = self._moves()
        self._backpack_holds(7)
        self.trainer._item_started = True
        self.trainer._current_item = 7
        self.trainer.terminate()
        self.trainer.terminate("window_closed")
        self.trainer._finish_session()
        move.assert_not_called()
        self.assertEqual(self.trainer._current_item, 7)

    def test_stop_leaves_an_item_the_trainer_did_not_select(self):
        """Never move an item the player imbued by hand."""
        move = self._moves()
        self.trainer._item_started = True
        self.trainer._stop_reason = "manual"
        self.trainer._finish_session()
        move.assert_not_called()

    def test_decoding_asks_for_an_output_before_depositing(self):
        """Name the missing output instead of calling it invalid."""
        from packages.crafting import Cartography

        trainer = self._trainer(Cartography)
        trainer._last_output_types = (0x14EC,)
        trainer._pending_outputs = {9: 1}
        trainer._decode_treasure_map()
        self.assertIn("select an output container", self._status())

    def test_manual_stop_stores_a_map_decoded_late(self):
        """Store a map that finished decoding, but leave a fresh one."""
        from packages.crafting import Cartography

        for state in ("decoded", "fresh"):
            with self.subTest(state=state):
                trainer = self._trainer(Cartography)
                move = self._moves()
                self._backpack_holds(7)
                trainer._output_container_id = OUTPUT
                trainer._decoding_map = 7
                trainer._craft_stats.begin("Decode Treasure Map", {})
                trainer._stop_event.set()
                trainer._stop_reason = "manual"
                with patch.object(
                    trainer, "_wait_for_cleanup", return_value=True
                ) as pause, \
                        patch(
                            "packages.crafting.trainer.level_four_map_state",
                            return_value=state,
                        ):
                    trainer._finish_session()
                pause.assert_called_once_with(1.0)
                self.assertEqual(move.called, state == "decoded")
                self.assertEqual(trainer._decoding_map, 0)
