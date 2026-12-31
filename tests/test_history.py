"""Tests for saving, importing and formatting trainer session history."""

import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gui.history import (
    HistoryRow,
    character_labels,
    export_csv,
    format_history_rows,
    load_session_history,
)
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
                    "—",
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


def _row(time, skill="Hiding", gain=1.0, character="", name="", elapsed=600):
    return HistoryRow(time, skill, gain, 6.0, elapsed, "manual", character, name)


class HistoryViewTests(unittest.TestCase):
    """Check character labels, CSV output and the chart's numbers."""

    def test_character_labels_are_distinct(self):
        """Use the latest name and tell apart characters who share one."""
        rows = [
            _row("2026-12-01 10:00:00", character="A:1", name="Old"),
            _row("2026-12-02 10:00:00", character="A:1", name="Ann"),
            _row("2026-12-02 11:00:00", character="A:2", name="Bob"),
            _row("2026-12-02 12:00:00", character="B:3", name="Bob"),
            _row("2026-12-02 13:00:00"),
        ]
        self.assertEqual(
            character_labels(rows),
            {
                "A:1": "Ann",
                "A:2": "Bob (A:2)",
                "B:3": "Bob (B:3)",
                "": "Not recorded",
            },
        )

    def test_export_csv(self):
        """Preserve accents and leave unrecorded values blank."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.csv"
            export_csv([_row("2026-12-01 10:00:00", character="A:1", name="Zoé")], path)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                (row,) = csv.DictReader(stream)
            self.assertTrue(path.read_bytes().endswith(b"manual\r\n"))
        self.assertEqual(row["Character"], "Zoé")
        self.assertEqual((row["Start"], row["Gain"]), ("", "1.0"))

    def test_chart_totals_and_ticks(self):
        """Rise only while training, even when saved sessions overlap."""
        from gui.history_chart import axis_ticks, gain_points

        points = gain_points([
            _row("2026-12-01 10:05:00", gain=2.0),
            _row("2026-12-01 10:00:00", gain=1.5),
        ])
        self.assertEqual([total for _time, total, _row in points], [0, 1.5, 1.5, 3.5])
        times = [time for time, _total, _row in points]
        self.assertEqual(times, sorted(times))
        self.assertEqual(axis_ticks(0, 97), [0, 50, 100])
        self.assertEqual(axis_ticks(0, 0)[0], 0)
        self.assertLessEqual(axis_ticks(-0.3, 2)[0], -0.3)


@unittest.skipUnless(os.environ.get("UUOT_TEST_TK"), "requires a Tk display")
class HistoryWindowTests(unittest.TestCase):
    """Drive the real history window with saved example sessions."""

    def test_filters_chart_export_and_reopening(self):
        """Filter table and export together, and reuse the open window."""
        import tkinter as tk

        from gui.history_window import show_history_window
        from gui.styles import configure_styles

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)

            def add(minute, skill, name):
                """Save one example session."""
                save_session(directory, json.dumps({
                    "time": f"2026-12-25T12:{minute:02d}:00+00:00",
                    "event": "session.end",
                    "skill": skill,
                    "fields": {"gain": 1.0, "character_id": name,
                               "character_name": name},
                }))

            add(1, "Hiding", "Ann")
            add(2, "Magery", "Bob")
            root = tk.Tk()
            self.addCleanup(root.destroy)
            configure_styles(root)
            show_history_window(root, directory)
            view = root._uuot_history_window
            root.update()
            self.assertEqual(len(view.tree.get_children()), 2)
            view.skill.set("Magery")
            view.apply_filters()
            self.assertEqual(len(view.tree.get_children()), 1)
            self.assertTrue(view.status.get().startswith("1 session, +1.0"))
            view.chart._hover(100)
            self.assertTrue(view.chart.find_withtag("hover"))
            target = directory / "out.csv"
            with patch("gui.history_window.filedialog.asksaveasfilename",
                       return_value=str(target)):
                view.export_button.invoke()
            self.assertEqual(len(target.read_text("utf-8-sig").splitlines()), 2)

            add(3, "Magery", "Ann")
            show_history_window(root, directory)
            self.assertIs(root._uuot_history_window, view)
            self.assertEqual(view.skill.get(), "Magery")
            self.assertEqual(len(view.tree.get_children()), 2)
            view.character.set("Bob")
            view.skill.set("Hiding")
            view.apply_filters()
            self.assertTrue(view.export_button.instate(["disabled"]))
