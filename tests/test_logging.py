"""Exercise structured logging with a mocked client and temporary log files."""

import io
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from logger import configure_logging, logger, training_session
from tests.trainer_support import TrainerTestCase, _make_mock_window


class LoggingTests(TrainerTestCase):
    """Verify session context, log contents and console fallback."""

    def setUp(self):
        """Isolate the logger and filesystem from other tests and live sessions."""
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.console = io.StringIO()
        for context in (
            patch("sys.stderr", self.console),
            patch.dict(os.environ, UUOT_LOG_LEVEL="DEBUG"),
            patch.object(logger, "handlers", []),
            patch.object(logger, "propagate", False),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.addCleanup(logger.setLevel, logger.level)
        self.addCleanup(self._close_handlers)

    def _close_handlers(self):
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()

    def test_carpentry_refill_produces_one_trace_per_run(self):
        """Correlate a refill with its run, including the accepted item quantity."""
        from packages.crafting import Carpentry

        configure_logging(self.directory)
        configure_logging(self.directory)
        client = self.stealth_mock
        client.GetSkillValue.return_value = 25
        client.GetSkillCurrentValue.return_value = 25
        client.GetGumpsCount.side_effect = [0, 1, 1]
        client.GetGumpFullLines.return_value = [
            "You do not have sufficient wood to make that."
        ]
        client.GetFindedList.return_value = [0xA001]
        client.GetType.return_value = 0x1BDD
        client.GetQuantity.return_value = 9
        client.FindFullQuantity.side_effect = [0, 0, 9]
        window, _ = _make_mock_window()
        trainer = Carpentry(window)
        trainer._resource_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        trainer._wait_cooldown = MagicMock(return_value=False)
        # Reach the server's refusal; the preflight is covered in test_crafting.
        trainer._short_of_materials = MagicMock(return_value=False)
        with patch.object(trainer._craft_stats, "material_counts", return_value={}):
            trainer.run()

        client.GetSkillValue.return_value = 100
        Carpentry(window).run()
        logger.info("Outside training")
        lines = (self.directory / "trainer.jsonl").read_text(encoding="utf-8")
        records = [json.loads(line) for line in lines.splitlines()]
        starts = [row for row in records if row["event"] == "session.start"]
        self.assertEqual(len(starts), 2)
        self.assertNotEqual(starts[0]["session"], starts[1]["session"])
        self.assertNotIn("session", records[-1])
        self.assertEqual(starts[0]["skill"], "Carpentry")
        events = {
            row["event"]: row.get("fields")
            for row in records
            if row.get("session") == starts[0]["session"]
        }
        self.assertEqual(events["craft.recipe"]["recipe"], "Foot Stool")
        self.assertEqual(events["craft.stock"]["quantities"], {"0x1bdd": 9})
        self.assertEqual(events["craft.capacity"]["target"], 60)
        self.assertIn("inventory.scan", events)
        self.assertEqual(events["inventory.move"]["quantity"], 9)
        self.assertTrue(events["inventory.move"]["accepted"])
        self.assertEqual(events["inventory.verified"]["observed"], 9)
        client.MoveItem.assert_called_once()
        self.assertNotIn("craft.logs_converted", events)
        summary = events["session.end"]
        self.assertEqual(summary["craft_blocked"], 1)
        self.assertEqual(summary["craft_failures"], 0)
        self.assertEqual(summary["materials_consumed"], {})

    def _records(self, event):
        lines = (self.directory / "trainer.jsonl").read_text(encoding="utf-8")
        return [
            r["fields"]
            for r in map(json.loads, lines.splitlines())
            if r["event"] == event
        ]

    def test_stop_reasons(self):
        """Record distinct manual, disconnect, window and safety stops."""
        from packages.hiding import Hiding

        configure_logging(self.directory)
        window, _ = _make_mock_window()
        for reason in ("manual", "window_closed"):
            trainer = Hiding(window)
            trainer.terminate(reason)
            trainer.run()
        with patch("packages.client.character.identity", return_value=""):
            Hiding(window).run()
        with patch("packages.client.character.dead", return_value=True):
            Hiding(window).run()
        with patch("packages.client.character.identity", side_effect=["a", "b"]):
            Hiding(window).run()
        records = self._records("session.end")
        self.assertEqual(
            [row["stop_reason"] for row in records],
            ["manual", "window_closed", "disconnected", "dead", "character_changed"],
        )
        self.assertTrue(all(row["stop_detail"] for row in records))

    def test_manual_stop_during_first_result_wait(self):
        """Observe a late product once and leave it in the backpack."""
        from packages.crafting import Tinkering

        configure_logging(self.directory)
        client = self.stealth_mock
        client.GetGumpsCount.return_value = 1
        client.GetType.return_value = 0x0F9F
        client.FindFullQuantity.side_effect = [10, 8]
        window, elements = _make_mock_window()
        trainer = Tinkering(window)
        trainer._output_container_id = 0xCAFE

        def stop_after_click(delay):
            """Interrupt only the result wait after the recipe is sent."""
            if trainer._craft_stats.attempts:
                trainer.terminate()
                return True
            return False

        trainer._stop_event.wait = stop_after_click
        with patch("packages.crafting.trainer.sleep"), \
                patch("packages.crafting.outputs.find_ids", side_effect=[[], [1]]):
            trainer.run()
        (row,) = self._records("session.end")
        self.assertEqual(row["stop_reason"], "manual")
        self.assertEqual(row["craft_successes"], 1)
        self.assertEqual(row["craft_unconfirmed"], 0)
        self.assertEqual(row["materials_consumed"], {"0x1bf2": 2})
        self.assertEqual(row["products_deposited"], {})
        client.MoveItem.assert_not_called()
        summary = elements["craft_summary"].Update.call_args.args[0]
        self.assertEqual(summary["success"], "100.0% (1 confirmed)")

    def test_final_read_rejects_another_character(self):
        """Do not credit a replacement character's inventory after Stop."""
        from packages.crafting import Tinkering

        trainer = Tinkering(_make_mock_window()[0])
        trainer._submitted_at = 0
        trainer.terminate()
        with patch.object(trainer, "_observe_final_craft") as observe, \
                patch("packages.client.character.identity", side_effect=["other", ""]):
            trainer._finish_session()
            trainer._finish_session()
        observe.assert_not_called()

    def test_failed_crafting_stop_keeps_detail(self):
        """An automatic stop should explain the problem even after a late Stop."""
        from packages.crafting import Tinkering

        configure_logging(self.directory)
        trainer = Tinkering(_make_mock_window()[0])
        trainer._stop_crafting("no crafting tool found")
        trainer.terminate()
        trainer.run()
        (row,) = self._records("session.end")
        self.assertEqual(row["stop_reason"], "crafting")
        self.assertIn("no crafting tool found", row["stop_detail"])

    def test_cap_during_cooldown_accounts_for_failure(self):
        """A gain on a failed craft can end the session before feedback arrives."""
        from packages.crafting import Tinkering

        configure_logging(self.directory)
        client = self.stealth_mock
        client.GetGumpsCount.return_value = 1
        trainer = Tinkering(_make_mock_window()[0])
        trainer._stop_event.wait = MagicMock(return_value=False)
        with patch("packages.client.character.skill_value", side_effect=[50, 100]), \
                patch.object(trainer._gump, "craft_gump_text", side_effect=[
                    "", "You failed to create the item, but no materials were lost."
                ]):
            trainer.run()
        (row,) = self._records("session.end")
        self.assertEqual(row["stop_reason"], "skill_cap")
        self.assertEqual(row["craft_failures"], 1)
        self.assertEqual(row["craft_unconfirmed"], 0)

    def test_recent_rate(self):
        """Handle uneven polling, early gains, stalls and a new session."""
        from packages.crafting import Tinkering

        window, elements = _make_mock_window()
        display = elements["skill_gain_rate"].Update
        with patch("packages.base.progress.monotonic", return_value=0) as clock:
            trainer = Tinkering(window)
            for seconds, gain in [(30, 0.1), (60, 0.2), (180, 0.6), (360, 0.6)]:
                clock.return_value = seconds
                self.stealth_mock.GetSkillValue.return_value = trainer._initial + gain
                trainer._update_stats()
                if seconds == 30:
                    display.assert_called_with("—")
                    elements["skill_eta"].Update.assert_called_with("—")
                elif seconds <= 180:
                    display.assert_called_with("12.0")
            display.assert_called_with("4.0")
            fields = trainer._session_fields(360)
            elements["skill_eta"].Update.assert_called_with("12h 21m")
            self.assertEqual(fields["estimated_minutes_to_cap"], 741)
            clock.return_value = 780
            trainer._update_stats()
            elements["skill_eta"].Update.assert_called_with("—")
            self.stealth_mock.GetSkillValue.return_value = 100.0
            trainer._update_stats()
            elements["skill_eta"].Update.assert_called_with("0m")
            self.assertEqual(fields["recent_gain_per_hour"], 4.0)
            self.assertEqual(fields["gain_per_hour"], 6.0)
            trainer._reset_clock()
            self.assertIsNone(trainer._recent_rate())

    def test_progress_and_stall_recovery(self):
        """Warn once per dry spell, keep training, and ignore time at cap."""
        from packages.crafting import Tinkering

        configure_logging(self.directory)
        window, elements = _make_mock_window()
        timer = patch("packages.base.progress.monotonic", return_value=0)
        with timer as clock, training_session("Tinkering"):
            trainer = Tinkering(window)
            status = elements["status_bar"].Update
            for clock.return_value in (0, 59, 60, 61, 600, 660):
                trainer._update_stats()
            self.assertIn("No skill gain", status.call_args.args[0])
            self.assertFalse(trainer._stop_event.is_set())
            self.stealth_mock.GetSkillValue.return_value = 50.2
            for clock.return_value in (720, 1319):
                trainer._update_stats()
                self.assertNotIn("No skill gain", status.call_args.args[0])
            clock.return_value = 1320
            trainer._update_stats()
            self.stealth_mock.GetSkillCap.return_value = 50.2
            clock.return_value = 2000
            trainer._update_stats()
        reports = self._records("session.progress")
        self.assertEqual(
            [r["elapsed_seconds"] for r in reports], [60, 600, 660, 720, 1319, 2000]
        )
        self.assertEqual(reports[3]["gain_per_hour"], 1.0)
        self.assertEqual(reports[3]["seconds_since_gain"], 0)
        warnings = self._records("session.stalled")
        self.assertEqual([r["elapsed_seconds"] for r in warnings], [600, 1320])
        self.assertEqual(
            [call.args[0] for call in elements["alert"].Update.call_args_list],
            ["Tinkering: no skill gain"] * 2,
        )

    def test_alert_when_session_ends_on_its_own(self):
        """Stay quiet for user stops and for sessions run by a queue."""
        from packages.hiding import Hiding

        for reason, standalone, expected in (
            ("skill_cap", True, ["Hiding finished"]),
            ("disconnected", True, ["Hiding stopped"]),
            ("manual", True, []),
            ("window_closed", True, []),
            ("skill_cap", False, []),
        ):
            with self.subTest(reason=reason, standalone=standalone):
                window, elements = _make_mock_window()
                trainer = Hiding(window)
                trainer._reset_controls = standalone
                trainer._stop_with_status(reason, "detail")
                trainer.run()
                self.assertEqual(
                    [c.args[0] for c in elements["alert"].Update.call_args_list],
                    expected,
                )

    def test_live_craft_summary(self):
        """Include all clicks in pace and only confirmed results in success."""
        from packages.crafting import Inscription

        window, elements = _make_mock_window()
        with patch("packages.base.progress.monotonic", return_value=0) as clock:
            trainer = Inscription(window)
            display = elements["craft_summary"].Update
            trainer._update_stats()
            self.assertEqual(display.call_args.args[0]["pace"], "—")
            stats = trainer._craft_stats
            for result in ("success", "failed", "blocked", "unconfirmed"):
                stats.begin("Mark", {})
                stats.record_result(result, (1,))
            stats.consumed.update({"0xef3": 3, "0xf7b": 2})
            clock.return_value = 120
            trainer._update_stats()
            text = display.call_args.args[0]
            self.assertEqual(text["attempts"], "4")
            self.assertEqual(text["pace"], "120")
            self.assertEqual(text["success"], "50.0% (2 confirmed)")
            self.assertEqual(text["units"], "5")

    def test_craft_summary(self):
        """Count an explicit result and matching product once, including units."""
        from packages.crafting import Tinkering

        configure_logging(self.directory)
        client = self.stealth_mock
        client.GetGumpsCount.return_value = 1
        client.GetGumpFullLines.return_value = ["You create the item."]
        client.GetType.return_value = 0x0F9F
        client.Weight.return_value = 90
        client.MaxWeight.return_value = 100
        client.FindFullQuantity.side_effect = [10, 8, 1, 0]
        trainer = Tinkering(_make_mock_window()[0])
        trainer._output_container_id = 0xCAFE
        trainer._stop_event.wait = MagicMock(return_value=False)
        trainer._wait_cooldown = MagicMock(return_value=False)
        with patch(
            "packages.crafting.outputs.find_ids", side_effect=[[], [1], [1], [1]]
        ):
            trainer.run()
        self.assertNotIn("Traceback", self.console.getvalue())
        (summary,) = self._records("session.end")
        self.assertEqual(summary["craft_attempts"], 1)
        self.assertEqual(summary["craft_successes"], 1)
        self.assertEqual(summary["craft_unconfirmed"], 0)
        self.assertEqual(summary["materials_consumed"], {"0x1bf2": 2})
        self.assertEqual(summary["products_deposited"], {"0xf9f": 1})

    def _run_hiding(self):
        from packages.hiding import Hiding

        trainer = Hiding(_make_mock_window()[0])
        trainer.terminate()
        trainer.run()

    def test_finished_session_is_saved_at_any_log_level(self):
        """Keep history even when the log only records warnings."""
        from gui.history import load_session_history

        with patch.dict(os.environ, UUOT_LOG_LEVEL="ERROR"):
            configure_logging(self.directory)
        self._run_hiding()
        (row,) = load_session_history(self.directory)
        self.assertEqual((row.skill, row.stop_reason), ("Hiding", "manual"))
        self.assertEqual(row.character_id, "TestShard:99999")
        self.assertEqual(row.character_name, "TestChar")
        self.assertEqual((row.start, row.end), (50.0, 50.0))
        self.assertEqual((self.directory / "trainer.jsonl").read_text(), "")
        self.assertEqual(self.console.getvalue(), "")

    def test_saved_session_is_not_imported_again(self):
        """Recognize a session present in both the log and its own file."""
        from gui.history import load_session_history

        configure_logging(self.directory)
        self._run_hiding()
        configure_logging(self.directory)
        self.assertEqual(len(load_session_history(self.directory)), 1)

    def test_blocked_session_folder_does_not_stop_training(self):
        """Report an unusable folder and still log the finished session."""
        (self.directory / "sessions").touch()
        configure_logging(self.directory)
        self._run_hiding()
        self.assertEqual(len(self._records("session.end")), 1)
        configure_logging(self.directory)
        self.assertIn("Could not import earlier sessions", self.console.getvalue())

    def test_unavailable_directory_falls_back_to_console(self):
        """A failed file handler must not break the trainer or console logging."""
        blocked = self.directory / "file"
        blocked.touch()
        configure_logging(blocked)
        logger.warning("Still running")
        self.assertIn("File logging unavailable", self.console.getvalue())
        self.assertIn("Still running", self.console.getvalue())
