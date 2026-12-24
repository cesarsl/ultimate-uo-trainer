"""Ordinary recipes use only plain metal, wood and leather."""

from unittest.mock import MagicMock

from tests.trainer_support import TrainerTestCase, _make_mock_window

BACKPACK = 0xAAAA
SOURCE = 0xCAFE
INGOT, BOARD, LOG, LEATHER, HIDE, CLOTH = 0x1BF2, 0x1BD7, 0x1BDD, 0x1081, 0x1079, 0x1766
COLOURED = 0x0973


class MaterialHueTests(TrainerTestCase):
    """Run material counts and refills against a small inventory model."""

    def setUp(self):
        """Start with an empty backpack and supply container."""
        super().setUp()
        self.items = {}
        self.found = []
        client = self.stealth_mock
        client.FindTypesArrayEx.side_effect = lambda graphics, hues, containers, _: (
            self._find(graphics, hues[0], containers[0])
        )
        client.FindTypeEx.side_effect = lambda graphic, hue, container, _: self._find(
            (graphic,), hue, container
        )
        client.GetFindedList.side_effect = lambda: list(self.found)
        client.FindFullQuantity.side_effect = lambda: sum(
            self.items[serial][2] for serial in self.found
        )
        client.GetType.side_effect = lambda serial: self.items[serial][0]
        client.GetColor.side_effect = lambda serial: self.items[serial][1]
        client.GetQuantity.side_effect = lambda serial: self.items[serial][2]
        client.MoveItem.side_effect = self._move

    def _find(self, graphics, hue, container):
        """Search like Stealth, where hue 0xFFFF matches every colour."""
        self.found = [
            serial
            for serial, (graphic, colour, quantity, parent) in self.items.items()
            if graphic in graphics
            and parent == container
            and hue in (0xFFFF, colour)
            and quantity
        ]
        return self.found[0] if self.found else 0

    def _move(self, serial, amount, destination, *_):
        """Split part of a stack into the destination."""
        graphic, colour, quantity, parent = self.items[serial]
        self.items[serial] = (graphic, colour, quantity - amount, parent)
        self.items[max(self.items) + 1] = (graphic, colour, amount, destination)
        return True

    def _stock(self, *stacks, container=SOURCE):
        """Add (graphic, hue, quantity) stacks to a container."""
        for graphic, colour, quantity in stacks:
            self.items[len(self.items) + 1] = (graphic, colour, quantity, container)

    def _moved(self):
        """Return the (graphic, hue) pairs that were withdrawn."""
        return {
            self.items[c.args[0]][:2]
            for c in self.stealth_mock.MoveItem.call_args_list
        }

    def _trainer(self, name):
        """Build a trainer that draws from the supply container."""
        from packages import crafting

        trainer = getattr(crafting, name)(_make_mock_window()[0])
        trainer._resource_container_id = SOURCE
        trainer._stop_event.wait = MagicMock(return_value=False)
        return trainer

    def test_refill_takes_only_plain_materials_from_mixed_stock(self):
        """Coloured stacks stay in storage even when they are found first."""
        for name, graphic in (
            ("Blacksmithy", INGOT),
            ("Carpentry", BOARD),
            ("Tailoring", LEATHER),
            ("Tailoring", HIDE),
        ):
            with self.subTest(name=name, graphic=hex(graphic)):
                self.items.clear()
                self.stealth_mock.MoveItem.reset_mock()
                self._stock((graphic, COLOURED, 500), (graphic, 0, 40))
                trainer = self._trainer(name)

                moved = trainer._refill_resources((graphic,), ((graphic, 4),))

                self.assertGreater(moved, 0)
                self.assertLessEqual(moved, 40)
                self.assertEqual(self._moved(), {(graphic, 0)})

    def test_hue_search_covers_every_graphic(self):
        """ServUO gives whole fish one of four graphics at random."""
        from packages.client.inventory import stacks
        from packages.crafting.materials import FISH_TYPES

        self._stock(*((fish, 0, 2) for fish in FISH_TYPES), container=BACKPACK)
        self._stock((FISH_TYPES[1], COLOURED, 9), container=BACKPACK)
        found = [stack.graphic for stack in stacks(BACKPACK, FISH_TYPES, hue=0)]
        self.assertEqual(found, list(FISH_TYPES))

    def test_every_whole_fish_graphic_is_seen_before_carving(self):
        """The safe carving limit applies to all four fish graphics."""
        from packages.crafting.materials import FISH_TYPES

        for fish in FISH_TYPES:
            with self.subTest(fish=hex(fish)):
                self.items.clear()
                self._stock((fish, 0, 20), container=BACKPACK)
                trainer = self._trainer("Cooking")
                self.assertFalse(trainer._cut_backpack_fish(max_fish=5))
                self.assertTrue(trainer._stop_event.is_set())

    def test_coloured_only_stock_stops_without_moving(self):
        """End with the normal shortage outcome instead of refilling forever."""
        for name, graphic in (
            ("Blacksmithy", INGOT),
            ("Carpentry", BOARD),
            ("Carpentry", LOG),
            ("Tailoring", LEATHER),
        ):
            with self.subTest(name=name, graphic=hex(graphic)):
                self.items.clear()
                self._stock((graphic, COLOURED, 500))
                self._stock((graphic, COLOURED, 500), container=BACKPACK)
                trainer = self._trainer(name)
                trainer._effective = 60.0
                recipe = trainer._select_recipe()

                trainer._request_materials(recipe)

                self.stealth_mock.MoveItem.assert_not_called()
                self.assertTrue(trainer._stop_event.is_set())

    def test_coloured_backpack_stock_is_not_counted(self):
        """Preflight and batch counts ignore what the server would not consume."""
        trainer = self._trainer("Blacksmithy")
        self._stock((INGOT, COLOURED, 500), (INGOT, 0, 3), container=BACKPACK)

        self.assertEqual(trainer._count_units(BACKPACK, INGOT), 3)
        self.assertEqual(trainer._count_backpack_resources((INGOT,)), 3)

    def test_coloured_leather_does_not_hide_plain_hides(self):
        """Refill from plain hides when only the leather there is coloured."""
        self._stock((LEATHER, COLOURED, 500), (HIDE, 0, 40))
        trainer = self._trainer("Tailoring")
        trainer._effective = 60.0
        recipe = trainer._select_recipe()
        self.assertEqual(recipe.resource_amounts[0][0], LEATHER)

        trainer._request_materials(recipe)

        self.assertEqual(self._moved(), {(HIDE, 0)})
        self.assertFalse(trainer._stop_event.is_set())

    def test_coloured_cloth_is_still_used(self):
        """Cloth of any colour crafts the same item."""
        self._stock((CLOTH, COLOURED, 100))
        trainer = self._trainer("Tailoring")

        self.assertGreater(trainer._refill_resources((CLOTH,), ((CLOTH, 8),)), 0)
        self.assertEqual(self._moved(), {(CLOTH, COLOURED)})

    def test_imbuing_keeps_its_configured_hues(self):
        """Imbuing's own map still decides which colour is an ingredient."""
        trainer = self._trainer("Imbuing")
        self.assertTrue(trainer._RESOURCE_HUES)
        for graphic, hue in trainer._RESOURCE_HUES.items():
            with self.subTest(graphic=hex(graphic)):
                self.items.clear()
                self._stock((graphic, hue + 1, 5), (graphic, hue, 7))

                self.assertEqual(trainer._count_units(SOURCE, graphic), 7)
                stacks = list(trainer._resource_stacks(SOURCE, (graphic,)))
                self.assertEqual([stack.quantity for stack in stacks], [7])

    def test_cooking_ignores_coloured_fish(self):
        """Rare/dyed whole fish are neither moved nor carved by Cooking."""
        from packages.crafting.materials import FISH_TYPES

        fish = FISH_TYPES[0]
        self._stock((fish, COLOURED, 5), (fish, 0, 2))
        trainer = self._trainer("Cooking")
        self.assertEqual(trainer._count_units(SOURCE, fish), 2)
        self.assertEqual(
            [s.quantity for s in trainer._resource_stacks(SOURCE, (fish,))], [2]
        )
