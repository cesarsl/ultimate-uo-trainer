"""Imbuing item rotation, refills and server refusals."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_events

PLAIN = [{"Cliloc_ID": code} for code in (1023922, 1072788, 1061168, 1060639)]
IMBUED = [*PLAIN, {"Cliloc_ID": 1080418}]
USED = [*IMBUED, {"Cliloc_ID": 1060401, "Params": ["1"]}]
EXCEPTIONAL = [
    *PLAIN,
    {"Cliloc_ID": 1060636},
    {"Cliloc_ID": 1050043, "Params": ["Smith"]},
    {"Cliloc_ID": 1060401, "Params": ["35"]},
]
PLATE = [
    {"Cliloc_ID": 1060448, "Params": ["22"]},
    *({"Cliloc_ID": code, "Params": ["2"]} for code in (1060445, 1060446, 1060447)),
]
SUCCESS = "You successfully imbue the item!"


class ImbuingTests(TrainerTestCase):
    """Run Imbuing ticks against a simulated Stealth client."""

    def setUp(self):
        """Start with two plain daggers and one imbued dagger."""
        super().setUp()
        from packages.crafting import Imbuing

        emit, _ = _make_mock_events()
        self.trainer = Imbuing(emit)
        # Below 23.4 the trainer repeats the property the player imbued by hand.
        self.trainer._effective = 20.0
        self.trainer._stop_event.wait = MagicMock(return_value=False)
        self.tooltips = {0xD1: IMBUED, 0xD2: PLAIN, 0xD3: PLAIN}
        client = self.stealth_mock
        client.GetFindedList.return_value = list(self.tooltips)
        client.GetGumpsCount.return_value = 1
        client.GetGumpFullLines.return_value = [SUCCESS]
        client.GetGumpTextLines.return_value = []
        patcher = patch(
            "packages.crafting.unravel.GetTooltipRec",
            side_effect=lambda serial: self.tooltips.get(serial, []),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _buttons(self):
        return [c.args[1] for c in self.stealth_mock.NumGumpButton.call_args_list]

    def _targets(self):
        return [c.args[0] for c in self.stealth_mock.TargetToObject.call_args_list]

    def test_reads_confirmation_chance_and_new_value(self):
        """Parse the two percentage fields from ServUO's confirmation gump."""
        from packages.crafting.imbuing import (
            DECREASE_INTENSITY_BUTTON,
            IMBUE_ITEM_BUTTON,
            INCREASE_INTENSITY_BUTTON,
            SET_MAXIMUM_INTENSITY_BUTTON,
            SET_MINIMUM_INTENSITY_BUTTON,
            calibration_button,
            parse_imbuing_confirmation,
        )

        lines = (
            "1.0x",
            "4%",
            "1",
            "1",
            "1/5",
            "4/450",
            "0/20",
            "188.3%",
            "2%",
        )
        self.assertEqual(parse_imbuing_confirmation(lines), (188.3, 2.0))
        self.assertIsNone(parse_imbuing_confirmation(lines[:8]))
        self.assertEqual(calibration_button(188.3), SET_MAXIMUM_INTENSITY_BUTTON)
        self.assertEqual(calibration_button(90.0), INCREASE_INTENSITY_BUTTON)
        self.assertEqual(calibration_button(61.7), DECREASE_INTENSITY_BUTTON)
        self.assertEqual(calibration_button(10.0), SET_MINIMUM_INTENSITY_BUTTON)
        self.assertEqual(calibration_button(72.0), IMBUE_ITEM_BUTTON)

    def test_maps_property_buttons_from_visible_gump_labels(self):
        """Resolve property return IDs by the text and button row coordinates."""
        from packages.client import gumps

        self.stealth_mock.GetGumpFullLines.return_value = [
            (
                "XmfHTMLGumpColor: X Y Width Height ClilocID Background scrollbar "
                "Hue Page ElemNum ClilocText"
            ),
            (
                "20:        295  270  150  18  1079702  0  0  32767  0  45  "
                "Reflect Physical Damage"
            ),
        ]
        self.stealth_mock.GetGumpButtonsDescription.return_value = [
            "GumpButtons: X Y Released_ID Pressed_ID Quit Page_ID Return_value Page",
            "17:        250  270  4005  4007  1  0  10139  0  44",
        ]
        self.assertEqual(gumps.button_for_label(0, "Reflect Physical Damage"), 10139)

    def test_selects_tier_and_materials_by_skill(self):
        """Daggers cover 23.4-80, then plates with one and two full resists."""
        from packages.crafting.imbuing import (
            IMBUING_TIERS,
            imbuing_requirements,
            imbuing_tier,
        )

        self.assertIsNone(imbuing_tier(23.3))
        for skill, index in ((23.4, 0), (79.9, 0), (80.0, 1), (109.9, 1), (110.0, 2)):
            self.assertEqual(imbuing_tier(skill), IMBUING_TIERS[index])
        self.assertIsNone(imbuing_tier(120.0))
        for skill, items in (
            (20.0, [0x2DB2, 0x0F15]),
            (40.0, [0x2DB1, 0x0F25]),
            (66.4, [0x2DB1, 0x0F25, 0x5746]),
            (85.0, [0x2DB1, 0x0F15]),
            (105.0, [0x2DB1, 0x0F15, 0x5749]),
        ):
            with self.subTest(skill=skill):
                self.assertEqual([i for i, _ in imbuing_requirements(skill)], items)

    def test_hit_dispel_values_can_gain_at_each_skill(self):
        """Use 8% as the alternate until ServUO rolls gains for 50%."""
        from packages.crafting.imbuing import hit_dispel_target

        for skill, high in ((23.4, 8), (61.5, 8), (61.6, 50), (79.9, 50)):
            for current, target in ((None, high), (7.0, high), (high, 7)):
                with self.subTest(skill=skill, current=current):
                    self.assertEqual(hit_dispel_target(current, skill), target)

    def test_fresh_tier_items_need_the_right_properties(self):
        """Reject used items, and plates without the tier's exact preparation."""
        from packages.crafting.imbuing import IMBUING_TIERS, is_fresh_tier_item

        dagger, one, two = IMBUING_TIERS
        full = {1060448: ("22",), 1060447: ("2",)}
        for tier, lines, expected in (
            (dagger, {1023922: ()}, True),
            (dagger, {1023922: (), 1060401: ("7",)}, True),
            (dagger, {1023922: (), 1060417: ("50",)}, False),
            (dagger, {1023922: (), 1080418: ()}, False),
            (one, full, True),
            (two, full, False),
            (two, {**full, 1060447: ("17",)}, True),
            (one, {**full, 1060447: ("17",)}, False),
            (one, {**full, 1060448: ("7",)}, False),
            (one, {**full, 1080418: ()}, False),
        ):
            with self.subTest(tier=tier.item_name, lines=lines), \
                    patch("packages.crafting.imbuing.tooltip", return_value=lines):
                self.assertEqual(is_fresh_tier_item(0xD2, tier), expected)

    def test_prefers_clean_daggers_for_hit_dispel(self):
        """Use a dagger with another property only when no clean one is left."""
        from packages.crafting.imbuing import imbuing_tier

        self.tooltips[0xD2] = [*PLAIN, {"Cliloc_ID": 1060401, "Params": ["7"]}]
        with patch(
            "packages.crafting.imbuing.inventory.find_ids",
            return_value=[0xD1, 0xD2, 0xD3],
        ):
            find = self.trainer._find_fresh_tier_item
            self.assertEqual(find(0xAAAA, imbuing_tier(66.4)), 0xD3)
            self.trainer._used_items = {0xD3}
            self.assertEqual(find(0xAAAA, imbuing_tier(66.4)), 0xD2)

    def test_reads_confirmation_with_a_special_ingredient(self):
        """Above 90% intensity ServUO adds a label before the counters."""
        from packages.crafting.imbuing import (
            parse_imbuing_confirmation,
            parse_times_imbued,
        )

        lines = (
            "1.0x", "100%", "5", "10", "10", "1/5", "100/450", "3/20",
            "61.7%", "50%", ">", "<",
        )
        self.assertEqual(parse_imbuing_confirmation(lines), (61.7, 50.0))
        self.assertEqual(parse_times_imbued(lines), 3)

    def test_stops_when_a_tier_property_caps_above_the_target_chance(self):
        """Other tiers still need a chance inside the gain window."""
        self.trainer._effective = 85.0
        self.stealth_mock.GetGumpFullLines.return_value = [
            "IMBUING CONFIRMATION",
            "Property: Reflect Physical Damage",
        ]
        self.stealth_mock.GetGumpTextLines.return_value = [
            "1.0x", "100%", "5", "10", "10", "1/5", "100/450", "0/20", "87.7%", "15%"
        ]
        self.trainer.perform_skill()
        self.assertTrue(self.trainer._stop_event.is_set())
        self.assertIn("more existing properties", self.trainer._stop_detail)
        self.assertEqual(self._buttons(), [])

    def test_configures_hit_dispel_from_the_main_menu(self):
        """Select the known mid tier property and target one fresh dagger."""
        from packages.crafting import Imbuing

        trainer = Imbuing(_make_mock_events()[0])
        trainer._effective = 66.4
        trainer._stop_event.wait = MagicMock(return_value=False)
        trainer._fetch_tier_item = MagicMock(return_value=0xD2)
        self.stealth_mock.GetGumpsCount.return_value = 1

        trainer.perform_skill()
        self.assertEqual(trainer._configuration_state, "menu")

        self.stealth_mock.GetGumpFullLines.return_value = [
            "IMBUING MENU",
            "Imbue Item - Adds or modifies an item property on an item",
        ]
        trainer.perform_skill()
        self.assertEqual(self._buttons(), [10005])

        self.stealth_mock.GetGumpFullLines.return_value = [
            "IMBUING MENU",
            "CATEGORIES",
            "Hit Effects",
        ]
        trainer.perform_skill()
        self.assertEqual(self._buttons(), [10005, 10007])

        self.stealth_mock.GetGumpFullLines.return_value = [
            "IMBUING MENU",
            "Hit Effects",
            "Hit Dispel",
        ]
        trainer.perform_skill()
        self.assertEqual(self._buttons(), [10005, 10007, 10139])
        self.assertEqual(self._targets(), [0xD2])
        self.assertEqual(trainer._configuration_state, "confirmation")

        self.stealth_mock.GetGumpFullLines.return_value = [
            "IMBUING CONFIRMATION",
            "Property: Hit Dispel",
        ]
        self.stealth_mock.GetGumpTextLines.return_value = [
            "1.0x", "4%", "1", "1", "1/5", "4/450", "0/20", "55%", "50%"
        ]
        trainer.perform_skill()
        self.assertEqual(self._buttons(), [10005, 10007, 10139, 10100])
        self.assertIsNone(trainer._configuration_state)
        self.assertEqual(trainer._current_item, 0xD2)

    def test_switches_item_after_twenty_successes(self):
        """Each dagger gets one targeted imbue and 19 repeats, then training stops."""
        for _ in range(40):
            self.trainer.perform_skill()
        self.assertEqual(self._buttons(), ([10008] + [10006] * 19) * 2)
        self.assertEqual(self._targets(), [0xD2, 0xD3])
        self.assertFalse(self.trainer._stop_event.is_set())

        self.trainer.perform_skill()
        self.assertEqual(len(self._buttons()), 40)
        self.assertIn("no fresh plain dagger", self.trainer._stop_detail)

    def test_failures_do_not_use_up_an_item(self):
        """ServUO counts only successful imbues."""
        self.stealth_mock.GetGumpFullLines.return_value = [
            "You attempt to imbue the item, but fail."
        ]
        for _ in range(25):
            self.trainer.perform_skill()
        self.assertEqual(self._targets(), [0xD2])

    def test_skips_imbued_and_already_targeted_daggers(self):
        """Do not reuse an item with Hit Dispel already attached."""
        self.tooltips = {
            0xD1: IMBUED,
            0xD2: [*PLAIN, {"Cliloc_ID": 1060417}],
            0xD3: [],
        }
        self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10006])
        self.assertEqual(self._targets(), [])

    def test_missing_cursor_retries_the_switch(self):
        """A lost cursor must not count as an imbue on the new dagger."""
        self.stealth_mock.GetGumpFullLines.return_value = []
        self.stealth_mock.WaitForTarget.return_value = False
        self.trainer.perform_skill()
        self.stealth_mock.WaitForTarget.return_value = True
        self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10008, 10008])
        self.assertEqual(self._targets(), [0xD2])
        self.assertEqual(self.trainer._craft_stats.blocked, 1)

    def test_late_menu_does_not_skip_the_switch(self):
        """Keep the pending switch when the Imbuing menu has not opened yet."""
        self.stealth_mock.GetGumpsCount.return_value = 0
        self.trainer.perform_skill()
        self.stealth_mock.GetGumpsCount.return_value = 1
        self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10008])
        self.assertEqual(self._targets(), [0xD2])

    def test_fetches_dagger_from_resource_container(self):
        """Take one dagger when the backpack holds no plain one."""
        self.trainer._resource_container_id = 0xCAFE
        with patch.object(self.trainer, "_find_plain_dagger", side_effect=[0, 0xD2]), \
                patch(
                    "packages.crafting.imbuing.inventory.move_stack", return_value=True
                ) as move:
            self.trainer.perform_skill()
        self.assertEqual(move.call_args.args, (0xD2, 1, 0xAAAA))
        self.assertEqual(self._targets(), [0xD2])

    def test_stashes_a_finished_item_before_rotating(self):
        """Move a 20-success item out of the backpack before selecting the next."""
        self.trainer._resource_container_id = 0xCAFE
        self.trainer._item_started = True
        self.trainer._current_item = 0xD2
        self.trainer._craft_stats.attempts = 20
        self.trainer._craft_stats.successes = 20
        with patch(
                    "packages.crafting.imbuing.inventory.move_stack", return_value=True
                ) as move, \
                patch.object(self.trainer, "_fetch_dagger", return_value=0xD3):
            self.trainer.perform_skill()
        self.assertEqual(move.call_args.args[:3], (0xD2, 1, 0xCAFE))
        self.assertEqual(self._targets(), [0xD3])

    def test_stashes_the_old_tier_item_when_skill_crosses_a_band(self):
        """Do not leave the previous tier target in the backpack at a boundary."""
        from packages.crafting.imbuing import imbuing_tier

        self.trainer._resource_container_id = 0xCAFE
        self.trainer._effective = 80.0
        self.trainer._configured_tier = imbuing_tier(79.9)
        self.trainer._item_started = True
        self.trainer._current_item = 0xD2
        self.trainer._item_baseline = -20
        with patch(
                    "packages.crafting.imbuing.inventory.move_stack", return_value=True
                ) as move, \
                patch.object(
                    self.trainer, "_configure_current_tier", return_value=True
                ) as configure:
            self.trainer.perform_skill()
        self.assertEqual(move.call_args.args[:3], (0xD2, 1, 0xCAFE))
        configure.assert_called_once_with(imbuing_tier(80.0))
        self.assertFalse(self.trainer._item_started)

    def test_refusals_stop_with_a_reason(self):
        """Repeating these attempts cannot succeed."""
        from packages.crafting import Imbuing

        for message, reason in (
            ("You haven't imbued anything yet!", "nothing to repeat"),
            ("You must be near a soulforge to imbue an item.", "soulforge"),
            (
                "You cannot imbue this item with any more item properties.",
                "cannot take the property",
            ),
        ):
            with self.subTest(message=message):
                trainer = Imbuing(_make_mock_events()[0])
                trainer._effective = 20.0
                trainer._stop_event.wait = MagicMock(return_value=False)
                self.stealth_mock.GetGumpFullLines.return_value = [message]
                trainer.perform_skill()
                self.assertTrue(trainer._stop_event.is_set())
                self.assertIn(reason, trainer._stop_detail)

    def test_refill_balances_essence_and_citrines(self):
        """A large essence stock must not crowd out the citrines."""
        self.trainer._resource_container_id = 0xCAFE
        stock = {0x2DB2: 500, 0x0F15: 30}
        amounts = self.trainer._RESOURCE_AMOUNTS
        needs = self.trainer._batch_requirements(amounts, stock, set(), 1000)
        self.assertEqual(
            needs, {frozenset((0x2DB2,)): 30, frozenset((0x0F15,)): 30}
        )

    def test_shortage_moves_both_materials(self):
        """Run the hue-filtered search through the shared refill."""
        self.trainer._resource_container_id = 0xCAFE
        self.trainer._effective = 66.4
        current = []

        def _find(graphic, _hue, container, _nested):
            current[:] = [graphic, container]
            return 1

        client = self.stealth_mock
        client.FindTypeEx.side_effect = _find
        client.GetFindedList.side_effect = lambda: [current[0]]
        client.GetType.side_effect = lambda serial: serial
        client.GetQuantity.return_value = 20
        held = {0x2DB1: 0, 0x0F25: 0, 0x5746: 0}
        client.FindFullQuantity.side_effect = lambda: held[current[0]]

        def _move(serial, amount, *_):
            held[serial] += amount
            return True

        client.MoveItem.side_effect = _move
        self.trainer._request_materials(None)
        # One 50% imbue costs 5 Residue, 10 Amber and 10 Slith Tongues.
        self.assertEqual(held, {0x2DB1: 10, 0x0F25: 20, 0x5746: 20})
        self.assertFalse(self.trainer._stop_event.is_set())


