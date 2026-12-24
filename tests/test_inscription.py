"""Check mana recovery, supply planning and Inscription feedback."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window


class InscriptionTests(TrainerTestCase):
    """Run Inscription ticks against a simulated Stealth client."""

    def setUp(self):
        """Start at Clumsy with a usable pen."""
        super().setUp()
        from packages.crafting import Inscription

        window, self.elements = _make_mock_window()
        self.trainer = Inscription(window)
        self.trainer._effective = 0
        self.trainer._stop_event.wait = MagicMock(return_value=False)
        self.trainer._resource_container_id = 0xCAFE
        self.stealth_mock.GetType.return_value = 0x0FBF
        self.stealth_mock.GetGumpsCount.return_value = 1

    @patch("packages.crafting.trainer.monotonic", return_value=100)
    def test_meditation_then_resume(self, clock):
        """Wait through the next scroll cost and resume only at full mana."""
        client = self.stealth_mock
        trainer = self.trainer
        trainer._effective = 25
        client.Mana.return_value = 10
        trainer.perform_skill()
        clock.return_value += 3
        trainer.perform_skill()
        client.UseSkill.assert_called_once_with("Meditation")
        client.UseObject.assert_not_called()
        self.assertEqual(trainer._craft_stats.attempts, 0)
        with patch("packages.client.character.GetBuffBarInfo",
                   return_value=[{"Attribute_ID": 0x3F5}]):
            for mana in (11, 50, 99):
                clock.return_value += 12
                client.Mana.return_value = mana
                trainer.perform_skill()
        client.UseSkill.assert_called_once_with("Meditation")
        client.UseObject.assert_not_called()
        client.MoveItem.assert_not_called()
        client.Mana.return_value = 100
        with patch("packages.client.inventory.count_units", return_value=1):
            trainer.perform_skill()
        self.assertEqual(trainer._craft_stats.recipe, "Recall")
        self.assertEqual(trainer._craft_stats.attempts, 1)

    @patch("packages.crafting.trainer.monotonic", return_value=100)
    def test_interrupted_meditation_retries(self, clock):
        """Retry an interrupted trance even when one scroll would fit."""
        client = self.stealth_mock
        client.Mana.return_value = 1
        self.trainer.perform_skill()
        client.Mana.return_value = 15
        clock.return_value += 10
        self.trainer.perform_skill()
        self.assertEqual(client.UseSkill.call_count, 2)
        client.UseObject.assert_not_called()
        client.MoveItem.assert_not_called()

    def test_existing_meditation_is_respected(self):
        """Leave a manually started trance alone even above the scroll cost."""
        with patch(
            "packages.client.character.GetBuffBarInfo",
            return_value=[{"ClilocID1": 1075657}],
        ):
            self.trainer.perform_skill()
        self.stealth_mock.UseSkill.assert_not_called()
        self.stealth_mock.UseObject.assert_not_called()
        self.stealth_mock.MoveItem.assert_not_called()

    def test_unreachable_mana_cost(self):
        """Stop before pulling resources when Flamestrike cannot be made."""
        self.trainer._effective = 96.4
        self.stealth_mock.Mana.return_value = 30
        with patch("packages.client.character.max_mana", return_value=39):
            self.trainer.perform_skill()
        self.assertTrue(self.trainer._stop_event.is_set())
        self.stealth_mock.UseSkill.assert_not_called()
        self.stealth_mock.MoveItem.assert_not_called()

    def _silent_scroll(self):
        with patch("packages.client.inventory.count_units", return_value=1):
            self.trainer.perform_skill()
        self.assertEqual(self.trainer._craft_stats.fields()["craft_unconfirmed"], 1)

    @patch("packages.base.BaseSkillTrainer._wait_cooldown", return_value=True)
    def test_late_scroll_failure(self, cooldown):
        """Read delayed failure feedback before the next craft."""
        self._silent_scroll()
        self.stealth_mock.GetGumpFullLines.return_value = [
            "You fail to inscribe the scroll, and the scroll is ruined."
        ]
        self.assertTrue(self.trainer._wait_cooldown())
        stats = self.trainer._craft_stats.fields()
        self.assertEqual(stats["craft_failures"], 1)
        self.assertEqual(stats["craft_unconfirmed"], 0)

    @patch("packages.base.BaseSkillTrainer._wait_cooldown", return_value=True)
    def test_late_journal_success_and_product_count_once(self, cooldown):
        """Confirm a journal success once even with a late product."""
        self._silent_scroll()
        self.stealth_mock.GetGumpsCount.return_value = 0
        with patch("packages.client.journal.lines_since", return_value=[
            "You inscribe the spell and put the scroll in your backpack."
        ]):
            self.trainer._wait_cooldown()
        stats = self.trainer._craft_stats
        self.assertEqual(stats.successes, 1)
        stats.observe_product(self.trainer._last_output_types[0])
        self.assertEqual(stats.successes, 1)

    @patch("packages.base.BaseSkillTrainer._wait_cooldown", return_value=True)
    def test_product_before_late_feedback(self, cooldown):
        """Skip a second read when the product has already arrived."""
        self._silent_scroll()
        stats = self.trainer._craft_stats
        stats.observe_product(self.trainer._last_output_types[0])
        with patch("packages.client.journal.lines_since") as lines:
            self.trainer._wait_cooldown()
            lines.assert_not_called()
        self.assertEqual(stats.successes, 1)

    def test_refill_balanced_batch(self):
        """Use existing blood moss and limit scrolls to available nightshade."""
        client = self.stealth_mock
        stock = {0x0EF3: 500, 0x0F88: 8}
        client.GetFindedList.return_value = list(stock)
        client.GetType.side_effect = int
        client.GetQuantity.side_effect = stock.__getitem__
        with (
            patch("packages.client.inventory.count_units", return_value=0),
            patch("packages.crafting.resources.count_units",
                  side_effect=lambda bag, g: 10 if g == 0x0F7B else 0),
            patch("packages.crafting.resources.move_stack") as move,
        ):
            self.trainer.perform_skill()
        self.assertCountEqual(
            [c.args[:2] for c in move.call_args_list], [(0x0EF3, 8), (0x0F88, 8)]
        )
        self.assertFalse(self.trainer._stop_event.is_set())

    def test_missing_ingredient_stops_before_transfer(self):
        """Avoid repeated withdrawals when the source lacks nightshade."""
        with (
            patch("packages.client.inventory.count_units", return_value=0),
            patch("packages.crafting.resources.count_units", return_value=0),
            patch.object(self.trainer, "_source_quantities",
                         return_value={0x0EF3: 100, 0x0F7B: 100}),
        ):
            self.trainer.perform_skill()
        self.assertTrue(self.trainer._stop_event.is_set())
        self.stealth_mock.MoveItem.assert_not_called()
        status = self.elements["status_bar"].Update.call_args.args[0]
        self.assertIn("nightshade", status)

    def test_scroll_messages(self):
        """Recognize localized reagent notices, blank scrolls and missing spells."""
        gump = self.trainer._gump
        with patch("packages.client.gumps.localized_text",
                   side_effect=lambda key: "sem alho" if key == 1044363 else ""):
            self.assertTrue(gump.has_resource_shortage("sem alho"))
        self.assertTrue(gump.has_resource_shortage(
            "you do not have enough blank scrolls to make that."
        ))
        self.stealth_mock.GetGumpFullLines.return_value = ["You don't have that spell!"]
        with patch("packages.client.inventory.count_units", return_value=1):
            self.trainer.perform_skill()
        self.assertTrue(self.trainer._stop_event.is_set())
        self.assertEqual(self.trainer._craft_stats.blocked, 1)

    def test_long_mana_recovery_does_not_trip_idle_watchdog(self):
        """Recovering mana for more than 5 minutes must not stop Inscription."""
        now = [100.0]
        self.stealth_mock.Mana.return_value = 3
        self.stealth_mock.MaxMana.return_value = 120
        with patch("packages.crafting.trainer.monotonic", side_effect=lambda: now[0]):
            self.trainer.perform_skill()
            self.assertTrue(self.trainer._recovering_mana)
            now[0] += 360.0
            self.trainer.perform_skill()
        self.assertFalse(self.trainer._stop_event.is_set())
