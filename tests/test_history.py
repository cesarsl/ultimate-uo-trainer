"""Tests for saving, importing and formatting trainer session history."""

import json
import tempfile
import unittest
from pathlib import Path

from gui.history import format_history_rows, load_session_history
from logger.sessions import import_sessions, save_session, sessions_dir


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

            import_sessions(directory)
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
            import_sessions(directory)
            rows = load_session_history(directory)
            self.assertEqual([row.skill for row in rows], ["Hiding"])

    def test_sessions_survive_log_rotation_without_duplicates(self):
        """Keep imported sessions after their log is gone, and import once."""
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            log = directory / "trainer.jsonl.3"
            lines = [
                {
                    "time": f"2026-12-25T12:{minute:02d}:00.500000+00:00",
                    "event": "session.end",
                    "session": session,
                    "skill": "Hiding",
                    "fields": {"gain": 1.0},
                }
                for minute, session in enumerate(["a" * 32, "../escape", None])
            ]
            log.write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")
            self.assertEqual(import_sessions(directory), 3)
            self.assertEqual(import_sessions(directory), 0)
            log.unlink()
            self.assertEqual(len(load_session_history(directory)), 3)
            self.assertEqual(len(list(sessions_dir(directory).iterdir())), 3)

    def test_shows_more_than_fifty_sessions(self):
        """Do not hide old sessions once they are kept permanently."""
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for minute in range(60):
                record = {
                    "time": f"2026-12-25T12:{minute:02d}:00+00:00",
                    "event": "session.end",
                    "skill": "Hiding",
                }
                self.assertTrue(save_session(directory, json.dumps(record)))
            self.assertEqual(len(load_session_history(directory)), 60)
            self.assertEqual(len(load_session_history(directory, limit=5)), 5)

    def test_skips_unreadable_session_files(self):
        """Ignore damaged files instead of failing to open the history."""
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            sessions_dir(directory).mkdir()
            for name, content in (("a", b"\xff"), ("b", b"{"), ("c", b"[]")):
                (sessions_dir(directory) / f"{name}.json").write_bytes(content)
            self.assertEqual(load_session_history(directory), [])
