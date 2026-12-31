"""Exercise the dashboard with real, hidden Tk widgets and a fake game client."""

import os
import tkinter as tk
import unittest
from unittest.mock import patch

from tests.trainer_support import TrainerTestCase


@unittest.skipUnless(os.environ.get("UUOT_TEST_TK"), "requires a Tk display")
class DashboardTests(TrainerTestCase):
    """Check layout changes without opening a visible trainer."""

    def setUp(self):
        """Create a private widget tree."""
        super().setUp()
        from gui.styles import configure_styles
        from gui.widgets import TrainerWidgets

        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        configure_styles(self.root)
        self.view = TrainerWidgets(self.root)

    def test_alert_title_clears_on_focus(self):
        """Mark a background window and restore its title on any focus event."""
        from gui.attention import Attention

        attention = Attention(self.root, "Trainer")
        with patch.object(self.root, "bell") as bell:
            attention.alert("Hiding finished")
        bell.assert_called_once_with()
        self.assertEqual(self.root.title(), "● Hiding finished - Trainer")
        self.view.widgets["toggle"].event_generate("<FocusIn>")
        self.assertEqual(self.root.title(), "Trainer")

    def test_details_float_without_resizing(self):
        """Keep long instructions outside the layout and clear them on switch."""
        view = self.view
        view.apply("requirements_text", "Setup", {"details": "Long help. " * 50})
        self.root.update_idletasks()
        size = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        button = view._details_toggle
        with patch.object(button, "winfo_viewable", return_value=True), \
                patch.object(tk.Toplevel, "deiconify"):
            button.invoke()
            self.root.update_idletasks()
            self.assertIsInstance(view._details._popup, tk.Toplevel)
            self.assertEqual(
                size, (self.root.winfo_reqwidth(), self.root.winfo_reqheight())
            )
            button.event_generate("<Leave>")
            self.assertIsNone(view._details._popup)
            button.invoke()
            view.apply("requirements_text", "Other skill", {})
            self.assertIsNone(view._details._popup)
            self.assertFalse(button.winfo_manager())

    def test_skill_layouts(self):
        """Switch through every registered skill and verify panel visibility."""
        from packages.registry import (
            SKILL_TRAINERS,
            load_skill_info,
            supports_containers,
            training_plan,
        )

        info = load_skill_info()
        for skill in SKILL_TRAINERS:
            with self.subTest(skill=skill):
                crafting = supports_containers(skill)
                rows = training_plan(skill)
                data = info[skill.casefold()]
                self.view.apply("skill_flag", None, {"filename": data["flag"]})
                self.view.apply(
                    "requirements_text",
                    None,
                    {
                        "rows": data["setup"],
                        "details": data.get("details", ""),
                        "crafting": crafting,
                    },
                )
                self.view.apply(
                    "training_plan", None, {"rows": rows, "skill_value": 85}
                )
                self.root.update_idletasks()
                self.assertEqual(len(self.view._setup_row_widgets), len(data["setup"]))
                self.assertEqual(bool(self.view._craft_panel.grid_info()), crafting)
                self.assertEqual(bool(self.view._plan.panel.grid_info()), bool(rows))
                self.assertEqual(self.view._stats.grid_info()["row"], int(bool(rows)))

        self.view.apply("requirements_text", "Select a skill before proceeding.", {})
        self.root.update_idletasks()
        self.assertEqual(self.view._setup_row_widgets, [])
        self.assertTrue(bool(self.view._setup_plain.grid_info()))

    def test_running_dashboard(self):
        """Deliver simulated training updates through the Tk queue."""
        from gui.controls import set_training
        from gui.updates import ElementProxy, UpdateQueue
        from packages.crafting import Inscription

        queue = UpdateQueue(self.root, self.view.apply)
        self.addCleanup(queue.close)
        self.Element = lambda key: ElementProxy(queue, key)
        trainer = Inscription(self)
        trainer._craft_stats.begin("Mark", {})
        trainer._craft_stats.record_result("success", ())
        set_training(self, True)
        trainer._update_stats()
        queue.drain()
        values = self.view.variables
        self.assertEqual(values["attempts"].get(), "1")
        self.assertEqual(values["success"].get(), "100.0% (1 confirmed)")
        self.assertEqual(values["status_bar"].get(), "Crafting Mark")
        self.assertTrue(values["session_clock"].get().startswith("Running"))
        self.assertTrue(self.view.widgets["stat_limit_str"].instate(["disabled"]))
        set_training(self, False)
        queue.drain()
        self.assertEqual(values["session_clock"].get(), "Idle")
        self.assertEqual(values["rate_hint"].get(), "")

    def test_live_values(self):
        """Display distinct modified values and real stat states."""
        from gui.controls import stat_rows

        view = self.view
        for key, value in (
            ("skill_real", "72.7"), ("skill_cap", "100.0"), ("skill_current", "72.7")
        ):
            view.apply(key, value, {})
        self.assertEqual(view.variables["score"].get(), "72.7 / 100.0")
        self.assertNotIn("72.7", view.variables["modified"].get())
        view.apply("skill_current", "77.7", {})
        self.assertEqual(view.variables["modified"].get(), "Current 77.7")
        states = {"str": 2, "dex": 1, "int": 0}
        view.apply("char_stats", stat_rows((100, 25, 100), states=states), {})
        self.assertEqual(view.variables["str_state"].get(), "Locked")
        self.assertEqual(view.variables["dex_state"].get(), "Down")
        self.assertEqual(view.variables["int_state"].get(), "Up")
        view.apply("char_stats", stat_rows(), {})
        self.assertEqual(view.variables["str_state"].get(), "—")
        view.apply("skill_state", "Locked", {})
        self.assertEqual(view.variables["skill_state"].get(), "Locked")
