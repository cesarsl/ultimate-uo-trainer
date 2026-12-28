"""Tests for core client helpers and BaseSkillTrainer lifecycle invariants."""

from unittest.mock import patch

from tests.trainer_support import TrainerTestCase, _make_mock_window


class ClientCoreTests(TrainerTestCase):
    """Verify ConnectionError propagation, journal matching and gump polling."""

    def test_connection_errors_propagate_from_client_helpers(self):
        """Client disconnects must not be swallowed as empty gumps/items/journal."""
        from packages.client import gumps, inventory, journal

        self.stealth_mock.GetGumpSerial.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            gumps.serial(0)
        self.stealth_mock.GetGumpSerial.side_effect = None

        self.stealth_mock.GetGumpTextLines.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            gumps.text_lines(0)
        self.stealth_mock.GetGumpTextLines.side_effect = None

        self.stealth_mock.GetGumpFullLines.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            gumps.text(0)
        with self.assertRaises(ConnectionError):
            gumps.button_for_label(0, "Make Last")
        self.stealth_mock.GetGumpFullLines.side_effect = None

        self.stealth_mock.GetClilocByID.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            gumps.localized_text(500209)
        self.stealth_mock.GetClilocByID.side_effect = None

        self.stealth_mock.HighJournal.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            journal.high_index()
        with self.assertRaises(ConnectionError):
            journal.lines_since(1)
        self.stealth_mock.HighJournal.side_effect = None

        self.stealth_mock.GetType.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            inventory.exists(0x1)
        with self.assertRaises(ConnectionError):
            inventory.matches(0x1, (0x1BD7,))
        with self.assertRaises(ConnectionError):
            list(inventory.stacks(0xAAAA, (0x1BD7,)))
        self.stealth_mock.GetType.side_effect = None

        self.stealth_mock.GetTooltipRec.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            inventory.tooltip_ids(0x1)
        with self.assertRaises(ConnectionError):
            inventory.weight(0x1)
        from packages.crafting import cartography, unravel

        with self.assertRaises(ConnectionError):
            cartography.level_four_map_state(0x1)
        with self.assertRaises(ConnectionError):
            unravel.tooltip(0x1)
        self.stealth_mock.GetTooltipRec.side_effect = None

        from packages.crafting.resources import ResourceRefill

        self.stealth_mock.GetParent.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            ResourceRefill._inside_backpack(0xCAFE)
        self.stealth_mock.GetParent.side_effect = None

    def test_journal_first_match_checks_both_localized_and_english_fallback(self):
        """English server replies still match even when a cliloc returns a template."""
        from packages.client import journal

        messages = ((1005615, "This animal has had too many owners"),)
        self.stealth_mock.GetClilocByID.return_value = "Mensagem localizada ~1_NAME~"
        self.assertEqual(
            journal.first_match(
                ("This animal has had too many owners and is too upset.",), messages
            ),
            "This animal has had too many owners",
        )
        self.stealth_mock.GetClilocByID.return_value = "Mensagem localizada"
        self.assertEqual(
            journal.first_match(("Mensagem localizada!",), messages),
            "Mensagem localizada",
        )

    def test_gathering_mentions_checks_localized_and_english_fallback(self):
        """Gathering journal parsing matches English replies even with localized IDs."""
        from packages.gathering import WalkingGatherer

        messages = ((500493, "There's not enough wood here to harvest."),)
        self.stealth_mock.GetClilocByID.return_value = "Madeira insuficiente."
        self.assertTrue(
            WalkingGatherer._mentions(
                ("there's not enough wood here to harvest.",), messages
            )
        )
        self.assertTrue(
            WalkingGatherer._mentions(("madeira insuficiente.",), messages)
        )

    def test_buff_bar_returning_none_does_not_crash(self):
        """Treat None from GetBuffBarInfo as an empty buff bar."""
        from packages.client import character
        from packages.spellcasting import Spellweaving

        self.stealth_mock.GetBuffBarInfo.return_value = None
        self.assertFalse(character.meditating())

        window, _ = _make_mock_window()
        trainer = Spellweaving(window)
        self.stealth_mock.GetSkillCurrentValue.return_value = 5.0
        trainer._effective = 5.0
        self.assertFalse(trainer._waiting(trainer._select_spell()))

    def test_stop_status_not_overwritten_by_late_stats_or_hints(self):
        """Once terminate() stops a trainer, _update_stats/_show_hint keep stop text."""
        from packages.hiding import Hiding

        window, elements = _make_mock_window()
        trainer = Hiding(window)
        trainer.terminate("manual")
        stop_call = elements["status_bar"].Update.call_args
        self.assertIn("Stopped", stop_call.args[0])

        trainer._update_stats()
        trainer._show_hint("late hint")
        self.assertEqual(elements["status_bar"].Update.call_args, stop_call)

    def test_empty_attempt_serials_do_not_crash_on_refusal_match(self):
        """Calling _begin_attempt() with no serials safely skips target pass-over."""
        from packages.base import BaseSkillTrainer

        class _NoTargetRefusal(BaseSkillTrainer):
            _REFUSALS = ((0, "cannot do that"),)

        window, _ = _make_mock_window()
        trainer = _NoTargetRefusal(window, "Hiding")
        trainer._begin_attempt()
        with patch(
            "packages.base.trainer.journal.lines_since",
            return_value=("cannot do that",),
        ):
            lines = trainer._review_attempt()
        self.assertEqual(lines, ("cannot do that",))

    def test_logged_hint_resets_after_a_clean_tick(self):
        """A warning that clears and recurs later in the session is logged again."""
        from packages.base import BaseSkillTrainer

        class _FlakyTrainer(BaseSkillTrainer):
            def __init__(self, window):
                super().__init__(window, "Hiding", wait_time=0.0)
                self._step = 0

            def perform_skill(self):
                """Skip on ticks 1 and 3, succeed on tick 2, stop on tick 4."""
                self._step += 1
                if self._step in (1, 3):
                    self._skip("missing supplies")
                elif self._step >= 4:
                    self._stop_event.set()

        window, _ = _make_mock_window()
        trainer = _FlakyTrainer(window)
        with (
            patch.object(trainer, "_wait_cooldown", return_value=True),
            patch("packages.base.trainer.logger.warning") as warn,
        ):
            trainer._run_session()
        missing = [c for c in warn.call_args_list if "missing supplies" in str(c)]
        self.assertEqual(len(missing), 2)

    def test_stealth_armor_hint_logs_once_across_hiding_cycles(self):
        """Non-skip hints like Stealth armor rating must not repeat after Hiding."""
        from packages.stealth_skill import StealthSkill

        window, _ = _make_mock_window()
        self.stealth_mock.GetSkillCurrentValue.return_value = 80.0
        trainer = StealthSkill(window)
        states = iter([True, False, True, False, True])

        def _hidden():
            return next(states, False)

        with (
            patch("packages.stealth_skill.Hidden", side_effect=_hidden),
            patch("packages.base.trainer.logger.warning") as warn,
        ):
            for _ in range(5):
                trainer._hint = ""
                trainer._skipped = False
                trainer.perform_skill()
                if not trainer._skipped and not trainer._hint and trainer._had_skip:
                    trainer._had_skip = False
                    trainer._logged_hint = ""
        armor_warns = [c for c in warn.call_args_list if "armor rating" in str(c)]
        self.assertEqual(len(armor_warns), 1)

    def test_auto_heal_uses_monotonic_clock(self):
        """Auto-heal cooldown relies on monotonic time rather than wall clock."""
        from packages.base import BaseSkillTrainer

        window, _ = _make_mock_window()
        trainer = BaseSkillTrainer(window, "Hiding")
        with (
            patch("packages.base.trainer.monotonic", side_effect=[100.0, 105.0, 111.0]),
            patch("packages.base.trainer.WaitForTarget", return_value=True),
        ):
            trainer._try_auto_heal(40, 100)
            trainer._try_auto_heal(40, 100)
            trainer._try_auto_heal(40, 100)
        self.assertEqual(self.stealth_mock.UseObject.call_count, 2)
