"""Check that crafting paces itself on results and tolerates late gumps."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window

CREATED = "You create the item."
TOOL = 0xA001
SPARE = 0xA002


class CraftPacingTests(TrainerTestCase):
    """Run Carpentry against dialogs that have server serials."""

    def setUp(self):
        """Simulate a craft menu which answers after a number of polls."""
        super().setUp()
        from packages.crafting import Carpentry

        window, _ = _make_mock_window()
        self.trainer = Carpentry(window)
        self.trainer._effective = 25.0
        self.trainer._tool_id = TOOL
        self.gumps = []
        self.next_serial = 100
        self.waits = []
        self.clicked_at = None
        self.reply_after = None
        self.reply = CREATED
        self.opens = True
        client = self.stealth_mock
        client.GetType.return_value = 0x1034
        client.ObjAtLayer.return_value = 0
        client.FindTypesArrayEx.return_value = SPARE
        client.GetGumpsCount.side_effect = lambda: len(self.gumps)
        client.GetGumpSerial.side_effect = lambda index: self.gumps[index][0]
        client.GetGumpFullLines.side_effect = lambda index: [self.gumps[index][1]]
        client.UseObject.side_effect = self._open
        client.NumGumpButton.side_effect = self._click
        self.addCleanup(setattr, client.GetGumpFullLines, "side_effect", None)
        self.addCleanup(setattr, client.UseObject, "side_effect", None)
        self.addCleanup(setattr, client.NumGumpButton, "side_effect", None)
        self.trainer._stop_event.wait = self._wait

    def _gump(self, text=""):
        self.next_serial += 1
        return (self.next_serial, text)

    def _open(self, _tool):
        if self.opens:
            self.gumps = [self._gump()]

    def _click(self, _index, button):
        if button == self.trainer._RECIPES[0].category_button or button == 1:
            self.gumps = [self._gump()]
        else:
            self.clicked_at = len(self.waits)

    def _wait(self, seconds):
        self.waits.append(seconds)
        if (
            self.clicked_at is not None
            and self.reply_after is not None
            and len(self.waits) - self.clicked_at == self.reply_after
        ):
            self.gumps = [self._gump(self.reply)]
        return self.trainer._stop_event.is_set()

    def _craft(self):
        self.trainer._last_bracket = self.trainer._select_recipe()
        self.trainer.perform_skill()

    def _polls_after_click(self):
        return len(self.waits) - self.clicked_at

    def test_early_result_ends_the_wait(self):
        """A new result gump ends polling and shortens the cooldown."""
        self.reply_after = 12
        self._craft()
        self.assertEqual(self._polls_after_click(), 12)
        self.assertEqual(self.trainer._craft_stats.successes, 1)
        self.assertIsNone(self.trainer._pending_feedback)
        self.assertLess(self.trainer._cooldown_seconds(), 1.2)
        self.assertGreaterEqual(self.trainer._cooldown_seconds(), 0.3)

    def test_journal_result_ends_the_wait(self):
        """A new journal line is enough when no gump follows."""
        client = self.stealth_mock

        def wait(seconds):
            """Script the menu on a poll."""
            if self.clicked_at is not None and self._polls_after_click() == 3:
                client.HighJournal.return_value = 1
                client.Journal.return_value = CREATED
            return self._wait(seconds)

        self.trainer._stop_event.wait = wait
        self._craft()
        self.assertEqual(self._polls_after_click(), 4)
        self.assertEqual(self.trainer._craft_stats.successes, 1)

    def test_timeout_keeps_the_full_wait(self):
        """A silent craft is polled for the old total and stays pending."""
        self._craft()
        self.assertEqual(self._polls_after_click(), 30)
        self.assertEqual(self.trainer._craft_stats.fields()["craft_unconfirmed"], 1)
        self.assertIsNotNone(self.trainer._pending_feedback)
        # The mocked waits take no time, so the remainder is the whole window.
        self.assertAlmostEqual(self.trainer._cooldown_seconds(), 3.0, delta=0.2)
        self.gumps = [self._gump(CREATED)]
        self.trainer._resolve_feedback()
        self.trainer._resolve_feedback()
        self.assertEqual(self.trainer._craft_stats.successes, 1)

    def test_immediate_refusal_keeps_the_full_cooldown(self):
        """A refusal ends polling without speeding up the retry."""
        self.reply_after = 1
        self.reply = "You don't have the resources required to make that item."
        self.trainer._request_materials = MagicMock()
        self._craft()
        self.assertEqual(self._polls_after_click(), 1)
        self.trainer._request_materials.assert_called_once()
        self.assertGreater(self.trainer._cooldown_seconds(), 2.5)

    def test_old_gump_and_journal_text_are_not_a_result(self):
        """Text that predates the click never confirms the new craft."""
        client = self.stealth_mock
        client.HighJournal.return_value = 7
        client.Journal.return_value = CREATED
        self.opens = False
        self.gumps = [self._gump(CREATED)]
        stale = self.gumps[0]

        def click(_index, button):
            """Accept a click without replying."""
            self.clicked_at = len(self.waits)

        client.NumGumpButton.side_effect = click
        client.UseObject.side_effect = lambda _tool: self.gumps.__setitem__(
            0, (stale[0] + 1, CREATED)
        )
        self._craft()
        self.assertEqual(self._polls_after_click(), 30)
        self.assertEqual(self.trainer._craft_stats.successes, 0)
        self.trainer._resolve_feedback()
        self.assertEqual(self.trainer._craft_stats.successes, 0)

    def test_stale_gump_does_not_satisfy_the_open_wait(self):
        """An already open dialog is not clicked when the tool opens nothing."""
        self.opens = False
        self.gumps = [self._gump(CREATED)]
        self._craft()
        self.stealth_mock.NumGumpButton.assert_not_called()
        self.assertEqual(self.trainer._tool_misses, 1)

    def test_late_gump_is_waited_for(self):
        """A menu arriving after two seconds still opens with the same tool."""
        self.opens = False

        def wait(seconds):
            """Script the menu on a poll."""
            if len(self.waits) == 20 and self.clicked_at is None:
                self.gumps = [self._gump()]
            return self._wait(seconds)

        self.trainer._stop_event.wait = wait
        self._craft()
        self.assertIsNotNone(self.clicked_at)
        self.assertEqual(self.trainer._tool_id, TOOL)

    def test_stop_interrupts_the_result_wait(self):
        """Stop ends polling at once and leaves the craft pending."""

        def wait(seconds):
            """Script the menu on a poll."""
            if self.clicked_at is not None and self._polls_after_click() == 2:
                self.trainer._stop_event.set()
            return self._wait(seconds)

        self.trainer._stop_event.wait = wait
        self._craft()
        self.assertEqual(self._polls_after_click(), 3)
        self.assertIsNotNone(self.trainer._pending_feedback)
        self.assertEqual(self.stealth_mock.NumGumpButton.call_count, 1)

    def test_one_miss_keeps_the_tool(self):
        """A single missing gump is only logged."""
        self.opens = False
        with self.assertLogs(level="WARNING") as logs:
            self._craft()
        self.assertIn("(1/3)", "".join(logs.output))
        self.assertEqual(self.trainer._tool_id, TOOL)
        self.assertNotIn(TOOL, self.trainer._unusable_tool_ids)

    def test_three_misses_retire_the_tool(self):
        """A tool that never opens is replaced on the third attempt."""
        self.opens = False
        for _ in range(3):
            self._craft()
        self.assertIn(TOOL, self.trainer._unusable_tool_ids)
        self.assertEqual(self.trainer._tool_id, SPARE)

    def test_three_misses_keep_only_present_tool(self):
        """A lag burst must not permanently retire the sole tool in the pack."""
        self.opens = False
        with (
            patch.object(self.trainer, "_tool_is_present", return_value=True),
            patch.object(self.trainer, "_find_tool", return_value=0),
        ):
            for _ in range(3):
                self._craft()
        self.assertEqual(self.trainer._tool_id, TOOL)
        self.assertNotIn(TOOL, self.trainer._unusable_tool_ids)

    def test_success_resets_the_miss_count(self):
        """Misses separated by a successful opening do not accumulate."""
        self.reply_after = 2
        for opens in (False, False, True, False, False):
            self.opens = opens
            self.gumps = []
            self._craft()
        self.assertEqual(self.trainer._tool_misses, 2)
        self.assertEqual(self.trainer._tool_id, TOOL)

    def test_imbuing_keeps_its_pace(self):
        """Imbuing opts out of the early result."""
        from packages.crafting import Imbuing, Inscription

        self.assertFalse(Imbuing._EARLY_RESULT)
        self.assertTrue(Inscription._EARLY_RESULT)
