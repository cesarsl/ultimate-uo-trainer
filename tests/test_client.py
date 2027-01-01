"""Regression tests for the shared Stealth search buffer and stack handling."""

from threading import Event
from unittest.mock import patch

from tests.trainer_support import TrainerTestCase, _make_mock_window


class InventoryTests(TrainerTestCase):
    """Exercise the client boundary with stale, duplicate and replaced serials."""

    def test_stack_scan_survives_an_intervening_search(self):
        """Use the original serial snapshot even if the next search is for mobiles."""
        from packages.client import inventory, targeting

        client = self.stealth_mock
        client.GetFindedList.side_effect = [[0, 1, 1, 2, 3, 4], [7, 8]]
        client.GetType.side_effect = {1: 0x1BDD, 3: 0x1BF2, 4: 0x1BE0}.__getitem__
        client.GetQuantity.side_effect = {1: 5, 4: 12}.__getitem__
        stacks = inventory.stacks(0xCAFE, iter((0x1BDD, 0x1BE0)))
        self.assertEqual(next(stacks).quantity, 5)
        self.assertEqual(targeting.mobile_ids(1), (7, 8))
        self.assertEqual(list(stacks), [inventory.Stack(4, 0x1BE0, 12)])

    def test_tool_search_skips_retired_serials(self):
        """A retired first tool must not hide another tool in the same bag."""
        from packages.client.inventory import find_first

        self.stealth_mock.FindTypesArrayEx.return_value = 10
        self.stealth_mock.GetFindedList.return_value = [10, 11, 12]
        self.assertEqual(find_first((0x1034,), exclude={10, 11}), 12)

    def test_zero_quantity_does_not_move_an_entire_stack(self):
        """Never pass an empty request to Stealth as a whole-stack transfer."""
        from packages.client.inventory import move_stack

        self.assertFalse(move_stack(1, 0, 2, stop_event=Event()))
        self.stealth_mock.MoveItem.assert_not_called()

    def test_stop_during_character_check_prevents_lift(self):
        """A Stop received during the final client query cancels the move."""
        from packages.client.inventory import move_stack

        stop = Event()

        def check_character():
            """Simulate a valid character and a concurrent Stop click."""
            stop.set()
            return True

        self.assertFalse(
            move_stack(1, 1, 0xCAFE, stop_event=stop, can_act=check_character)
        )
        self.stealth_mock.MoveItem.assert_not_called()

    def test_unconfirmed_refill_stops_without_retrying(self):
        """An accepted but partial transfer must not count as a full batch."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        client = self.stealth_mock
        client.GetFindedList.return_value = [0xA001]
        client.GetType.return_value = 0x1BD7
        client.GetQuantity.return_value = 9
        client.FindFullQuantity.side_effect = lambda: 4 if client.MoveItem.called else 0
        with patch.object(trainer._stop_event, "wait", return_value=False):
            self.assertEqual(trainer._refill_resources((0x1BD7,)), 0)
        client.MoveItem.assert_called_once_with(0xA001, 9, 0xAAAA, 0, 0, 0)
        self.assertTrue(trainer._stop_event.is_set())
        self.assertIn(
            "confirm receipt", elements["status_bar"].Update.call_args.args[0]
        )

    def test_buckler_deposit_with_simultaneous_craft(self):
        """A flat count is safe only if the deposited Buckler was replaced."""
        from packages.client.inventory import move_stack

        client = self.stealth_mock
        client.FindFullQuantity.side_effect = lambda: 2
        stop = Event()
        for remaining, success in (([2, 3], True), ([1, 3], False), ([1, 2], False)):
            with self.subTest(remaining=remaining):
                client.MoveItem.reset_mock()
                client.GetFindedList.side_effect = [[1, 2]] + [remaining] * 7
                with patch.object(stop, "wait", return_value=False):
                    result = move_stack(1, 1, 0xCAFE, graphic=0x1B73, stop_event=stop)
                self.assertEqual(result, success)
                client.MoveItem.assert_called_once()

    def test_last_output_can_disappear_into_trash(self):
        """A missing graphic after depositing the last unit means zero remaining."""
        from packages.client.inventory import move_stack

        self.stealth_mock.FindTypeEx.side_effect = [0xA001, 0]
        self.stealth_mock.FindFullQuantity.side_effect = [1]
        stop = Event()
        with patch.object(stop, "wait", return_value=False):
            self.assertTrue(
                move_stack(0xA001, 1, 0xCAFE, graphic=0x0B5E, stop_event=stop)
            )


class ClientTests(TrainerTestCase):
    """Exercise shared character readings and dialog handling."""

    def test_identity_is_empty_when_stealth_disconnects_mid_read(self):
        """Every call used to read a character can lose its connection."""
        from packages.client import character

        for method in ("Connected", "Self", "ShardName"):
            with self.subTest(method=method), patch.object(
                character, method, side_effect=ConnectionError("Client not connected")
            ):
                self.assertEqual(character.identity(), "")

    def test_connection_loss_ends_session_and_resets_controls(self):
        """Handle a lost connection both during polling and during an action."""
        from packages.anatomy import Anatomy

        for method in (
            "packages.client.character.Connected",
            "packages.base.targeted.UseSkill",
        ):
            with self.subTest(method=method):
                window, elements = _make_mock_window()
                trainer = Anatomy(window)
                trainer._custom_target_id = 0xCAFE
                with patch(
                    method, side_effect=ConnectionError("Client not connected")
                ) as failed, patch(
                    "packages.base.trainer.logger.exception"
                ) as unexpected:
                    trainer.run()
                    failed.assert_called_once()
                    unexpected.assert_not_called()
                self.assertTrue(trainer._stop_event.is_set())
                message = elements["status_bar"].Update.call_args.args[0]
                self.assertTrue(message.startswith("Disconnected ("))
                elements["toggle"].Update.assert_called_with(running=False)
                self.stealth_mock.TargetToObject.assert_not_called()

    def test_progress_uses_real_skill_and_handles_missing_cap(self):
        """Temporary bonuses must not advance the training progress bar."""
        from packages.client.character import skill_stats

        self.stealth_mock.GetSkillCurrentValue.return_value = 80
        self.assertEqual(skill_stats("Carpentry").progress, 50)
        self.stealth_mock.GetSkillCap.return_value = 0
        self.assertEqual(skill_stats("Carpentry").progress, 0)

    def test_tracking_cancelled_during_wait(self):
        """Stopping while the dialog opens must suppress the button click."""
        from packages.tracking import Tracking

        window, _ = _make_mock_window()
        trainer = Tracking(window)
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1]
        with patch.object(
            self.stealth_mock.UseSkill, "side_effect", lambda _: trainer.terminate()
        ):
            trainer.perform_skill()
        self.stealth_mock.NumGumpButton.assert_not_called()

    def test_dialog_retains_text_when_full_lines_fail(self):
        """One unavailable text API must not hide a resource shortage."""
        from packages.crafting.gumps import CraftGump

        self.stealth_mock.GetGumpTextLines.return_value = [
            "You do not have sufficient wood to make that."
        ]
        dialog = CraftGump()
        with patch("packages.client.gumps.GetGumpFullLines", side_effect=OSError):
            self.assertTrue(dialog.has_resource_shortage(dialog.craft_gump_text(0)))

    def test_bundled_game_text_covers_the_listed_ids(self):
        """Keep the trimmed Cliloc file in step with the IDs that read it."""
        from assets.metadata import cliloc

        listed = (
            *cliloc.BOOLEANS,
            *cliloc.HANDLING,
            *cliloc.MATERIALS,
            *cliloc.NAMES,
            *cliloc.SKILLS_REQ,
            *cliloc.SLAYERS,
        )
        self.assertEqual([i for i in listed if str(i) not in cliloc.CLILOC], [])
        names = {entry["name"] for entry in cliloc.CLILOC.values()}
        for name in ("physical resist", "fire damage", "luck", "durability"):
            self.assertIn(name, names)

    def test_struct_records_work_like_dicts_for_tooltips_and_buffs(self):
        """Handle py_astealth ClilocRec and BuffBarInfo attribute objects."""
        from types import SimpleNamespace

        from packages.client import character, inventory
        from packages.items import Item

        self.stealth_mock.GetType.return_value = 0x0F43
        self.stealth_mock.GetTooltipRec.return_value = [
            SimpleNamespace(Cliloc_ID=1072789, Params=["4"]),
            SimpleNamespace(Cliloc_ID=1061172, Params=[]),
        ]
        self.assertEqual(inventory.tooltip_ids(0x1), frozenset({1072789, 1061172}))
        self.assertEqual(inventory.weight(0x1), 4.0)
        self.assertEqual(Item(0x1).weight, 4)

        self.stealth_mock.GetBuffBarInfo.return_value = [
            SimpleNamespace(Attribute_ID=0x3F5, ClilocID1=1075657)
        ]
        self.assertTrue(character.meditating())

    def test_item_param_parser_anchors_durations_and_protects_reserved_attrs(self):
        """Strings like '10strength' stay strings and internal attrs stay intact."""
        from packages.items import Item

        self.stealth_mock.GetType.return_value = 0x0F52
        self.stealth_mock.GetTooltipRec.return_value = [
            {"Cliloc_ID": 1061167, "Params": ["1.5s"]},
            {"Cliloc_ID": 1062613, "Params": ["10strength"]},
        ]
        item = Item(0x42)
        self.assertEqual(item.weapon_speed, 1.5)
        self.assertEqual(item.engraving, "10strength")
        self.assertEqual(item.obj_id, 0x42)
        item._set_prop("obj_id", 0)
        self.assertEqual(item.obj_id, 0x42)
