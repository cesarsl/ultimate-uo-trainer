"""Cartography map selection and decoding boundaries."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window


class CartographyDecodingTests(TrainerTestCase):
    """Check selection, decoding and storage of level four maps."""

    def test_tooltip_selection_distinguishes_fresh_decoded_and_completed(self):
        """Distinguish a fresh map from one already used."""
        from packages.crafting.cartography import level_four_map_state

        tooltip = self.stealth_mock.GetTooltipRec
        tooltip.return_value = [{"Cliloc_ID": 1158984, "Params": []}]
        self.assertEqual(level_four_map_state(1), "fresh")
        tooltip.return_value = [{"Cliloc_ID": 1158979, "Params": []}]
        self.assertEqual(level_four_map_state(1), "decoded")
        tooltip.return_value = [
            {"Cliloc_ID": 1158984, "Params": []},
            {"Cliloc_ID": 1041507, "Params": ["TestChar"]},
        ]
        self.assertEqual(level_four_map_state(1), "other")

    def test_bracket_boundaries_and_ceiling(self):
        """Switch at 99.5 and stop at the decoding ceiling."""
        from packages.crafting import Cartography

        trainer = Cartography(_make_mock_window()[0])
        trainer._cap = 130
        for skill, name in (
            (99.4, "World Map"),
            (99.5, "Decode Treasure Map"),
            (100, "Decode Treasure Map"),
            (120.9, "Decode Treasure Map"),
        ):
            trainer._effective = skill
            self.assertEqual(trainer._select_recipe().name, name)
        trainer._effective = 121
        self.assertIsNone(trainer._select_recipe())
        self.assertTrue(trainer._stop_event.is_set())

    def test_decode_moves_only_after_confirmed_success(self):
        """Deposit a map only after its tooltip changes, tolerating lag."""
        from packages.crafting import Cartography
        from packages.crafting import trainer as module

        trainer = Cartography(_make_mock_window()[0])
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        trainer._can_act = MagicMock(return_value=True)
        with patch.object(module.inventory, "find_ids", return_value=(123,)), \
                patch.object(
                    module,
                    "level_four_map_state",
                    side_effect=("fresh", "fresh", "fresh", "decoded"),
                ), \
                patch.object(module.inventory, "move_stack", return_value=True) as move:
            trainer._decode_treasure_map()
        self.stealth_mock.UseObject.assert_called_with(123)
        self.assertEqual(trainer._craft_stats.successes, 1)
        self.assertEqual(trainer._stop_event.wait.call_count, 3)
        self.assertEqual(move.call_args.args[:3], (123, 1, 0xCAFE))

    def test_convert_logs_polls_until_boards_arrive(self):
        """Log-to-board conversion tolerates delayed inventory updates."""
        from packages.client import wood
        from packages.crafting.materials import BOARD_TYPES, LOG_TYPES

        stop_event = MagicMock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = False
        log_reads = iter((10, 10, 10, 0))
        board_reads = iter((0, 0, 0, 10))

        def count(graphics):
            """Return delayed log and board totals."""
            return next(log_reads) if graphics[0] in LOG_TYPES else next(board_reads)

        self.stealth_mock.GetType.return_value = LOG_TYPES[0]
        self.stealth_mock.GetQuantity.return_value = 10
        with patch.object(wood.inventory, "find_ids", side_effect=([50], [])):
            ok = wood.convert_logs(
                LOG_TYPES,
                0x111,
                skill="Carpentry",
                stop_event=stop_event,
                can_act=lambda: True,
                count=count,
                use_object=MagicMock(),
                wait_for_target=MagicMock(return_value=True),
            )
        self.assertTrue(ok)
        self.assertEqual(stop_event.wait.call_count, 3)
        self.assertEqual(BOARD_TYPES[0], 0x1BD7)
