"""Tests for reading and formatting trainer session history logs."""

import json
import tempfile
import unittest
from pathlib import Path

from gui.history import format_history_rows, load_session_history


class SessionHistoryTests(unittest.TestCase):
    """Exercise JSONL parsing, rotation, filtering, sorting and formatting."""

    def test_loads_recent_sessions_and_skips_bad_lines(self):
        """Combine rotated logs, ignore bad JSON and non-end events, sort newest."""
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            older = {
                "time": "2026-12-24T10:00:00+00:00",
                "event": "session.end",
                "skill": "Magery",
                "fields": {
                    "gain": 2.5,
                    "gain_per_hour": 15.0,
                    "elapsed_seconds": 600,
                    "stop_reason": "manual",
                },
            }
            newer = {
                "time": "2026-12-25T12:30:00+00:00",
                "event": "session.end",
                "skill": "Hiding",
                "fields": {
                    "gain": 10.0,
                    "gain_per_hour": 30.0,
                    "elapsed_seconds": 1200,
                    "stop_reason": "skill_cap",
                },
            }
            progress = {
                "time": "2026-12-25T12:00:00+00:00",
                "event": "session.progress",
                "skill": "Hiding",
            }
            (directory / "trainer.jsonl.1").write_text(
                json.dumps(older) + "\nnot-json\n[]\n42\n", encoding="utf-8"
            )
            with (directory / "trainer.jsonl").open("wb") as handle:
                handle.write(b"\xff\xfe\n")
                handle.write(
                    (
                        json.dumps(progress)
                        + "\n"
                        + json.dumps(
                            {
                                "time": "2026-12-25T11:00:00+00:00",
                                "event": "session.end",
                                "skill": "Alchemy",
                                "fields": [],
                            }
                        )
                        + "\n"
                        + json.dumps(newer)
                        + "\n"
                    ).encode("utf-8")
                )

            rows = load_session_history(directory)
            self.assertEqual(
                [row.skill for row in rows], ["Hiding", "Alchemy", "Magery"]
            )
            formatted = format_history_rows(rows)
            self.assertEqual(
                formatted[0],
                (
                    "2026-12-25 12:30:00",
                    "Hiding",
                    "+10.0",
                    "30.0/h",
                    "20m 00s",
                    "skill_cap",
                ),
            )
            filtered = load_session_history(directory, skill="magery", limit=1)
            self.assertEqual([row.skill for row in filtered], ["Magery"])

    def test_skips_malformed_numeric_fields(self):
        """Skip session.end records with null or non-numeric numeric fields."""
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            bad = {
                "time": "2026-12-25T12:00:00+00:00",
                "event": "session.end",
                "skill": "Magery",
                "fields": {"gain": None, "gain_per_hour": "bad", "elapsed_seconds": 5},
            }
            good = {
                "time": "2026-12-25T12:30:00+00:00",
                "event": "session.end",
                "skill": "Hiding",
                "fields": {
                    "gain": 1.0,
                    "gain_per_hour": 6.0,
                    "elapsed_seconds": 600,
                    "stop_reason": "manual",
                },
            }
            (directory / "trainer.jsonl").write_text(
                json.dumps(bad) + "\n" + json.dumps(good) + "\n", encoding="utf-8"
            )
            rows = load_session_history(directory)
            self.assertEqual([row.skill for row in rows], ["Hiding"])
