"""Tests for controller."""

import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from gui.settings import Settings
from tests.trainer_support import TrainerTestCase, _make_mock_window


class ControllerTests(TrainerTestCase):
    """Exercise controller behavior."""

    def setUp(self):
        """Use isolated preferences for the entire test, including callbacks."""
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings(Path(folder.name) / "state.json")

    def test_crafting_setup_uses_live_limits(self):
        """Display refill and deposit thresholds independently of the batch size."""
        import uuot

        from packages.crafting import materials

        window, elements = _make_mock_window()
        app = uuot.UltimateUOTrainer(window, self.settings)
        with patch.multiple(
            materials,
            RESOURCE_REFILL_TARGET_RATIO=0.51,
            REFILL_LIMIT_RATIO=0.62,
            WEIGHT_LIMIT_RATIO=0.73,
            BACKPACK_ITEM_LIMIT=84,
            RESOURCE_REFILL_LIMIT=95,
        ):
            app._on_skill_selected("Tinkering")
        details = elements["requirements_text"].Update.call_args.kwargs["details"]
        for expected in ("51%", "62%", "73%", "84 backpack items"):
            self.assertIn(expected, details)
        self.assertNotIn("95", details)

    def test_controller_lifecycle_and_selection(self):
        """Test controller lifecycle and selection."""
        import uuot

        mock_window, elements = _make_mock_window()
        mock_window.get_skill_choice.return_value = "Hiding"

        app = uuot.UltimateUOTrainer(mock_window, self.settings)
        app._on_skill_selected("Hiding")
        self.assertTrue(self.settings.path.is_file())
        mock_window2, elements2 = _make_mock_window()
        uuot.UltimateUOTrainer(mock_window2, self.settings)
        elements2["skill_combo"].Update.assert_any_call("Hiding")

        elements["status_bar"].Update.assert_called_with("Ready")
        elements["char_name"].Update.assert_called_with("TestChar")

        # Selecting a valid skill populates info and enables toggle
        app._on_skill_selected("Hiding")
        elements["skill_real"].Update.assert_called_with("50.0")
        elements["skill_cap"].Update.assert_called_with("100.0")
        elements["skill_progress"].Update.assert_called_with(50.0)
        elements["toggle"].Update.assert_called_with(disabled=False)
        elements["pick_target"].Update.assert_called_with(
            visible=False, disabled=True, text="Pick Target"
        )

        # The plan follows bonuses even before the session starts.
        self.stealth_mock.GetSkillCurrentValue.return_value = 56.0
        app._on_skill_selected("Carpentry")
        setup = elements["requirements_text"].Update.call_args
        self.assertEqual(
            setup.kwargs["rows"],
            [
                ("Bring", "Saw or plane, and boards (or logs with an axe)"),
                (
                    "Note",
                    "Pentagram at 103.9 also needs 75 effective Magery and iron ingots",
                ),
            ],
        )
        self.assertEqual(
            setup.args[0],
            "Bring: Saw or plane, and boards (or logs with an axe)\n"
            "Note: Pentagram at 103.9 also needs 75 effective Magery and iron ingots",
        )
        self.assertIn("Recipes are selected automatically.", setup.kwargs["details"])
        self.assertIn('"straw chair" appears as "chair"', setup.kwargs["details"])
        elements["training_plan"].Update.assert_any_call(
            rows=[
                (25.0, "Barrel Staves"),
                (36.0, "Foot Stool"),
                (46.0, "straw chair"),
                (56.0, "Medium Crate"),
                (67.1, "Vesper-style chair"),
                (72.3, "Large Crate"),
                (95.0, "Bokuto"),
                (103.9, "Gnarled Staff"),
                (125.0, "pentagram"),
            ],
            skill_value=56.0,
            minimum_skill=0.0,
        )
        app._on_skill_selected("Imbuing")
        imbuing_details = elements["requirements_text"].Update.call_args.kwargs[
            "details"
        ]
        self.assertNotIn("Recipes are selected automatically.", imbuing_details)
        self.assertIn("Hit Dispel", imbuing_details)
        app._on_skill_selected("Hiding")
        self.assertEqual(
            elements["requirements_text"].Update.call_args.kwargs["details"], ""
        )
        app._on_skill_selected("Magery")
        self.assertIn(
            "Air Elemental",
            elements["requirements_text"].Update.call_args.kwargs["details"],
        )
        elements["training_plan"].Update.assert_any_call(
            rows=[
                (10.0, "Reactive Armor"),
                (45.0, "Bless"),
                (60.0, "Greater Heal"),
                (75.0, "Magic Reflection"),
                (85.0, "Invisibility"),
                (100.0, "Mass Dispel"),
                (120.0, "Air Elemental"),
            ],
            skill_value=56.0,
            minimum_skill=0.0,
        )

        # Selecting a targeted skill shows Pick Target
        app._on_skill_selected("Anatomy")
        elements["pick_target"].Update.assert_called_with(
            visible=True, disabled=False, text="Pick Target"
        )

        # Selecting "Choose a skill..." resets fields and disables toggle
        app._on_skill_selected("Choose a skill...")
        elements["skill_current"].Update.assert_called_with("-")
        elements["skill_gain_rate"].Update.assert_called_with("—")
        elements["toggle"].Update.assert_called_with(disabled=True)

        # Toggle starts and stops the trainer thread
        app._on_toggle()
        self.assertIsNotNone(app._thread)
        elements["skill_combo"].Update.assert_called_with(disabled=True)
        elements["toggle"].Update.assert_called_with(running=True)

        stopping_thread = app._thread
        app._on_toggle()
        self.assertIs(app._thread, stopping_thread)
        stopping_thread.join(timeout=1.0)
        self.assertFalse(stopping_thread.is_alive())
        elements["skill_combo"].Update.assert_called_with(disabled=False)
        elements["toggle"].Update.assert_called_with(running=False)

        # Closing signals an active thread without discarding its reference.
        app._on_toggle()
        closing_thread = app._thread
        self.assertIsNotNone(closing_thread)
        app._on_close()
        self.assertIs(app._thread, closing_thread)
        closing_thread.join(timeout=1.0)
        self.assertFalse(closing_thread.is_alive())

    def test_invalid_saved_skill_is_ignored(self):
        """Corrupt or obsolete preferences must not prevent launching."""
        import uuot

        for data in ("{", "null", "[]", '{"last_skill":"Unknown"}'):
            with self.subTest(data=data):
                self.settings.path.write_text(data, encoding="utf-8")
                window, elements = _make_mock_window()
                uuot.UltimateUOTrainer(window, self.settings)
                elements["skill_real"].Update.assert_not_called()
                self.assertEqual(self.settings.path.read_text(encoding="utf-8"), data)

    def test_nested_backpack_container_keeps_previous_selection(self):
        """Reject a nested bag without replacing a previously selected bank."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        app = uuot.UltimateUOTrainer(window, self.settings)
        self.stealth_mock.ObjAtLayer.return_value = 0xBEEF
        app.selection.use_bank(app.selection.resources)
        with patch(
            "gui.selection.GetParent", side_effect={0xCAFE: 0x1234, 0x1234: 0xAAAA}.get
        ):
            app.selection.pick(app.selection.resources)
            app.selection.worker.join(timeout=1.0)
        self.assertEqual(app.selection.resources.serial, 0xBEEF)
        elements["status_bar"].Update.assert_called_with(
            "Choose a container outside your backpack."
        )
        elements["toggle"].Update.assert_called_with(disabled=False)

    def test_crafting_output_container_selection(self):
        """Allow a crafting trainer to select an external output container."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"

        app = uuot.UltimateUOTrainer(window, self.settings)

        app._on_skill_selected("Carpentry")
        elements["pick_target"].Update.assert_called_with(
            visible=False,
            disabled=True,
            text="Pick Target",
        )
        elements["resource_container"].Update.assert_called_with(
            visible=True,
            disabled=False,
            text="Pick Resources",
        )
        elements["bank_resources"].Update.assert_called_with(
            visible=True, disabled=False
        )
        elements["output_container"].Update.assert_called_with(
            visible=True,
            disabled=False,
            text="Pick Output",
        )
        elements["bank_output"].Update.assert_called_with(visible=True, disabled=False)
        self.stealth_mock.ClientTargetResponse.side_effect = [
            {"ID": 0xCAFE},
            {"ID": 0xBEEF},
        ]
        window.bind_resource_container.call_args.args[0]()
        app.selection.worker.join(timeout=1.0)
        window.bind_output_container.call_args.args[0]()
        app.selection.worker.join(timeout=1.0)
        self.assertFalse(app.selection.pending)
        self.assertEqual(app.selection.resources.serial, 0xCAFE)
        self.assertEqual(app.selection.output.serial, 0xBEEF)
        elements["pick_target"].Update.assert_any_call(
            visible=False,
            disabled=True,
            text="Pick Target",
        )
        elements["resource_container"].Update.assert_any_call(
            text="Resources: Wandering Healer"
        )
        elements["output_container"].Update.assert_any_call(
            text="Output: Wandering Healer"
        )
        elements["status_bar"].Update.assert_any_call(
            "Output container set: Wandering Healer (0xBEEF)"
        )

        from packages.crafting import Carpentry

        old_trainer = Carpentry(window)
        old_trainer._pending_outputs = {0xA001: 5}
        app._thread = old_trainer
        with patch.object(Carpentry, "start") as start_trainer:
            app._on_start()
        self.assertEqual(app._thread._pending_outputs, {})
        self.assertEqual(old_trainer._pending_outputs, {0xA001: 5})
        self.assertEqual(app._thread._resource_container_id, 0xCAFE)
        self.assertEqual(app._thread._output_container_id, 0xBEEF)
        start_trainer.assert_called_once()

    def test_crafting_can_select_bank_box_from_bank_layer(self):
        """Select the open bank box without targeting its gump."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        self.stealth_mock.ObjAtLayer.return_value = 0xBEEF
        self.stealth_mock.GetName.return_value = "Bank Box"
        app = uuot.UltimateUOTrainer(window, self.settings)

        app._on_skill_selected("Carpentry")
        window.bind_bank_resources.call_args.args[0]()
        window.bind_bank_output.call_args.args[0]()

        self.stealth_mock.ObjAtLayer.assert_called_with(29)
        self.assertEqual(app.selection.resources.serial, 0xBEEF)
        self.assertEqual(app.selection.resources.name, "Bank Box")
        self.assertEqual(app.selection.output.serial, 0xBEEF)
        self.assertEqual(app.selection.output.name, "Bank Box")
        elements["resource_container"].Update.assert_any_call(
            text="Resources: Bank Box"
        )
        elements["output_container"].Update.assert_any_call(text="Output: Bank Box")
        elements["status_bar"].Update.assert_any_call(
            "Resources container set: Bank Box (0xBEEF)"
        )
        elements["status_bar"].Update.assert_any_call(
            "Output container set: Bank Box (0xBEEF)"
        )

    def test_container_preferences_follow_character_and_shard(self):
        """Restore both roles across skills and forget only the cleared role."""
        import uuot

        def launch():
            """Reopen the controller with the same on-disk preferences."""
            window, _ = _make_mock_window()
            window.get_skill_choice.return_value = "Carpentry"
            return uuot.UltimateUOTrainer(window, Settings(self.settings.path))

        app = launch()
        app._on_skill_selected("Carpentry")
        app.selection.pick(app.selection.resources)
        app.selection.worker.join(timeout=1)
        app.selection.use_bank(app.selection.output)
        app._on_skill_selected("Bowcraft/Fletching")
        self.stealth_mock.ObjAtLayer.return_value = 0xBEEF
        restored = launch().selection
        self.assertEqual(restored.resources.serial, 0xCAFE)
        self.assertEqual(restored.output.serial, 0xBEEF)
        with patch("packages.client.character.Self", return_value=123):
            self.assertEqual(launch().selection.resources.serial, 0)
        with patch("packages.client.character.ShardName", return_value="Other"):
            self.assertEqual(launch().selection.output.serial, 0)
        restored.clear(restored.resources)
        reopened = launch().selection
        self.assertEqual(reopened.resources.serial, 0)
        self.assertEqual(reopened.output.serial, 0xBEEF)
        self.assertEqual(self.settings.last_skill(), "Bowcraft/Fletching")

    def test_saved_containers_are_rechecked_before_start(self):
        """Reject closed banks and moved bags, then recover without reselecting."""
        import uuot

        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        app = uuot.UltimateUOTrainer(window, self.settings)
        app._on_skill_selected("Carpentry")
        app.selection.use_bank(app.selection.resources)
        app.selection.pick(app.selection.output)
        app.selection.worker.join(timeout=1)
        self.stealth_mock.ObjAtLayer.return_value = 0
        app = uuot.UltimateUOTrainer(window, self.settings)
        with patch.object(Carpentry, "start") as start:
            app._on_start()
            start.assert_not_called()
            self.assertIn(
                "Resources unavailable", elements["status_bar"].Update.call_args.args[0]
            )
            self.stealth_mock.ObjAtLayer.return_value = 0xBEEF
            with patch("gui.selection.GetParent", side_effect={0xCAFE: 0xAAAA}.get):
                app._on_start()
                start.assert_not_called()
                self.assertEqual(app.selection.output.serial, 0)
            app._on_start()
            start.assert_called_once()
            self.assertEqual(app._thread._resource_container_id, 0xBEEF)
            self.assertEqual(app._thread._output_container_id, 0xCAFE)

    def test_pending_target_blocks_start_and_is_ignored_on_close(self):
        """A pending target blocks Start; a response after Close is ignored."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Anatomy"
        target_requested = threading.Event()
        finish_target_request = threading.Event()

        def wait_for_target(_timeout):
            """Hold the simulated target response until released."""
            target_requested.set()
            finish_target_request.wait(timeout=1.0)
            return True

        app = uuot.UltimateUOTrainer(window, self.settings)
        self.stealth_mock.WaitForClientTargetResponse.side_effect = wait_for_target
        window.bind_pick_target.call_args.args[0]()
        try:
            self.assertTrue(target_requested.wait(timeout=1.0))
            app._on_start()
            self.assertIsNone(app._thread)
            elements["status_bar"].Update.assert_any_call(
                "Finish target selection before starting a trainer."
            )
            app._on_close()
        finally:
            finish_target_request.set()
            app.selection.worker.join(timeout=1.0)

        self.assertFalse(app.selection.pending)
        self.assertEqual(app.selection.target_id, 0)

    def test_target_selection_locks_and_restores_controls(self):
        """Lock in a target, then clear it on skill change."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Anatomy"
        app = uuot.UltimateUOTrainer(window, self.settings)
        window.bind_pick_target.call_args.args[0]()
        app.selection.worker.join(timeout=1.0)
        self.assertEqual(app.selection.target_id, 0xCAFE)
        for key in ("skill_combo", "toggle"):
            elements[key].Update.assert_any_call(disabled=True)
            elements[key].Update.assert_called_with(disabled=False)
        app._on_skill_selected("Hiding")
        self.assertEqual(app.selection.target_id, 0)

    def test_character_switch_clears_target_and_refreshes_stats_before_start(self):
        """Review the new character before starting without the previous target."""
        import uuot

        from packages.anatomy import Anatomy

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Anatomy"
        app = uuot.UltimateUOTrainer(window, self.settings)
        app.selection.pick()
        app.selection.worker.join(timeout=1)
        self.assertEqual(app.selection.target_id, 0xCAFE)
        with patch("packages.client.character.Self", return_value=123), patch(
            "packages.client.character.CharName", return_value="Second"
        ), patch(
            "packages.client.character.GetSkillValue", return_value=34.5
        ), patch.object(Anatomy, "start") as start:
            app._on_start()
            start.assert_not_called()
            self.assertEqual(app.selection.target_id, 0)
            elements["char_name"].Update.assert_called_with("Second")
            elements["skill_real"].Update.assert_called_with("34.5")
            elements["skill_session"].Update.assert_called_with("+0.0")
            app._on_start()
            start.assert_called_once()
            self.assertEqual(app._thread._custom_target_id, 0)

    def test_switch_during_picker_rejects_late_response(self):
        """A response from another shard cannot lock a target."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Anatomy"
        app = uuot.UltimateUOTrainer(window, self.settings)
        with patch(
            "packages.client.character.ShardName", side_effect=["TestShard", "Other"]
        ):
            app.selection.pick()
            app.selection.worker.join(timeout=1)
        self.assertFalse(app.selection.pending)
        self.assertEqual(app.selection.target_id, 0)
        elements["status_bar"].Update.assert_called_with(
            "Character changed. Select the target again."
        )

    def test_shard_switch_refreshes_containers_before_crafting(self):
        """Review the new profile even when its saved output is valid."""
        import uuot

        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        self.settings.save_container("Other:99999", "output_container", 0xBEEF)
        app = uuot.UltimateUOTrainer(window, self.settings)
        app._on_skill_selected("Carpentry")
        app.selection.use_bank(app.selection.resources)
        with patch(
            "packages.client.character.ShardName", return_value="Other"
        ), patch.object(Carpentry, "start") as start:
            app._on_start()
            start.assert_not_called()
            self.assertEqual(app.selection.resources.serial, 0)
            self.assertEqual(app.selection.output.serial, 0xBEEF)
            app._on_start()
            start.assert_called_once()
            self.assertEqual(app._thread._output_container_id, 0xBEEF)

    def test_picked_target_updates_button_and_can_be_cleared(self):
        """Show the locked target on the picker button and allow clearing it."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Anatomy"
        app = uuot.UltimateUOTrainer(window, self.settings)

        app.selection.pick()
        app.selection.worker.join(timeout=1)
        self.assertEqual(app.selection.target_id, 0xCAFE)
        elements["pick_target"].Update.assert_any_call(text="Target: Wandering Healer")

        app.selection.clear_target()
        self.assertEqual(app.selection.target_id, 0)
        elements["pick_target"].Update.assert_called_with(text="Pick Target")
        elements["status_bar"].Update.assert_called_with("Target cleared.")

        # Clearing when no target is locked does nothing.
        elements["status_bar"].Update.reset_mock()
        app.selection.clear_target()
        elements["status_bar"].Update.assert_not_called()

    def test_switch_during_picker_syncs_character_for_immediate_retry(self):
        """Syncing on a mid-picker switch lets the very next pick succeed."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Anatomy"
        app = uuot.UltimateUOTrainer(window, self.settings)

        with patch(
            "packages.client.character.ShardName",
            side_effect=["TestShard", "Other", "Other", "Other"],
        ):
            app.selection.pick()
            app.selection.worker.join(timeout=1)
            self.assertEqual(app.selection.target_id, 0)
            self.assertTrue(app.selection.character_id.startswith("Other:"))
            elements["pick_target"].Update.assert_any_call(text="Pick Target")

            app.selection.pick()
            app.selection.worker.join(timeout=1)
            self.assertEqual(app.selection.target_id, 0xCAFE)

    def test_switch_during_container_picker_syncs_character(self):
        """Syncing on a mid-container-picker switch avoids a second rejection."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        app = uuot.UltimateUOTrainer(window, self.settings)

        with patch(
            "packages.client.character.ShardName",
            side_effect=["TestShard", "Other", "Other", "Other"],
        ):
            app.selection.pick(app.selection.resources)
            app.selection.worker.join(timeout=1)
            self.assertEqual(app.selection.resources.serial, 0)
            self.assertTrue(app.selection.character_id.startswith("Other:"))
            elements["status_bar"].Update.assert_called_with(
                "Character changed. Select the container again."
            )

            app.selection.pick(app.selection.resources)
            app.selection.worker.join(timeout=1)
            self.assertEqual(app.selection.resources.serial, 0xCAFE)

    def test_spinbox_save_syncs_instead_of_overwriting_previous_character(self):
        """Editing spinboxes after a profile switch must not overwrite the old one."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Lumberjacking"
        window.get_stat_limits.return_value = {"str": "100", "dex": "50", "int": "25"}
        window.get_walk_radius.return_value = "25"
        app = uuot.UltimateUOTrainer(window, self.settings)
        first_char = app.selection.character_id
        app._save_stat_limits()
        app._save_walk_radius()
        self.assertEqual(
            self.settings.stat_limits(first_char), {"str": 100, "dex": 50, "int": 25}
        )
        self.assertEqual(self.settings.walk_radius(first_char), 25)

        window.get_stat_limits.return_value = {"str": "10", "dex": "10", "int": "10"}
        window.get_walk_radius.return_value = "5"
        with patch("packages.client.character.ShardName", return_value="Other"):
            app._save_stat_limits()
            self.assertEqual(
                self.settings.stat_limits(first_char),
                {"str": 100, "dex": 50, "int": 25},
            )
            self.assertEqual(self.settings.stat_limits(app.selection.character_id), {})
            elements["status_bar"].Update.assert_called_with(
                "Character changed. Review your stat limits."
            )

        with patch("packages.client.character.ShardName", return_value="Third"):
            app._save_walk_radius()
            self.assertEqual(self.settings.walk_radius(first_char), 25)
            self.assertEqual(self.settings.walk_radius(app.selection.character_id), 20)
            elements["status_bar"].Update.assert_called_with(
                "Character changed. Review your walk radius."
            )

    def test_connection_error_during_refresh_shows_disconnected(self):
        """A client disconnect mid-refresh degrades cleanly and clears labels."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        app = uuot.UltimateUOTrainer(window, self.settings)
        app._on_skill_selected("Carpentry")
        app.selection.pick(app.selection.output)
        app.selection.worker.join(timeout=1)
        self.assertEqual(app.selection.output.serial, 0xCAFE)

        with patch(
            "packages.client.character.shown_skill_lock_state",
            side_effect=ConnectionError,
        ):
            app._on_skill_selected("Carpentry")
        self.assertEqual(app.selection.character_id, "")
        self.assertEqual(app.selection.output.serial, 0)
        elements["char_name"].Update.assert_called_with("Disconnected")
        elements["skill_real"].Update.assert_called_with("-")
        elements["output_container"].Update.assert_called_with(
            visible=True, disabled=False, text="Pick Output"
        )

    def test_picker_rejects_old_character_even_if_tk_synced_mid_pick(self):
        """A pick started for character A cannot be saved under character B."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        app = uuot.UltimateUOTrainer(window, self.settings)
        first_char = app.selection.character_id
        started = threading.Event()
        release = threading.Event()

        def _wait_for_target(_timeout):
            started.set()
            release.wait(timeout=1.0)
            return True

        self.stealth_mock.WaitForClientTargetResponse.side_effect = _wait_for_target
        app.selection.pick(app.selection.resources)
        try:
            self.assertTrue(started.wait(timeout=1.0))
            with patch("packages.client.character.ShardName", return_value="Other"):
                # FocusOut during pending pick must not sync or save.
                app._save_stat_limits()
                self.assertEqual(app.selection.character_id, first_char)
                # Even if character_id moved to Other, the pick started for A fails.
                app.selection.sync_character("Carpentry")
                self.assertTrue(app.selection.character_id.startswith("Other:"))
                release.set()
                app.selection.worker.join(timeout=1.0)
        finally:
            release.set()
            app.selection.worker.join(timeout=1.0)

        self.assertEqual(app.selection.resources.serial, 0)
        self.assertEqual(self.settings.containers(app.selection.character_id), {})
        elements["status_bar"].Update.assert_called_with(
            "Character changed. Select the container again."
        )

    def test_savers_do_not_sync_while_training_is_running(self):
        """FocusOut from a disabled spinbox mid-session must not disrupt training."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Lumberjacking"
        app = uuot.UltimateUOTrainer(window, self.settings)
        first_char = app.selection.character_id
        app._thread = type("Alive", (), {"is_alive": lambda self: True})()

        with patch("packages.client.character.ShardName", return_value="Other"):
            app._save_stat_limits()
            app._save_walk_radius()

        self.assertEqual(app.selection.character_id, first_char)
        elements["char_name"].Update.assert_called_with("TestChar")

    def test_use_bank_handles_connection_error_cleanly(self):
        """A drop during Use Bank resets state and shows a status message."""
        import uuot

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Carpentry"
        app = uuot.UltimateUOTrainer(window, self.settings)
        app._on_skill_selected("Carpentry")

        with patch("gui.selection.ObjAtLayer", side_effect=ConnectionError):
            app.selection.use_bank(app.selection.resources)

        self.assertEqual(app.selection.character_id, "")
        elements["char_name"].Update.assert_called_with("Disconnected")
        elements["status_bar"].Update.assert_called_with(
            "Connect to a character before selecting."
        )