class HitDispelTests(TrainerTestCase):
    """Run the property tiers against a small model of ServUO's Imbuing gumps."""

    def setUp(self):
        """Keep one imbued and one clean dagger at hand, and one in storage."""
        super().setUp()
        from packages.crafting import Imbuing

        emit, self.elements = _make_mock_events()
        self.trainer = Imbuing(emit)
        self.trainer._effective = 66.4
        self.trainer._stop_event.wait = MagicMock(return_value=False)
        self.trainer._resource_container_id = 0xCAFE
        self.parents = {0xD1: 0xAAAA, 0xD2: 0xAAAA, 0xD3: 0xCAFE}
        self.counts = {0xD1: 4, 0xD2: 0, 0xD3: 0}
        self.values = {0xD1: 50}
        self.page, self.item, self.value = "", 0, 0
        self.stale_labels = []
        self.journal = []
        self.results = None
        self.plates = set()
        self.imbues = []
        client = self.stealth_mock
        client.GetGumpsCount.side_effect = lambda: int(bool(self.page))
        client.GetGumpFullLines.side_effect = lambda _: [self.page]
        client.GetGumpTextLines.side_effect = lambda _: self._labels()
        client.NumGumpButton.side_effect = self._press
        client.UseSkill.side_effect = lambda _: self._show("Imbue Item")
        client.TargetToObject.side_effect = self._target
        client.MoveItem.side_effect = self._move
        for mock in (
            client.GetGumpsCount,
            client.GetGumpFullLines,
            client.GetGumpTextLines,
            client.NumGumpButton,
            client.UseSkill,
            client.TargetToObject,
            client.MoveItem,
        ):
            self.addCleanup(setattr, mock, "side_effect", None)
        for target, replacement in (
            ("packages.crafting.unravel.GetTooltipRec", self._tooltip),
            ("packages.client.inventory.find_ids", self._find),
            ("packages.crafting.imbuing.inventory.move_stack", self._move),
            (
                "packages.crafting.imbuing.journal.lines_since",
                lambda _: list(self.journal),
            ),
        ):
            patcher = patch(target, side_effect=replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _show(self, page):
        self.page = page
        self.stale_labels = []

    def _refresh(self, value):
        """Stealth appends the refreshed text after the previous value's text."""
        self.stale_labels = self._labels()
        self.value = value

    def _find(self, container, graphics=None, **_):
        wants_plate = graphics is not None and 0x2777 in graphics
        return tuple(
            serial
            for serial, parent in self.parents.items()
            if parent == container
            and (graphics is None or (serial in self.plates) == wants_plate)
        )

    def _move(self, serial, _amount, destination, *_, **__):
        self.parents[serial] = destination
        return True

    def _tooltip(self, serial):
        lines = list(PLAIN if serial in self.counts else ())
        if serial in self.plates:
            lines = list(PLATE)
        if self.counts.get(serial):
            lines.append({"Cliloc_ID": 1080418})
        if serial in self.values:
            code = 1060442 if serial in self.plates else 1060417
            lines.append(
                {"Cliloc_ID": code, "Params": [str(self.values[serial])]}
            )
        return lines

    def _labels(self):
        if self.page != "IMBUING CONFIRMATION":
            return []
        chance = "61.7%"
        if self.item in self.plates:
            from scripts.audit_training_plans import _imbuing_chance

            # Like ServUO's gump, also count the value about to be replaced.
            attached = self.values.get(self.item, 0)
            weight = 100 + int(self.value * 100 / 15) + int(attached * 100 / 15)
            chance = f"{_imbuing_chance(self.trainer._effective, weight):.1f}%"
        special = ["10"] if self.value == 50 else []
        return [
            *self.stale_labels,
            "1.0x", f"{self.value * 2}%", "1", "1", *special, "1/5", "9/450",
            f"{self.counts[self.item]}/20", chance, f"{self.value}%", ">", "<",
        ]

    def _target(self, serial):
        self.item = serial
        self._show("Imbuing Menu Categories")

    def _press(self, _index, button):
        if button == 10007:
            self._show("Categories Hit Dispel")
        elif button == 10139:
            self.value = 2
            self._show("IMBUING CONFIRMATION")
        elif button == 10003:
            # ServUO lists the property for armor under Misc., not Resists.
            self._show("Categories Reflect Physical Damage Night Sight Luck")
        elif button == 10004:
            self._show("Categories Physical Resist Fire Resist")
        elif button == 10119:
            self.value = 1
            self._show("IMBUING CONFIRMATION")
        elif button == 10006:
            self._imbue()
        elif button == 10056:
            self._refresh(15 if self.item in self.plates else 50)
        elif button == 10053:
            self._refresh(1)
        elif button == 10051:
            self._refresh(self.value - 1)
        elif button == 10052:
            self._refresh(max(1, self.value - 10))
        elif button == 10054:
            self._refresh(self.value + 1)
        elif button == 10099:
            self._show("Imbuing Menu Categories")
        elif button == 10100:
            self._imbue()
        return True

    def _imbue(self):
        result = next(self.results) if self.results else SUCCESS
        self.imbues.append((self.item, self.value))
        self.journal[:] = [result]
        if result == SUCCESS:
            self.counts[self.item] += 1
            self.values[self.item] = self.value
        self._show("Imbue Item")

    def _run(self, imbues):
        for _ in range(imbues * 12):
            if len(self.imbues) >= imbues or self.trainer._stop_event.is_set():
                return
            self.trainer.perform_skill()

    def test_reads_the_newest_values_after_an_in_place_refresh(self):
        """Parse the text pool Stealth returned after changing 2% to 50%."""
        from packages.crafting.imbuing import (
            parse_imbuing_confirmation,
            parse_times_imbued,
        )

        arrows = (*">>>>>>", *"<<<<<<")
        first = ("1.0x", "4%", "1", "1", "1/5", "4/450", "0/20", "189.5%", "2%")
        second = (
            "1.0x", "100%", "5", "10", "10", "1/5", "100/450", "1/20", "62.9%", "50%",
        )
        lines = (*first, *arrows, *second, *arrows)
        self.assertEqual(parse_imbuing_confirmation(lines), (62.9, 50.0))
        self.assertEqual(parse_times_imbued(lines), 1)

    def test_alternates_values_for_twenty_successes_per_dagger(self):
        """Skip the imbued dagger, restock after 20, then stop without spares."""
        self._run(41)
        cycle = [50, 7] * 10
        self.assertEqual(
            self.imbues, [(s, v) for s in (0xD2, 0xD3) for v in cycle]
        )
        self.assertEqual(self.counts, {0xD1: 4, 0xD2: 20, 0xD3: 20})
        self.assertEqual(self.parents[0xD2], 0xCAFE)
        self.assertIn("no fresh Dagger", self.trainer._stop_detail)

    def _stock_plates(self, *serials, skill):
        self.trainer._effective = skill
        self.plates.update(serials)
        self.counts.update(dict.fromkeys(serials, 0))
        self.parents.update(dict.fromkeys(serials, 0xCAFE))

    def test_tunes_each_plate_once_then_repeats(self):
        """Pick a value in the chance window, and tune again on the next plate."""
        self._stock_plates(0xE1, 0xE2, skill=90.0)
        self._run(20)
        self.trainer._effective = 100.0
        self._run(40)
        self.assertEqual(self.trainer._stop_detail or "", "")
        self.assertEqual([s for s, _ in self.imbues], [0xE1] * 20 + [0xE2] * 20)
        first, second = (
            {value for serial, value in self.imbues if serial == plate}
            for plate in (0xE1, 0xE2)
        )
        self.assertEqual((len(first), len(second)), (1, 1))
        self.assertLess(first.pop(), second.pop())

    def _statuses(self):
        update = self.elements["status_bar"].Update
        return [call.args[0] for call in update.call_args_list]

    def test_status_describes_each_plate_step(self):
        """Name the property, value and goal, and keep repeats up to date."""
        self._stock_plates(0xE1, skill=90.0)
        self._run(3)
        statuses = self._statuses()
        self.assertTrue(
            any("raising the value to reach 65–80%" in text for text in statuses)
        )
        self.assertRegex(
            statuses[-1],
            r"^Imbuing: Reflect Physical Damage \d+% on jingasa, "
            r"about \d+% success · 2/20 imbues done$",
        )

    def test_status_names_the_hit_dispel_change(self):
        """Show the value being applied and the one it replaces."""
        self.stealth_mock.GetType.side_effect = lambda _: 0x0F52
        self.addCleanup(setattr, self.stealth_mock.GetType, "side_effect", None)
        self._run(2)
        statuses = self._statuses()
        self.assertIn(
            "Imbuing: changing the dagger's next Hit Dispel value from 2% to 50%"
            " · 0/20 imbues done",
            statuses,
        )
        self.assertEqual(
            statuses[-1],
            "Imbuing: Hit Dispel 7% on dagger, replacing 50% · 1/20 imbues done",
        )

    def test_retunes_a_plate_as_skill_raises_its_chance(self):
        """Keep the real roll in the window although the gump understates it."""
        from scripts.audit_training_plans import _imbuing_chance

        self._stock_plates(0xE1, skill=90.0)
        chances = []
        while len(self.imbues) < 20 and not self.trainer._stop_event.is_set():
            before = len(self.imbues)
            self._run(before + 1)
            value = self.imbues[-1][1]
            weight = 100 + int(value * 100 / 15)
            chances.append(_imbuing_chance(self.trainer._effective, weight))
            self.trainer._effective += 0.4
        self.assertEqual({serial for serial, _ in self.imbues}, {0xE1})
        self.assertEqual(len(self.imbues), 20)
        self.assertGreater(len({value for _, value in self.imbues}), 1)
        self.assertGreaterEqual(min(chances), 65)
        self.assertLessEqual(max(chances), 80.1)

    def test_finishes_a_plate_that_became_too_easy(self):
        """At the maximum value, use the remaining imbues instead of stopping."""
        self._stock_plates(0xE1, skill=109.0)
        self._run(5)
        self.trainer._effective = 114.0
        self._run(20)
        self.assertFalse(self.trainer._stop_event.is_set())
        self.assertEqual(len(self.imbues), 20)
        self.assertEqual(self.imbues[-1], (0xE1, 15))

    def test_missing_plates_fall_back_to_daggers(self):
        """Keep training, and return to plates once some are available."""
        self._stock_plates(skill=85.0)
        self._run(1)
        self.assertEqual(self.imbues[0][0], 0xD2)
        self._stock_plates(0xE1, skill=85.0)
        self._run(21)
        self.assertEqual([s for s, _ in self.imbues], [0xD2] * 20 + [0xE1])

    def test_shortage_keeps_the_prepared_plate(self):
        """A plate that was not imbued must be used again after the refill."""
        self._stock_plates(0xE1, 0xE2, skill=90.0)
        self.results = iter(("not enough resources", SUCCESS))
        with patch.object(
                    self.trainer._gump,
                    "has_resource_shortage",
                    side_effect=lambda text: "enough" in text,
                ), \
                patch.object(self.trainer, "_refill_resources", return_value=25):
            self._run(2)
        self.assertEqual([s for s, _ in self.imbues], [0xE1, 0xE1])

    def test_low_skill_alternates_seven_and_eight(self):
        """A 50% imbue cannot gain yet, so stay with the cheap values."""
        self.trainer._effective = 45.0
        self._run(4)
        self.assertEqual([v for _, v in self.imbues], [8, 7, 8, 7])

    def test_failures_repeat_the_value_and_keep_the_dagger(self):
        """Only a success changes the value or counts toward the limit."""
        fail = "You attempt to imbue the item, but fail."
        self.results = iter((fail, SUCCESS, fail, fail, SUCCESS, SUCCESS))
        self._run(6)
        self.assertEqual([v for _, v in self.imbues], [50, 50, 7, 7, 7, 50])
        self.assertEqual({s for s, _ in self.imbues}, {0xD2})
        self.assertEqual(self.counts[0xD2], 3)

    def test_stale_tooltip_does_not_repeat_a_value(self):
        """Use the confirmed imbue while Stealth still shows the old tooltip."""
        self._run(1)
        self.values[0xD2] = 7
        self._run(2)
        self.assertEqual([v for _, v in self.imbues], [50, 7])

    def test_shortage_refills_and_keeps_the_dagger(self):
        """A missing ingredient must not retire a dagger that was not imbued."""
        shortage = "You do not have enough resources to imbue this item."
        self.results = iter((shortage, SUCCESS))
        gump = self.trainer._gump
        with patch.object(
                    gump, "has_resource_shortage", side_effect=lambda t: "enough" in t
                ), \
                patch.object(
                    self.trainer, "_refill_resources", return_value=25
                ) as refill:
            self._run(2)
        self.assertEqual(self.imbues, [(0xD2, 50), (0xD2, 50)])
        refill.assert_called_once_with(
            (0x2DB1, 0x0F25, 0x5746), ((0x2DB1, 5), (0x0F25, 10), (0x5746, 10))
        )

    def test_missing_page_restarts_then_stops(self):
        """A gump that never opens must not leave the session waiting."""
        self.stealth_mock.TargetToObject.side_effect = None
        for _ in range(60):
            if self.trainer._stop_event.is_set():
                break
            self.trainer.perform_skill()
        self.assertIn("category gump did not open", self.trainer._stop_detail)
        self.assertEqual(self.imbues, [])

    def test_missing_page_reports_the_server_reason(self):
        """Show why the server refused the target."""
        self.stealth_mock.TargetToObject.side_effect = None
        self.journal = ["You must be near a soulforge to imbue an item."]
        for _ in range(12):
            self.trainer.perform_skill()
        self.assertIn("soulforge", self.trainer._stop_detail)

    def test_navigation_uses_a_short_wait(self):
        """Only an imbue needs the full cooldown."""
        self.assertEqual(self.trainer._cooldown_seconds(), 3.0)
        self.trainer.perform_skill()
        self.assertEqual(self.trainer._cooldown_seconds(), 0.5)
        self._run(1)
        self.assertEqual(self.trainer._cooldown_seconds(), 3.0)


class UnravelTests(TrainerTestCase):
    """Unravel a dedicated bag against a small simulated inventory."""

    def setUp(self):
        """Hold five used daggers, one empty bag and one exceptional dagger."""
        super().setUp()
        from packages.crafting import Imbuing

        self.trainer = Imbuing(_make_mock_events()[0])
        self.trainer._effective = 20.0
        self.trainer._stop_event.wait = MagicMock(return_value=False)
        self.trainer._resource_container_id = 0xCAFE
        self.bag = 0xBA6
        self.tooltips = {serial: USED for serial in range(1, 6)}
        self.tooltips[6] = EXCEPTIONAL
        self.parents = {**dict.fromkeys(range(1, 6), 0xAAAA), 6: 0xCAFE}
        self.graphics = {**dict.fromkeys(range(1, 7), 0x0F52), self.bag: 0x0E76}
        self.parents[self.bag] = 0xAAAA
        self.reported = None
        self.menu = ""
        client = self.stealth_mock
        client.GetType.side_effect = lambda serial: self.graphics.get(serial, 0)
        client.GetParent.side_effect = lambda serial: self.parents.get(serial, 0)
        client.GetGumpsCount.return_value = 1
        client.GetGumpFullLines.side_effect = lambda _: [self.menu]
        self.addCleanup(setattr, client.GetGumpFullLines, "side_effect", None)
        client.MoveItem.side_effect = self._move
        client.NumGumpButton.side_effect = self._press
        self.addCleanup(setattr, client.NumGumpButton, "side_effect", None)
        for target, replacement in (
            ("packages.crafting.unravel.GetTooltipRec", self._tooltip),
            ("packages.client.inventory.find_ids", self._find),
        ):
            patcher = patch(target, side_effect=replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _inside(self, serial, container):
        while serial in self.parents:
            serial = self.parents[serial]
            if serial == container:
                return True
        return False

    def _find(self, container, graphics=None, **_):
        return tuple(
            serial
            for serial in self.parents
            if self._inside(serial, container)
            and (graphics is None or self.graphics[serial] in graphics)
        )

    def _tooltip(self, serial):
        if serial == self.bag:
            count = self.reported
            if count is None:
                count = len(self._find(self.bag))
            return [{"Cliloc_ID": 1073841, "Params": [str(count), "125", "0"]}]
        return self.tooltips.get(serial, [])

    def _move(self, serial, _amount, destination, *_):
        self.parents[serial] = destination
        return True

    def _press(self, _index, button):
        if button == 10011:
            self.menu = "Unravel Magic Item Confirmation"
        elif button == 1:
            self.menu = ""
            for serial in self._find(self.bag)[:4]:
                del self.parents[serial]
        return True

    def _buttons(self):
        return [c.args[1] for c in self.stealth_mock.NumGumpButton.call_args_list]

    def test_unravels_used_and_exceptional_daggers_together(self):
        """One menu action checks every dagger and failures stay for a retry."""
        self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10011, 1])
        self.stealth_mock.TargetToObject.assert_called_once_with(self.bag)
        self.assertEqual(self._find(self.bag), (5, 6))
        self.assertEqual(self.trainer._unravel_misses, 0)
        self.assertEqual(self.trainer._craft_stats.attempts, 0)

    def test_waits_for_a_batch(self):
        """Do not spend a tick on a few daggers while imbuing can continue."""
        for serial in (4, 5):
            del self.parents[serial]
        self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10006])

    def test_repeats_until_the_bag_is_empty(self):
        """Finish even one leftover, including after a pass with no success."""
        results = iter((3, 0, 2, 0, 1))

        def _press(_index, button):
            if button == 10011:
                self.menu = "Unravel Magic Item Confirmation"
            elif button == 1:
                self.menu = ""
                for serial in self._find(self.bag)[: next(results)]:
                    del self.parents[serial]
            return True

        self.stealth_mock.NumGumpButton.side_effect = _press
        for remaining in (3, 3, 1, 1, 0):
            self.trainer.perform_skill()
            self.assertEqual(len(self._find(self.bag)), remaining)
        self.assertEqual(self._buttons(), [10011, 1] * 5)
        self.trainer.perform_skill()
        self.assertEqual(self._buttons()[-1], 10006)

    def test_failed_passes_do_not_disable_unravel(self):
        """A long run of failed checks is bad luck, not a broken menu."""

        def _press(_index, button):
            self.menu = "Unravel Magic Item Confirmation" if button == 10011 else ""
            return True

        self.stealth_mock.NumGumpButton.side_effect = _press
        for _ in range(12):
            self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10011, 1] * 12)

    def test_finishes_leftovers_from_an_earlier_session(self):
        """Unravel a single dagger already in the bag at the start."""
        for serial in range(2, 7):
            del self.parents[serial]
        self.parents[1] = self.bag
        self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10011, 1])
        self.assertEqual(self._find(self.bag), ())

    def test_unravels_only_while_it_can_raise_skill(self):
        """ServUO's low-weight check stops giving gains at 45 skill."""
        self.parents[1] = self.bag
        for skill, expected in ((45.0, []), (66.4, []), (44.9, [10011, 1])):
            with self.subTest(skill=skill):
                self.trainer._effective = skill
                self.assertEqual(self.trainer._try_unravel(0, 1), bool(expected))
                self.assertEqual(self._buttons(), expected)

    def test_rejects_unsafe_bags(self):
        """Never target a bag with other items or contents we cannot see."""
        self.parents[9] = self.bag
        for graphic, lines, reported in (
            (0x13B9, PLAIN, None),
            (0x0F52, [*USED, {"Cliloc_ID": 1060436, "Params": ["100"]}], None),
            (0x0F52, USED, 7),
        ):
            with self.subTest(graphic=graphic, reported=reported):
                self.graphics[9], self.tooltips[9] = graphic, lines
                self.reported = reported
                self.stealth_mock.NumGumpButton.reset_mock()
                self.trainer._next_bag_check = 0.0
                self.assertFalse(self.trainer._try_unravel(0, 1))
                self.assertEqual(self._buttons(), [])
                self.assertEqual(self.parents[1], 0xAAAA)

    def test_leaves_personal_backpack_daggers_alone(self):
        """Only 1% imbued leftovers are taken from the backpack itself."""
        self.tooltips[1] = EXCEPTIONAL
        self.tooltips[2] = [*IMBUED, {"Cliloc_ID": 1060401, "Params": ["50"]}]
        self.assertEqual(self.trainer._unravel_supplies(self.bag, 3), [4, 5, 6])

    def test_accepts_any_imbued_damage_from_supplies(self):
        """Stored or just-used imbued daggers qualify at any damage value."""
        imbued = [*IMBUED, {"Cliloc_ID": 1060401, "Params": ["20"]}]
        self.tooltips[1] = self.tooltips[2] = self.tooltips[6] = imbued
        self.trainer._used_items = {1}
        self.assertEqual(self.trainer._unravel_supplies(self.bag, 3), [1, 4, 5, 6])

    def test_missing_confirmation_falls_back_to_imbuing(self):
        """A failing Unravel must not block training forever."""
        self.stealth_mock.NumGumpButton.side_effect = None
        for _ in range(8):
            self.trainer.perform_skill()
        self.assertNotIn(1, self._buttons())
        self.trainer.perform_skill()
        self.assertEqual(self._buttons()[-1], 10006)

    def test_effective_120_below_cap_stops_instead_of_legacy_fallback(self):
        """Effective 120+ with base below cap stops instead of using Essence."""
        self.trainer._effective = 120.0
        self.trainer._current = 115.0
        self.trainer._cap = 120.0
        self.trainer.perform_skill()
        self.assertTrue(self.trainer._stop_event.is_set())
        self.assertEqual(self._buttons(), [])
        self.assertIn("120.0", self.trainer._stop_detail)

    def test_cancels_unravel_if_unsafe_item_added_before_confirm(self):
        """Cancel the confirm gump if an unrelated item enters the bag mid-flow."""

        def _press(_index, button):
            if button == 10011:
                self.menu = "Unravel Magic Item Confirmation"
                self.parents[99] = self.bag
                self.graphics[99] = 0x13B9
                self.tooltips[99] = PLAIN
            elif button == 0:
                self.menu = ""
            return True

        self.stealth_mock.NumGumpButton.side_effect = _press
        self.trainer.perform_skill()
        self.assertEqual(self._buttons(), [10011, 0])
        self.assertIn(99, self.parents)
        self.assertIn(1, self.parents)

    def test_disables_unravel_after_repeated_zero_removal_passes(self):
        """Repeated accepted passes that remove nothing eventually fall back."""
        from packages.crafting.unravel import UNRAVEL_EMPTY_LIMIT

        def _press(_index, button):
            if button == 10011:
                self.menu = "Unravel Magic Item Confirmation"
            elif button == 1:
                self.menu = ""
            return True

        self.stealth_mock.NumGumpButton.side_effect = _press
        for _ in range(UNRAVEL_EMPTY_LIMIT):
            self.assertTrue(self.trainer._try_unravel(0, 1))
        self.assertFalse(self.trainer._try_unravel(0, 1))
