"""Exercise structured logging with a mocked client and temporary log files."""

import io
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from logger import configure_logging, logger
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
        self.assertEqual(events["craft.capacity"]["target"], 75)
        self.assertIn("inventory.scan", events)
        self.assertEqual(events["inventory.move"]["quantity"], 9)
        self.assertTrue(events["inventory.move"]["accepted"])
        self.assertEqual(events["inventory.verified"]["observed"], 9)
        client.MoveItem.assert_called_once()
        self.assertNotIn("craft.logs_converted", events)
        self.assertIn("session.end", events)

    def test_unavailable_directory_falls_back_to_console(self):
        """A failed file handler must not break the trainer or console logging."""
        blocked = self.directory / "file"
        blocked.touch()
        configure_logging(blocked)
        logger.warning("Still running")
        self.assertIn("File logging unavailable", self.console.getvalue())
        self.assertIn("Still running", self.console.getvalue())
