"""Tests for carpentry."""

import unittest
from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window


class CarpentryTests(TrainerTestCase):
    """Exercise carpentry behavior."""

    def test_visible_logs_but_no_capacity_reports_weight(self):
        """A weight limit must not look like a missing stack in the status bar."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._effective = 25.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        self.stealth_mock.GetGumpFullLines.return_value = [
            "You do not have sufficient wood to make that."
        ]
        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = 0x1BDD
        self.stealth_mock.GetQuantity.return_value = 100
        self.stealth_mock.Weight.return_value = 76

        trainer.perform_skill()

        self.assertTrue(trainer._stop_event.is_set())
        self.stealth_mock.MoveItem.assert_not_called()
        self.assertIn("75% limit", elements["status_bar"].Update.call_args.args[0])

    def test_heavy_backpack_refills_a_batch_above_target(self):
        """At 61/100, twenty seven-board recipes fit under the 75% limit."""
        from packages.crafting import BowcraftFletching

        window, _ = _make_mock_window()
        trainer = BowcraftFletching(window)
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.Weight.return_value = 61
        self.stealth_mock.GetFindedList.return_value = [0xA001]
        self.stealth_mock.GetType.return_value = 0x1BD7
        self.stealth_mock.GetQuantity.return_value = 200
        self.stealth_mock.FindFullQuantity.side_effect = [0, 140]

        self.assertEqual(trainer._refill_resources((0x1BD7,), ((0x1BD7, 7),)), 140)
        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 140, 0xAAAA, 0, 0, 0)

    def test_carpentry_switches_from_staves_to_foot_stool_at_25(self):
        """Switch from Barrel Staves to Foot Stool at 25 skill."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._effective = 24.9
        self.assertEqual(trainer._select_recipe().name, "Barrel Staves")
        trainer._effective = 25.0
        self.assertEqual(trainer._select_recipe().name, "Foot Stool")

    def test_carpentry_refills_only_materials_for_the_active_recipe(self):
        """A Foot Stool refill must not withdraw ingots for later recipes."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._effective = 25.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        item_types = {0xA001: 0x1BD7, 0xA002: 0x1BF2}
        quantities = {0xA001: 40, 0xA002: 80}
        self.stealth_mock.FindTypesArrayEx.reset_mock()
        self.stealth_mock.MoveItem.reset_mock()
        self.stealth_mock.GetFindedList.return_value = list(item_types)
        self.stealth_mock.GetType.side_effect = item_types.__getitem__
        self.stealth_mock.GetQuantity.side_effect = quantities.__getitem__

        resource_types = trainer._recipe_resource_types(trainer._select_recipe())
        self.stealth_mock.FindFullQuantity.side_effect = [0, 40]
        moved = trainer._refill_resources(resource_types)

        self.assertEqual(moved, 40)
        self.assertEqual(
            resource_types,
            (0x1BD7, 0x1BDA, 0x1BDD, 0x1BE0),
        )
        self.stealth_mock.FindTypesArrayEx.assert_any_call(
            [0x1BD7, 0x1BDA, 0x1BDD, 0x1BE0],
            [0xFFFF],
            [0xCAFE],
            True,
        )
        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 40, 0xAAAA, 0, 0, 0)

    def test_carpentry_reopens_container_when_logs_are_not_visible(self):
        """An initially empty search can mean Stealth hasn't loaded the bag."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetFindedList.return_value = []
        self.stealth_mock.GetType.return_value = 0x1BDD
        self.stealth_mock.GetQuantity.return_value = 9

        self.stealth_mock.FindFullQuantity.side_effect = [0, 9]

        def open_bag(_item_id):
            """Expose the stack only after opening the container."""
            self.stealth_mock.GetFindedList.return_value = [0xA001]

        with unittest.mock.patch(
            "packages.crafting.resources.UseObject", side_effect=open_bag
        ) as use:
            self.assertEqual(trainer._refill_resources(), 9)
            use.assert_called_once_with(0xCAFE)
        self.stealth_mock.MoveItem.assert_called_once_with(0xA001, 9, 0xAAAA, 0, 0, 0)

    def test_carpentry_deposits_before_refill_below_normal_weight_limit(self):
        """At 76% weight, deposit tracked stools before retrieving nine logs."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        trainer._output_container_id = 0xBEEF
        trainer._stop_event.wait = MagicMock(return_value=False)
        trainer._pending_outputs[0xA002] = 5
        trainer._observed_outputs[0xA002] = (0x0B5E, 5)
        self.stealth_mock.Weight.return_value = 76
        self.stealth_mock.GetFindedList.return_value = [0xA001, 0xA002]
        self.stealth_mock.GetType.side_effect = {
            0xA001: 0x1BDD,
            0xA002: 0x0B5E,
        }.__getitem__
        self.stealth_mock.GetQuantity.side_effect = {0xA001: 50, 0xA002: 5}.__getitem__

        def move(item_id, *_args):
            """Release backpack weight when the stools are deposited."""
            if item_id == 0xA002:
                self.stealth_mock.Weight.return_value = 56
            return True

        self.stealth_mock.MoveItem.side_effect = move
        self.stealth_mock.FindFullQuantity.side_effect = [5, 0, 0, 9]
        moved = trainer._refill_resources((0x1BDD,), ((0x1BD7, 9),))

        self.assertEqual(moved, 9)
        self.stealth_mock.MoveItem.assert_has_calls(
            [
                unittest.mock.call(0xA002, 5, 0xBEEF, 0, 0, 0),
                unittest.mock.call(0xA001, 9, 0xAAAA, 0, 0, 0),
            ]
        )

    def test_carpentry_refill_batches_logs_to_weight_capacity(self):
        """Batch two log stacks without exceeding 60% of carrying capacity."""
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._effective = 25.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.MaxWeight.return_value = 300
        self.stealth_mock.Weight.return_value = 0
        self.stealth_mock.GetFindedList.return_value = [0xA001, 0xA002]
        item_types = {0xA001: 0x1BDD, 0xA002: 0x1BE0}
        self.stealth_mock.GetType.side_effect = item_types.__getitem__
        self.stealth_mock.GetQuantity.side_effect = lambda _item_id: 80

        recipe = trainer._select_recipe()
        resource_types = trainer._recipe_resource_types(recipe)
        resource_amounts = recipe.resource_amounts
        self.stealth_mock.FindFullQuantity.side_effect = [0, 80, 0, 10]
        moved = trainer._refill_resources(resource_types, resource_amounts)

        self.assertEqual(resource_amounts, ((0x1BD7, 9),))
        self.assertEqual(moved, 90)
        self.assertLessEqual(moved * 2.0, 300 * 0.60)
        self.stealth_mock.MoveItem.assert_has_calls(
            [
                unittest.mock.call(0xA001, 80, 0xAAAA, 0, 0, 0),
                unittest.mock.call(0xA002, 10, 0xAAAA, 0, 0, 0),
            ]
        )
        self.stealth_mock.FindTypesArrayEx.assert_any_call(
            list(resource_types), [0xFFFF], [0xCAFE], True
        )

    def test_carpentry_converts_only_retrieved_logs_to_boards(self):
        """Cut moved logs with an existing backpack axe and verify the boards."""
        from packages.crafting import Carpentry

        self._assert_wood_refill(Carpentry)

    def test_bowcraft_converts_logs_when_no_boards_are_available(self):
        """Use the active Bowcraft recipe to retrieve and convert stored logs."""
        from packages.crafting import BowcraftFletching

        self._assert_wood_refill(BowcraftFletching)

    def _assert_wood_refill(self, trainer_class):
        from packages.crafting.materials import BOARD_TYPES, LOG_CUTTER_TYPES, LOG_TYPES

        window, _ = _make_mock_window()
        trainer = trainer_class(window)
        trainer._effective = 25.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)

        log_id, axe_id, boards_id = 0xA001, 0xA002, 0xA003
        item_types = {
            log_id: 0x1BDD,
            axe_id: 0x0F43,
            boards_id: 0x1BD7,
        }
        quantities = {log_id: 9, boards_id: 9}
        self.stealth_mock.FindFullQuantity.side_effect = [0, 9]
        converted = False

        def find_types(item_types_requested, _hues, containers, _recursive):
            """Return mocked items for the source, axe, and backpack scans."""
            nonlocal converted
            requested = tuple(item_types_requested)
            if containers == [0xCAFE]:
                found = [log_id] if item_types[log_id] in requested else []
            elif requested == tuple(LOG_TYPES):
                found = []
            elif requested == tuple(LOG_CUTTER_TYPES):
                found = [axe_id]
            elif requested == (0x1BDD,):
                found = [] if converted else [log_id]
            elif requested == tuple(BOARD_TYPES):
                found = [boards_id] if converted else []
            else:
                found = []
            self.stealth_mock.GetFindedList.return_value = found
            return found[0] if found else 0

        def target_log(_item_id):
            """Mark the mock log stack as converted to boards."""
            nonlocal converted
            converted = True

        self.stealth_mock.FindTypesArrayEx.side_effect = find_types
        self.stealth_mock.GetType.side_effect = item_types.__getitem__
        self.stealth_mock.GetQuantity.side_effect = quantities.__getitem__
        self.stealth_mock.TargetToObject.side_effect = target_log

        recipe = trainer._select_recipe()
        graphics = trainer._recipe_resource_types(recipe)
        self.assertTrue(set(BOARD_TYPES + LOG_TYPES).issubset(graphics))
        moved = trainer._refill_resources(graphics, recipe.resource_amounts)

        self.assertEqual(moved, 9)
        self.stealth_mock.MoveItem.assert_called_once_with(log_id, 9, 0xAAAA, 0, 0, 0)
        self.stealth_mock.UseObject.assert_called_once_with(axe_id)
        self.stealth_mock.TargetToObject.assert_called_once_with(log_id)
        self.assertFalse(trainer._stop_event.is_set())

    def test_carpentry_does_not_convert_preexisting_backpack_logs(self):
        """Keep preexisting logs untouched even when an axe is available."""
        from packages.crafting import Carpentry
        from packages.crafting.materials import LOG_CUTTER_TYPES, LOG_TYPES

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)

        source_log, existing_log, axe_id = 0xA001, 0xA002, 0xA003
        item_types = {
            source_log: 0x1BDD,
            existing_log: 0x1BDD,
            axe_id: 0x0F43,
        }
        quantities = {source_log: 9, existing_log: 5}
        self.stealth_mock.FindFullQuantity.side_effect = [5, 14]

        def find_types(item_types_requested, _hues, containers, _recursive):
            """Return the bank log, existing pack log, or backpack axe."""
            requested = tuple(item_types_requested)
            if containers == [0xCAFE]:
                found = [source_log]
            elif requested == tuple(LOG_TYPES):
                found = [existing_log]
            elif requested == tuple(LOG_CUTTER_TYPES):
                found = [axe_id]
            else:
                found = []
            self.stealth_mock.GetFindedList.return_value = found
            return found[0] if found else 0

        self.stealth_mock.FindTypesArrayEx.side_effect = find_types
        self.stealth_mock.GetType.side_effect = item_types.__getitem__
        self.stealth_mock.GetQuantity.side_effect = quantities.__getitem__
        self.stealth_mock.ObjAtLayer.return_value = 0

        moved = trainer._refill_resources(
            trainer._recipe_resource_types(trainer._select_recipe()),
            ((0x1BD7, 9),),
        )

        self.assertEqual(moved, 9)
        self.stealth_mock.MoveItem.assert_called_once_with(
            source_log, 9, 0xAAAA, 0, 0, 0
        )
        self.stealth_mock.TargetToObject.assert_not_called()

    def test_carpentry_converts_logs_in_safe_batches_to_weight_target(self):
        """Repeat log conversion as the converted boards free backpack weight."""
        from packages.crafting import Carpentry
        from packages.crafting.materials import BOARD_TYPES, LOG_CUTTER_TYPES, LOG_TYPES

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.MaxWeight.return_value = 100

        source_log, backpack_log, axe_id, boards_id = (
            0xA001,
            0xA002,
            0xA003,
            0xA004,
        )
        state = {
            "bank_logs": 1000,
            "backpack_logs": 0,
            "boards": 0,
            "weight": 0.0,
            "source_id": source_log,
            "next_source_id": 0xA010,
        }
        item_types = {
            source_log: 0x1BDD,
            backpack_log: 0x1BDD,
            axe_id: 0x0F43,
            boards_id: 0x1BD7,
        }

        def find_types(item_types_requested, _hues, containers, _recursive):
            """Return the current source and backpack wood/tool stacks."""
            requested = tuple(item_types_requested)
            if containers == [0xCAFE]:
                found = [state["source_id"]] if state["bank_logs"] else []
            elif requested == tuple(LOG_TYPES):
                found = [backpack_log] if state["backpack_logs"] else []
            elif requested == tuple(LOG_CUTTER_TYPES):
                found = [axe_id]
            elif requested == (0x1BDD,):
                found = [backpack_log] if state["backpack_logs"] else []
            elif requested == tuple(BOARD_TYPES):
                found = [boards_id] if state["boards"] else []
            else:
                found = []
            self.stealth_mock.GetFindedList.return_value = found
            return found[0] if found else 0

        def move_logs(item_id, amount, _backpack, _x, _y, _z):
            """Move a bounded log chunk into the backpack."""
            self.assertEqual(item_id, state["source_id"])
            state["bank_logs"] -= amount
            state["backpack_logs"] += amount
            state["weight"] += amount * 2.0
            state["source_id"] = state["next_source_id"]
            item_types[state["source_id"]] = 0x1BDD
            state["next_source_id"] += 1
            return True

        def cut_logs(_log_id):
            """Replace moved logs with their lighter board equivalents."""
            amount = state["backpack_logs"]
            state["backpack_logs"] = 0
            state["boards"] += amount
            state["weight"] -= amount * 1.9

        self.stealth_mock.FindTypesArrayEx.side_effect = find_types
        self.stealth_mock.GetType.side_effect = item_types.__getitem__

        def get_quantity(item_id):
            """Return current bank, backpack-log, or board quantities."""
            if item_id in item_types and item_types[item_id] == 0x1BDD:
                return (
                    state["bank_logs"]
                    if item_id == state["source_id"]
                    else state["backpack_logs"]
                )
            if item_id == boards_id:
                return state["boards"]
            raise KeyError(item_id)

        self.stealth_mock.GetQuantity.side_effect = get_quantity
        self.stealth_mock.Weight.side_effect = lambda: state["weight"]
        self.stealth_mock.MoveItem.side_effect = move_logs
        self.stealth_mock.FindFullQuantity.side_effect = lambda: state["backpack_logs"]
        self.stealth_mock.TargetToObject.side_effect = cut_logs
        self.stealth_mock.ObjAtLayer.return_value = 0

        moved = trainer._refill_resources(
            trainer._recipe_resource_types(trainer._select_recipe()),
            ((0x1BD7, 9),),
        )

        self.assertEqual(moved, 594)
        self.assertEqual(state["boards"], 594)
        self.assertEqual(state["bank_logs"], 406)
        self.assertAlmostEqual(state["weight"], 59.4)
        self.assertGreater(self.stealth_mock.TargetToObject.call_count, 1)
        moved_ids = [call.args[0] for call in self.stealth_mock.MoveItem.call_args_list]
        self.assertEqual(len(moved_ids), len(set(moved_ids)))

    def test_carpentry_refills_from_servuo_board_and_log_alternatives(self):
        """Find flipped boards and logs that ServUO accepts as carpentry wood."""
        from packages.crafting import Carpentry

        for wood_type in (0x1BDA, 0x1BDD, 0x1BE0):
            with self.subTest(wood_type=hex(wood_type)):
                self.stealth_mock.FindTypesArrayEx.reset_mock()
                self.stealth_mock.MoveItem.reset_mock()
                self.stealth_mock.GetFindedList.return_value = [0xA001]
                self.stealth_mock.GetType.return_value = wood_type
                self.stealth_mock.GetQuantity.return_value = 25
                self.stealth_mock.FindFullQuantity.side_effect = [0, 25]

                window, _ = _make_mock_window()
                trainer = Carpentry(window)
                trainer._resource_container_id = 0xCAFE
                trainer._stop_event.wait = MagicMock(return_value=False)

                moved = trainer._refill_resources()

                self.assertEqual(moved, 25)
                self.stealth_mock.FindTypesArrayEx.assert_any_call(
                    list(Carpentry._RESOURCE_TYPES),
                    [0xFFFF],
                    [0xCAFE],
                    True,
                )
                self.stealth_mock.MoveItem.assert_called_once_with(
                    0xA001, 25, 0xAAAA, 0, 0, 0
                )

    def test_carpentry_stops_on_shard_specific_wood_shortage_gump(self):
        """Stop Carpentry on ServUO's insufficient-wood gump notice."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._effective = 25.0
        trainer._stop_event.wait = MagicMock(return_value=False)
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        self.stealth_mock.GetGumpFullLines.return_value = [
            "You do not have sufficient wood to make that."
        ]

        trainer.perform_skill()

        self.assertTrue(trainer._stop_event.is_set())
        elements["status_bar"].Update.assert_called_with(
            "Carpentry: no source for Foot Stool; click Pick Resources or Use Bank"
        )

    def test_pentagram_missing_ingots_stops_without_withdrawing_boards(self):
        """A multi-ingredient recipe checks every ingredient before moving."""
        from packages.crafting import Carpentry

        window, elements = _make_mock_window()
        trainer = Carpentry(window)
        trainer._effective = 105.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        recipe = trainer._select_recipe()
        self.assertEqual(recipe.name, "pentagram")

        with patch.object(
                    trainer, "_source_quantities", return_value={0x1BD7: 1000}
                ), \
                patch.object(trainer, "_count_units", return_value=0):
            moved = trainer._refill_resources(
                trainer._recipe_resource_types(recipe), recipe.resource_amounts
            )

        self.assertEqual(moved, 0)
        self.assertTrue(trainer._stop_event.is_set())
        self.stealth_mock.MoveItem.assert_not_called()
        self.assertIn("ingots", elements["status_bar"].Update.call_args.args[0])

    def test_pentagram_zero_max_weight_reaches_both_ingredients(self):
        """Zero max_weight must not cap total units before ingots are moved."""
        from types import SimpleNamespace

        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._effective = 105.0
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        recipe = trainer._select_recipe()
        moved_types = []

        def fake_stacks(_container, graphics):
            """Return one stack matching the requested graphic."""
            graphic = graphics[0]
            qty = 200 if graphic == 0x1BD7 else 80
            stack = SimpleNamespace(serial=graphic, graphic=graphic, quantity=qty)
            return iter((stack,))

        def fake_move(serial, amount, _dest, *, graphic=None, **_kwargs):
            """Record each moved graphic and quantity."""
            moved_types.append((graphic, amount))
            return True

        with patch(
                    "packages.crafting.resources.character.max_weight", return_value=0
                ), \
                patch.object(
                    trainer,
                    "_source_quantities",
                    return_value={0x1BD7: 100, 0x1BF2: 40},
                ), \
                patch.object(trainer, "_count_units", return_value=0), \
                patch.object(trainer, "_resource_stacks", side_effect=fake_stacks), \
                patch("packages.crafting.resources.move_stack", side_effect=fake_move):
            moved = trainer._refill_resources(
                trainer._recipe_resource_types(recipe), recipe.resource_amounts
            )

        self.assertEqual(moved, 140)
        self.assertEqual(dict(moved_types), {0x1BD7: 100, 0x1BF2: 40})
