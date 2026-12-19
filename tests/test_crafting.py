"""Tests for crafting."""

import json
import unittest
from unittest.mock import MagicMock, patch

from tests.trainer_support import ROOT_DIR, TrainerTestCase, _make_mock_window


class CraftingTests(TrainerTestCase):
    """Exercise crafting behavior."""

    def test_exported_plans_match_runtime_catalog(self):
        """Detect plans lost when moving or reformatting trainer declarations."""
        from servuo_trainer_export import _trainer_crafting_plans

        metadata = ROOT_DIR / "assets/metadata"
        catalog = json.loads(
            (metadata / "servuo_trainer_catalog.json").read_text(encoding="utf-8")
        )
        plans = _trainer_crafting_plans(ROOT_DIR, catalog["crafting"])
        self.assertEqual(plans, catalog["crafting_trainers"])

    def test_crafting_trainers(self):
        """Test crafting trainers."""
        from packages.crafting import (
            Alchemy,
            Blacksmithy,
            BowcraftFletching,
            Carpentry,
            Cartography,
            Cooking,
            Imbuing,
            Inscription,
            Tailoring,
            Tinkering,
        )

        window, elements = _make_mock_window()
        self.assertIn(0x1032, Carpentry._TOOL_TYPES)
        self.assertIn(0x102C, Carpentry._TOOL_TYPES)
        self.assertIn(0x1EB1, Carpentry._OUTPUT_TYPES)
        self.assertNotIn(0x1B7A, Carpentry._OUTPUT_TYPES)

        self.stealth_mock.ObjAtLayer.return_value = 0
        for cls in (
            Alchemy,
            Blacksmithy,
            BowcraftFletching,
            Carpentry,
            Cartography,
            Cooking,
            Inscription,
            Tailoring,
            Tinkering,
        ):
            self.stealth_mock.GetType.return_value = cls._TOOL_TYPES[0]
            self.stealth_mock.UseObject.reset_mock()
            self.stealth_mock.NumGumpButton.reset_mock()
            self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1, 1]
            try:
                t = cls(window)
                t._stop_event.wait = MagicMock(return_value=False)
                t.perform_skill()
                # Second call in same bracket uses Make Last (21)
                self.stealth_mock.GetGumpsCount.side_effect = [0, 1]
                t.perform_skill()
            finally:
                self.stealth_mock.GetGumpsCount.side_effect = None
            self.stealth_mock.UseObject.assert_called_with(0x88888)
            # First craft selected category + item, second craft clicked Make Last (21)
            self.assertEqual(
                self.stealth_mock.NumGumpButton.call_args_list[-1].args,
                (0, 21),
            )

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.NumGumpButton.reset_mock()
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        try:
            imb = Imbuing(window)
            imb._stop_event.wait = MagicMock(return_value=False)
            imb.perform_skill()
        finally:
            self.stealth_mock.GetGumpsCount.side_effect = None
        self.stealth_mock.UseSkill.assert_called_once_with("Imbuing")
        self.stealth_mock.NumGumpButton.assert_called_once_with(0, 2)

        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.FindTypesArrayEx.return_value = 0
        self.stealth_mock.FindItem.reset_mock()
        self.stealth_mock.UseObject.reset_mock()
        no_tool = Carpentry(window)
        no_tool.perform_skill()
        self.stealth_mock.FindItem.assert_not_called()
        self.stealth_mock.UseObject.assert_not_called()
        self.assertEqual(
            elements["status_bar"].Update.call_args.args[0],
            "Carpentry: no crafting tool found in backpack or container",
        )
        self.assertTrue(no_tool._stop_event.is_set())

    def test_blacksmithy_refills_before_selecting_buckler(self):
        """Nine ingots cannot make a Buckler; fetch a batch before using the tool."""
        from packages.crafting import Blacksmithy

        window, _ = _make_mock_window()
        trainer = Blacksmithy(window)
        trainer._current = 0.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        client = self.stealth_mock
        client.GetFindedList.return_value = [0xA001]
        client.GetType.return_value = 0x1BF2
        client.GetQuantity.return_value = 500
        client.FindFullQuantity.side_effect = [9, 9, 509, 509]

        trainer.perform_skill()
        client.MoveItem.assert_called_once_with(0xA001, 500, 0xAAAA, 0, 0, 0)
        client.UseObject.assert_not_called()
        client.NumGumpButton.assert_not_called()

        client.GetType.return_value = trainer._TOOL_TYPES[0]
        client.GetGumpsCount.side_effect = [0, 1, 1]
        trainer.perform_skill()
        buttons = [c.args[1] for c in client.NumGumpButton.call_args_list]
        self.assertEqual(buttons, [15, 2])
        client.MoveItem.assert_called_once()

    def test_bowcraft_reselects_bow_after_shortage_at_bracket_change(self):
        """A shortage on the first Bow must not repeat the last Shaft."""
        from packages.crafting import BowcraftFletching

        window, _ = _make_mock_window()
        trainer = BowcraftFletching(window)
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        trainer._refill_resources = MagicMock(return_value=7)
        client = self.stealth_mock
        client.GetType.return_value = trainer._TOOL_TYPES[0]
        client.GetGumpsCount.side_effect = [0, 1, 1] * 3 + [0, 1]
        trainer._current = 39.9
        trainer.perform_skill()

        trainer._current = 40.2
        client.GetGumpFullLines.return_value = [
            "You do not have sufficient wood to make that."
        ]
        trainer.perform_skill()
        trainer._refill_resources.assert_called_once()
        client.GetGumpFullLines.return_value = []
        trainer.perform_skill()
        trainer.perform_skill()

        buttons = [call.args[1] for call in client.NumGumpButton.call_args_list]
        self.assertEqual(buttons, [1, 16, 15, 2, 15, 2, 21])

    def test_crafting_recipe_labels_match_servuo_menu_names(self):
        """Verify craft labels, skill thresholds, and setup notes."""
        catalog_path = ROOT_DIR / "assets/metadata/servuo_trainer_catalog.json"
        cliloc_path = ROOT_DIR / "assets/metadata/cliloc.json"
        skills_path = ROOT_DIR / "assets/metadata/skills.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        clilocs = json.loads(cliloc_path.read_text(encoding="utf-8"))
        skill_metadata = json.loads(skills_path.read_text(encoding="utf-8"))

        for trainer in catalog["crafting_trainers"]:
            source_recipes = catalog["crafting"]["systems"][trainer["source_system"]][
                "recipes"
            ]
            recipes_by_class = {
                recipe["item_class"]: recipe for recipe in source_recipes
            }
            requirements = skill_metadata[trainer["skill"].casefold()][
                "requirements"
            ].casefold()
            self.assertNotIn("craft one item", requirements)
            self.assertNotIn("make last", requirements)
            self.assertIn("selected automatically", requirements)

            for plan in trainer["recipes"]:
                source_recipe = recipes_by_class[plan["item_class"]]
                cliloc_id = source_recipe["name_cliloc_id"]
                menu_name = clilocs[str(cliloc_id)]["name"]
                with self.subTest(skill=trainer["skill"], recipe=plan["item_class"]):
                    self.assertEqual(
                        plan["trainer_label"].strip().casefold(),
                        menu_name.strip().casefold(),
                    )
                    self.assertEqual(plan["min_skill"], source_recipe["min_skill"])
                    self.assertEqual(plan["max_skill"], source_recipe["max_skill"])

        # The Carpentry menu says "straw chair"; the produced art is named
        # "chair" in-game, so use the menu name here, not the BambooChair class.
        carpentry = next(
            row for row in catalog["crafting_trainers"] if row["skill"] == "Carpentry"
        )
        straw_chair = next(
            row for row in carpentry["recipes"] if row["item_class"] == "BambooChair"
        )
        self.assertEqual(straw_chair["trainer_label"], "straw chair")
        self.assertEqual(straw_chair["output_item_id"], 0x0B5B)

    def test_crafting_finds_tool_in_selected_container(self):
        """Retrieve a crafting tool from the selected container."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.GetParent.side_effect = [0xCAFE, 0xAAAA]
        self.stealth_mock.FindTypesArrayEx.side_effect = (
            lambda _types, _colors, containers, _recursive: (
                0 if containers[0] == 0xAAAA else 0xA002
            )
        )

        self.assertTrue(trainer._open_craft_gump())

        self.stealth_mock.MoveItem.assert_called_once_with(0xA002, 1, 0xAAAA, 0, 0, 0)
        self.stealth_mock.UseObject.assert_called_once_with(0xA002)

    def test_crafting_replaces_depleted_cached_tool(self):
        """Select a different backpack tool when the cached one is depleted."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._tool_id = 0xA001
        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.GetType.side_effect = lambda item_id: (
            0 if item_id == 0xA001 else 0x1034
        )
        self.stealth_mock.FindTypesArrayEx.return_value = 0xA002

        self.assertTrue(trainer._open_craft_gump())

        self.stealth_mock.UseObject.assert_called_once_with(0xA002)
        self.assertIn(0xA001, trainer._unusable_tool_ids)

    def test_crafting_rotates_tool_when_no_gump_opens(self):
        """Skip a tool that no longer opens its craft gump."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._tool_id = 0xA001
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.GetType.return_value = 0x1034
        self.stealth_mock.FindTypesArrayEx.return_value = 0xA002
        self.stealth_mock.GetGumpsCount.side_effect = None
        self.stealth_mock.GetGumpsCount.return_value = 0

        trainer.perform_skill()

        self.stealth_mock.UseObject.assert_called_once_with(0xA001)
        self.assertEqual(trainer._tool_id, 0xA002)
        self.assertIn(0xA001, trainer._unusable_tool_ids)

    def test_crafting_stops_on_no_resources_gump_message(self):
        """Stop a craft trainer on the gump's no-resources response."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._current = 25.0
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        self.stealth_mock.GetGumpFullLines.return_value = [
            "You don't have the resources required to make that item."
        ]

        trainer.perform_skill()

        self.assertTrue(trainer._stop_event.is_set())
        elements["status_bar"].Update.assert_called_with(
            "Carpentry: no source for Foot Stool; click Pick Resources or Use Bank"
        )
        self.stealth_mock.GetGumpFullLines.assert_called_once_with(0)

    def test_crafting_recognizes_localized_material_shortages(self):
        """Use client Cliloc text for specific shortages, with English fallback."""
        from packages.crafting import Blacksmithy, Carpentry, Tailoring

        cases = (
            (Blacksmithy, 1044037, "Il vous faut plus de métal."),
            (Carpentry, 1044351, "Il vous faut plus de bois."),
            (Tailoring, 1044287, "Il vous faut plus de tissu."),
            (Tailoring, 1044463, "Il vous faut plus de cuir."),
        )
        for skill, cliloc_id, text in cases:
            with self.subTest(cliloc_id=cliloc_id):
                window, _ = _make_mock_window()
                trainer = skill(window)
                trainer._stop_event.wait = MagicMock(return_value=False)
                self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
                self.stealth_mock.GetGumpFullLines.return_value = [text]
                with patch(
                    "packages.client.gumps.GetClilocByID",
                    side_effect=lambda key, _args, text=text, cliloc_id=cliloc_id: (
                        f"<b>{text.upper()}</b>" if key == cliloc_id else None
                    ),
                ):
                    trainer.perform_skill()
                self.assertTrue(trainer._stop_event.is_set())
        self.stealth_mock.GetGumpsCount.side_effect = None

        window, _ = _make_mock_window()
        trainer = Tailoring(window)
        self.assertTrue(
            trainer._gump.has_resource_shortage(
                "you do not have sufficient cloth to make that."
            )
        )
        self.assertTrue(
            trainer._gump.has_resource_shortage(
                "you do not have sufficient leather to make that item."
            )
        )

    def test_crafting_refills_resources_from_selected_container(self):
        """Withdraw known materials from the selected container on shortage."""
        from packages.crafting import Carpentry

        self.stealth_mock.FindFullQuantity.side_effect = [0, 500]
        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._current = 25.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        self.stealth_mock.GetGumpFullLines.return_value = [
            "You do not have sufficient wood to make that."
        ]
        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = 0x1BD7
        self.stealth_mock.GetQuantity.return_value = 500

        trainer.perform_skill()

        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 500, 0xAAAA, 0, 0, 0)
        self.stealth_mock.FindTypesArrayEx.assert_any_call(
            [0x1BD7, 0x1BDA, 0x1BDD, 0x1BE0],
            [0xFFFF],
            [0xCAFE],
            True,
        )
        self.assertFalse(trainer._stop_event.is_set())
        elements["status_bar"].Update.assert_called_with(
            "Carpentry: resources retrieved; retrying Foot Stool"
        )

    def test_crafting_tracks_new_nonstackable_output_at_weight_limit(self):
        """Track a new Foot Stool found by scanning the whole backpack."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = 0x0B5E
        self.stealth_mock.GetQuantity.return_value = 1
        self.stealth_mock.FindFullQuantity.side_effect = [1, 0]
        self.stealth_mock.Weight.return_value = 85
        self.stealth_mock.MaxWeight.return_value = 100

        trainer._record_crafted_outputs((0x0B5E,))

        self.stealth_mock.FindTypesArrayEx.assert_any_call(
            [0x0B5E], [0xFFFF], [0xAAAA], True
        )
        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 1, 0xCAFE, 0, 0, 0)
        self.assertFalse(trainer._stop_event.is_set())

    def test_crafting_tracks_output_that_appears_after_the_first_scan(self):
        """A delayed backpack update is still attributed to the prior craft."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        output_type = 0x0B5E
        self.stealth_mock.GetFindedList.return_value = []

        trainer._record_crafted_outputs((output_type,))
        self.assertEqual(trainer._pending_outputs, {})

        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = output_type
        self.stealth_mock.GetQuantity.return_value = 1
        trainer._refresh_outputs(trainer._last_output_types)
        trainer._record_crafted_outputs((output_type,))

        self.assertEqual(trainer._pending_outputs, {0xA001: 1})

    def test_cap_deposits_pending_and_late_products_below_weight_limit(self):
        """Include a late Buckler but leave the pre-session Buckler alone."""
        from packages.crafting import Blacksmithy

        window, elements = _make_mock_window()
        trainer = Blacksmithy(window)
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        client = self.stealth_mock
        client.GetType.return_value = 0x1B73
        client.GetFindedList.return_value = [1]
        trainer._refresh_outputs((), baseline_types=(0x1B73,))
        client.GetFindedList.return_value = [1, 2]
        trainer._record_crafted_outputs((0x1B73,))
        client.MoveItem.assert_not_called()

        client.GetFindedList.return_value = [1, 2, 3]
        client.FindFullQuantity.side_effect = [3, 2, 2, 1]
        client.GetSkillValue.return_value = 100.0
        self.assertFalse(trainer._wait_cooldown())
        self.assertEqual(
            client.MoveItem.call_args_list,
            [unittest.mock.call(i, 1, 0xCAFE, 0, 0, 0) for i in (2, 3)],
        )
        self.assertFalse(trainer._pending_outputs)
        self.assertIn("reached cap", elements["status_bar"].Update.call_args.args[0])

    def test_cap_keeps_final_transfer_failure_visible(self):
        """Do not overwrite a failed final deposit with the normal cap summary."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        client = self.stealth_mock
        client.GetType.return_value = 0x0B5E
        client.GetFindedList.return_value = [1, 2]
        trainer._record_crafted_outputs((0x0B5E,))
        client.FindFullQuantity.side_effect = lambda: 2
        client.GetSkillValue.return_value = 100.0
        self.assertFalse(trainer._wait_cooldown())
        client.MoveItem.assert_called_once()
        self.assertIn(
            "could not confirm deposit", elements["status_bar"].Update.call_args.args[0]
        )

    def test_refill_boundaries_follow_configured_ratios(self):
        """Fit a fractional batch, one fallback craft, or nothing."""
        from packages.crafting import Tinkering, materials

        window, elements = _make_mock_window()
        trainer = Tinkering(window)
        with patch.multiple(
            materials, RESOURCE_REFILL_TARGET_RATIO=0.50, SINGLE_CRAFT_LIMIT_RATIO=0.70
        ):
            self.stealth_mock.Weight.return_value = 49.7
            self.assertEqual(trainer._refill_capacity(100, 0.1), 3)
            self.stealth_mock.Weight.return_value = 69.9
            self.assertEqual(trainer._refill_capacity(100, 0.1), 1)
            self.stealth_mock.Weight.return_value = 70
            self.assertEqual(trainer._refill_capacity(100, 0.1), 0)
            self.assertIn("70% limit", elements["status_bar"].Update.call_args.args[0])

    def test_crafting_refill_keeps_moving_fractional_weight_materials(self):
        """Do not stop when sub-one-weight ingredients still fit."""
        from packages.crafting import Alchemy

        window, _ = _make_mock_window()
        trainer = Alchemy(window)
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.Weight.return_value = 74.1
        item_types = {0xA001: 0x0F7A, 0xA002: 0x0F7B}
        quantities = {0xA001: 4, 0xA002: 4}
        self.stealth_mock.FindFullQuantity.side_effect = [0, 4, 0, 4]
        self.stealth_mock.GetFindedList.return_value = list(item_types)
        self.stealth_mock.GetType.side_effect = item_types.__getitem__
        self.stealth_mock.GetQuantity.side_effect = quantities.__getitem__

        moved = trainer._refill_resources(
            tuple(item_types.values()),
            ((0x0F7A, 4), (0x0F7B, 4)),
        )

        self.assertEqual(moved, 8)
        self.stealth_mock.MoveItem.assert_has_calls(
            [
                unittest.mock.call(0xA001, 4, 0xAAAA, 0, 0, 0),
                unittest.mock.call(0xA002, 4, 0xAAAA, 0, 0, 0),
            ]
        )

    def test_crafting_deposits_pending_outputs_when_backpack_is_full(self):
        """Use the gump's full-backpack message to force an output deposit."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        self.stealth_mock.GetGumpFullLines.return_value = [
            "Your backpack can't hold anything else."
        ]
        trainer._pending_outputs[0xA001] = 2
        self.stealth_mock.FindFullQuantity.side_effect = [5, 3]
        trainer._observed_outputs[0xA001] = (0x0B5E, 5)
        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = 0x0B5E
        self.stealth_mock.GetQuantity.return_value = 5
        self.stealth_mock.Weight.return_value = 55
        self.stealth_mock.MaxWeight.return_value = 100

        trainer.perform_skill()

        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 2, 0xCAFE, 0, 0, 0)
        self.stealth_mock.GetGumpFullLines.assert_called_once_with(0)
        self.assertFalse(trainer._stop_event.is_set())
        elements["status_bar"].Update.assert_called_with(
            "Carpentry: backpack full; crafted items deposited; retrying"
        )

    def test_crafting_does_not_deposit_untracked_matching_items(self):
        """A matching item type alone never authorizes an automatic deposit."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._output_container_id = 0xCAFE
        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = 0x0B5E
        self.stealth_mock.GetQuantity.return_value = 5

        self.assertFalse(trainer._deposit_if_needed(force=True))

        self.stealth_mock.MoveItem.assert_not_called()
        self.assertTrue(trainer._stop_event.is_set())
        elements["status_bar"].Update.assert_called_with(
            "Carpentry: no tracked crafted items to deposit; clear space manually"
        )

    def test_crafting_stop_during_gump_wait_prevents_further_clicks(self):
        """Stop is honored while opening the dialog or selecting a recipe."""
        from packages.crafting import Carpentry

        for waits, expected_clicks in (([True], 0), ([False, True], 1)):
            with self.subTest(waits=waits):
                window, _ = _make_mock_window()
                trainer = Carpentry(window)
                trainer._stop_event.wait = MagicMock(side_effect=waits)
                self.stealth_mock.GetGumpsCount.side_effect = [0, 1]
                self.stealth_mock.NumGumpButton.reset_mock()

                trainer.perform_skill()

                self.assertEqual(
                    self.stealth_mock.NumGumpButton.call_count, expected_clicks
                )
                self.stealth_mock.MoveItem.assert_not_called()
        self.stealth_mock.GetGumpsCount.side_effect = None

    def test_crafting_deposits_only_new_stack_quantity_at_weight_limit(self):
        """Move only stack growth produced by crafting when weight is high."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._current = 25.0
        trainer._output_container_id = 0xCAFE
        trainer._observed_outputs = {0xA001: (0x0B5E, 10)}
        self.stealth_mock.FindFullQuantity.side_effect = [14, 10]
        item_types = {0xA001: 0x0B5E, 0xA002: 0x1EB1, 0xA003: 0x1B7A}
        quantities = {0xA001: 14, 0xA002: 2, 0xA003: 1}
        self.stealth_mock.FindTypesArrayEx.return_value = 0xA001
        self.stealth_mock.GetFindedList.return_value = list(item_types)
        self.stealth_mock.GetType.side_effect = item_types.__getitem__
        self.stealth_mock.GetQuantity.side_effect = quantities.__getitem__
        self.stealth_mock.Weight.side_effect = [85, 50]
        self.stealth_mock.MaxWeight.return_value = 100

        trainer._record_crafted_outputs(trainer._select_recipe().output_types)

        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 4, 0xCAFE, 0, 0, 0)
        self.assertEqual(trainer._pending_outputs, {})
        self.assertFalse(trainer._stop_event.is_set())

    def test_crafting_continues_after_deposit_if_weight_stays_high(self):
        """Keep training after depositing outputs if other items weigh too much."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._output_container_id = 0xCAFE
        trainer._pending_outputs[0xA001] = 4
        self.stealth_mock.FindFullQuantity.side_effect = [4, 0]
        trainer._observed_outputs[0xA001] = (0x0B5E, 4)
        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = 0x0B5E
        self.stealth_mock.GetQuantity.return_value = 4
        self.stealth_mock.Weight.side_effect = [85, 85]
        self.stealth_mock.MaxWeight.return_value = 100

        trainer._deposit_if_needed()

        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 4, 0xCAFE, 0, 0, 0)
        self.assertEqual(trainer._pending_outputs, {})
        self.assertFalse(trainer._stop_event.is_set())

    def test_crafting_stops_at_weight_limit_without_output_container(self):
        """Stop safely at the weight limit if no destination was selected."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._pending_outputs[0xA001] = 5
        self.stealth_mock.Weight.return_value = 85
        self.stealth_mock.MaxWeight.return_value = 100

        trainer._deposit_if_needed()

        self.assertTrue(trainer._stop_event.is_set())
        self.stealth_mock.MoveItem.assert_not_called()
        elements["status_bar"].Update.assert_called_with(
            "Carpentry: backpack needs space; clear it and select an output container"
        )

    def test_tinkering_plan_is_all_ingots_and_deposits_at_item_limit(self):
        """Tinkering uses only ingots and deposits tracked pens at 100 items."""
        from packages.crafting import Tinkering

        self.assertEqual(Tinkering._RESOURCE_TYPES, (0x1BF2,))
        self.assertEqual(
            [recipe.name for recipe in Tinkering._RECIPES],
            [
                "Barrel Hoops",
                "Scissors",
                "Scribe's Pen",
                "Lockpick",
                "Spyglass",
                "Wind Chimes",
            ],
        )

        window, _ = _make_mock_window()
        trainer = Tinkering(window)
        trainer._current = 60.0
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        client = self.stealth_mock
        client.Weight.return_value = 30
        client.MaxWeight.return_value = 100
        client.GetType.return_value = 0x0FBF
        client.GetQuantity.return_value = 1
        client.GetFindedList.side_effect = [
            [0xB001],  # _record_crafted_outputs after-scan
            list(range(1, 101)),  # _backpack_item_count reaches 100
            [0xB001],  # _deposit_if_needed refresh
            [0xB001],  # move_stack original_ids snapshot
            list(range(1, 100)),  # post-deposit _backpack_item_count
        ]
        client.FindFullQuantity.side_effect = [1, 0]

        trainer._record_crafted_outputs((0x0FBF,))

        client.MoveItem.assert_called_once_with(0xB001, 1, 0xCAFE, 0, 0, 0)
        self.assertFalse(trainer._pending_outputs)
        self.assertFalse(trainer._stop_event.is_set())

    def test_switch_during_cap_wait_skips_final_inventory_scan(self):
        """Do not adopt the next character's items during the last craft."""
        from packages.crafting import Blacksmithy

        window, elements = _make_mock_window()
        trainer = Blacksmithy(window)
        trainer._output_container_id = 0xCAFE
        trainer._last_output_types = (0x1B73,)
        trainer._current = trainer._cap
        trainer._inventory_snapshot = MagicMock()
        trainer._stop_event.wait = MagicMock(return_value=False)
        with patch(
            "packages.client.character.Self",
            side_effect=lambda: 123 if trainer._stop_event.wait.called else 0x99999,
        ):
            self.assertFalse(trainer._can_continue())
        trainer._inventory_snapshot.assert_not_called()
        self.stealth_mock.MoveItem.assert_not_called()
        self.assertTrue(trainer._stop_event.is_set())
        message = elements["status_bar"].Update.call_args.args[0]
        self.assertIn("Character changed", message)

    def test_switch_during_transfer_stops_batch_before_verification(self):
        """Never verify a previous move against another player's inventory."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._output_container_id = 0xCAFE
        trainer._observed_outputs = {1: (0x0B5E, 1), 2: (0x0B5E, 1)}
        trainer._pending_outputs = {1: 1, 2: 1}
        trainer._stop_event.wait = MagicMock(return_value=False)
        client = self.stealth_mock
        with patch(
            "packages.client.character.ShardName",
            side_effect=lambda: "Other" if client.MoveItem.called else "TestShard",
        ), patch(
            "packages.client.inventory.count_units", return_value=2
        ) as count:
            self.assertFalse(trainer._deposit_pending_outputs())
        count.assert_called_once()
        client.MoveItem.assert_called_once_with(1, 1, 0xCAFE, 0, 0, 0)
        self.assertTrue(trainer._stop_event.is_set())
        message = elements["status_bar"].Update.call_args.args[0]
        self.assertIn("Character changed", message)

    def test_disconnect_during_refill_scan_prevents_move(self):
        """Check the session after reading quantities and before sending MoveItem."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        client = self.stealth_mock
        client.GetFindedList.return_value = [0xA001]
        client.GetType.return_value = 0x1BD7
        client.GetQuantity.return_value = 9

        def disconnect():
            """Simulate losing the connection during a quantity read."""
            client.Connected.return_value = False
            return 0

        client.FindFullQuantity.side_effect = disconnect
        self.assertEqual(trainer._refill_resources((0x1BD7,)), 0)
        client.MoveItem.assert_not_called()
        message = elements["status_bar"].Update.call_args.args[0]
        self.assertIn("Disconnected", message)

    def test_switch_in_recipe_menu_blocks_item_button(self):
        """A category selected on one shard must not craft on another."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._stop_event.wait = MagicMock(return_value=False)
        client = self.stealth_mock
        client.GetGumpsCount.side_effect = [0, 1, 1]
        client.NumGumpButton.reset_mock()
        with patch(
            "packages.client.character.Self",
            side_effect=lambda: 123 if client.NumGumpButton.called else 0x99999,
        ):
            trainer.perform_skill()
        client.NumGumpButton.assert_called_once()
        self.assertTrue(trainer._stop_event.is_set())

    def test_stop_while_waiting_for_axe_prevents_log_target(self):
        """A pending axe cursor must not consume logs after Stop."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        client = self.stealth_mock
        client.GetFindedList.return_value = [1]
        client.GetType.return_value = 0x1BDD

        def stop_during_wait(_timeout):
            """Press Stop just before the axe cursor appears."""
            trainer.terminate()
            return True

        with patch(
            "packages.crafting.resources.WaitForTarget", side_effect=stop_during_wait
        ) as wait:
            self.assertFalse(trainer._convert_retrieved_logs((0x1BDD,), 2))
        wait.assert_called_once()
        client.TargetToObject.assert_not_called()
