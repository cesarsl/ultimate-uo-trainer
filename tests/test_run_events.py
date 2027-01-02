"""Check what runs report and how the window shows it."""

import ast
import unittest

from tests.trainer_support import (
    ROOT_DIR,
    EventCollector,
    TrainerTestCase,
    _make_mock_events,
)


class RunEventTests(TrainerTestCase):
    """Keep trainers independent of the window that shows them."""

    def test_packages_never_import_the_gui(self):
        """Trainers must work with any listener, or with none."""
        for path in (ROOT_DIR / "packages").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    names = [node.module]
                for name in names:
                    with self.subTest(path=path.name, name=name):
                        self.assertNotEqual(name.split(".")[0], "gui")

    def test_trainer_reports_values_without_formatting(self):
        """One poll sends plain numbers to a listener that is not a window."""
        from packages import events
        from packages.hiding import Hiding

        self.stealth_mock.GetSkillValue.return_value = 48.9
        self.stealth_mock.GetSkillCurrentValue.return_value = 53.9
        collector = EventCollector()
        trainer = Hiding(collector)
        trainer._update_stats()

        self.assertEqual(
            [type(event) for event in collector.events],
            [
                events.SkillProgress,
                events.StatTotal,
                events.StatProgress,
                events.SessionTime,
                events.Status,
            ],
        )
        progress = collector.events[0]
        self.assertEqual((progress.real, progress.effective), (48.9, 53.9))
        self.assertIsNone(progress.gain_per_hour)
        self.assertIsNone(progress.minutes_left)
        self.assertEqual(collector.events[2].values, (100, 80, 45))
        self.assertIsNot(collector.events[2].lock_states, trainer._stat_states)

    def test_window_shows_every_event(self):
        """Each event reaches its widgets as the text the user reads."""
        from packages import events

        cases = (
            (events.Status("Training"), {"status_bar": "Training"}),
            (events.Alert("Hiding: dead"), {"alert": "Hiding: dead"}),
            (events.SkillLock(None), {"skill_state": "—"}),
            (
                events.SkillProgress(50.0, 55.0, 100.0, 50.0, 0, 1.2, 3.0, 125),
                {
                    "skill_current": "55.0",
                    "skill_real": "50.0",
                    "skill_cap": "100.0",
                    "skill_progress": 50.0,
                    "skill_state": "Up",
                    "skill_session": "+1.2",
                    "skill_gain_rate": "3.0",
                    "skill_eta": "2h 05m",
                },
            ),
            (
                events.SkillProgress(50.0, 50.0, 100.0, 50.0, 2, 0.0, None, None),
                {"skill_state": "Locked", "skill_gain_rate": "—", "skill_eta": "—"},
            ),
            (events.StatTotal(225, 255), {"stat_total": "225 / 255"}),
            (
                events.StatProgress((101, 80, 45), (100, 80, 45), {"str": 0}),
                {
                    "char_stats": {
                        "str": "101 (+1)",
                        "str_state": "Up",
                        "dex": "80",
                        "dex_state": "—",
                        "int": "45",
                        "int_state": "—",
                    }
                },
            ),
            (
                events.SessionTime(59),
                {
                    "session_clock": "Running 59s",
                    "rate_hint": "Rate estimates available after 1 minute",
                },
            ),
            (events.SessionTime(60), {"rate_hint": ""}),
            (events.CraftProgress({"pace": "—"}), {"craft_summary": {"pace": "—"}}),
        )
        defined = {
            item
            for item in vars(events).values()
            if isinstance(item, type) and hasattr(item, "_fields")
        }
        self.assertEqual({type(event) for event, _ in cases}, defined)
        for event, shown in cases:
            with self.subTest(event=event):
                emit, elements = _make_mock_events()
                emit(event)
                for key, value in shown.items():
                    elements[key].Update.assert_called_once_with(value)

    def test_skill_progress_moves_the_training_plan(self):
        """The plan highlights the bracket for the modified skill."""
        from packages.events import SkillProgress

        emit, elements = _make_mock_events()
        emit(SkillProgress(50.0, 55.0, 100.0, 50.0, 0, 0.0, None, None))
        elements["training_plan"].Update.assert_called_once_with(skill_value=55.0)


if __name__ == "__main__":
    unittest.main()
