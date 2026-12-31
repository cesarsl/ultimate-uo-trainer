"""Window and training-plan behavior without a display or Stealth client."""

import threading
import unittest
from unittest.mock import MagicMock, call, patch

from gui.attention import Attention
from gui.model import TrainerWindow
from gui.training_plan import TrainingPlan
from gui.updates import UpdateQueue


class WindowTests(unittest.TestCase):
    """Check the worker-to-Tk boundary and window resizing."""

    def setUp(self):
        """Use the real queue with a stand-in for Tk's event loop."""
        self.window = TrainerWindow.__new__(TrainerWindow)
        self.window.root = MagicMock()
        self.window._resize_pending = False
        self.window._view = MagicMock()
        self.window._view.apply.return_value = False
        self.window._updates = UpdateQueue(self.window.root, self.window._apply_update)

    def test_worker_updates_only_call_tk_when_drained(self):
        """Both public update methods must defer work and preserve ordering."""
        window = self.window

        def post():
            """Send the same messages as a running trainer."""
            window.Element("status_bar").Update("Running")
            window.update_element("toggle", running=True)

        worker = threading.Thread(target=post)
        worker.start()
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        window.root.after.assert_not_called()
        window._view.apply.assert_not_called()

        window._updates.drain()
        self.assertEqual(
            window._view.apply.call_args_list,
            [
                call("status_bar", "Running", {}),
                call("toggle", None, {"running": True}),
            ],
        )
        window.root.after.assert_called_once_with(25, window._updates.drain)

    def test_alert_marks_the_title_only_while_unfocused(self):
        """Always ring; mark a background window until it gets focus."""
        window = self.window
        root = window.root
        window._attention = Attention(root, "Trainer")
        window.Element("alert").Update("Hiding finished")
        root.bell.assert_not_called()
        clear = root.bind_all.call_args.args[1]

        with patch("gui.attention.sys.platform", "win32"), patch(
            "gui.attention._flash_taskbar"
        ) as flash:
            root.tk.call.return_value = ".combo"
            window._updates.flush()
            root.bell.assert_called_once_with()
            root.title.assert_not_called()
            flash.assert_not_called()

            root.tk.call.return_value = ""
            window.Element("alert").Update("Hiding finished")
            window._updates.flush()
            root.title.assert_called_once_with("● Hiding finished - Trainer")
            flash.assert_called_once_with(root)
        clear()
        clear()
        self.assertEqual(root.title.call_count, 2)
        root.title.assert_called_with("Trainer")
        window._view.apply.assert_not_called()

    def test_close_ignores_pending_and_late_updates(self):
        """Closing discards queued work and prevents further timer scheduling."""
        window = self.window
        window.bind_close(lambda: window.Element("status_bar").Update("Stopping"))
        window.Element("toggle").Update(running=True)
        window.root.protocol.call_args.args[1]()
        window._updates.drain()
        window._view.apply.assert_not_called()
        window.root.after.assert_not_called()
        window.root.destroy.assert_called_once()

    def test_window_grows_to_fit_updated_content(self):
        """Coalesce resize requests and grow when the new panel needs more room."""
        window = self.window
        window.root.winfo_width.return_value = 900
        window.root.winfo_height.return_value = 650
        window.root.winfo_reqwidth.return_value = 980
        window.root.winfo_reqheight.return_value = 760
        window._view.apply.return_value = True
        window.Element("requirements_text").Update("Longer instructions")
        window.Element("training_plan").Update(rows=[(25, "Barrel Staves")])
        window._updates.drain()
        window.root.after_idle.assert_called_once_with(window._resize_to_content)
        window._resize_to_content()
        window.root.geometry.assert_called_once_with("980x760")
        self.assertFalse(window._resize_pending)

    def test_stat_limit_spinboxes_bind_arrow_commands_and_commit_events(self):
        """Clicking spinbox arrows must commit stat limits just like walk radius."""
        window = self.window
        widgets = {f"stat_limit_{k}": MagicMock() for k in ("str", "dex", "int")}
        window._view.widgets = widgets
        callback = MagicMock()

        window.bind_stat_limits_changed(callback)

        for widget in widgets.values():
            widget.configure.assert_called_once()
            command = widget.configure.call_args.kwargs["command"]
            bound = {c.args[0] for c in widget.bind.call_args_list}
            self.assertEqual(bound, {"<FocusOut>", "<Return>"})
            command()
        self.assertEqual(callback.call_count, 3)

    def test_pending_field_updates_block_stale_commits_until_drained(self):
        """A second commit before the queue drains must not save stale values."""
        window = self.window
        widgets = {
            "walk_radius": MagicMock(),
            **{f"stat_limit_{k}": MagicMock() for k in ("str", "dex", "int")},
        }
        variables = {
            key: MagicMock(get=MagicMock(return_value="100"))
            for key in widgets
        }

        def _apply(key, value, _kwargs):
            if value is not None and key in variables:
                variables[key].get.return_value = str(value)
            return False

        window._view.widgets = widgets
        window._view.variables = variables
        window._view.apply.side_effect = _apply
        stat_cb = MagicMock()
        radius_cb = MagicMock()
        window.bind_stat_limits_changed(stat_cb)
        window.bind_walk_radius_changed(radius_cb)

        # Queue new character's fields without draining yet.
        window.set_stat_limits({"str": 10})
        window.set_walk_radius(15)

        # Consecutive commits (arrow command + FocusOut) before drain are ignored.
        widgets["stat_limit_str"].configure.call_args.kwargs["command"]()
        focus_out = next(
            c.args[1]
            for c in widgets["stat_limit_dex"].bind.call_args_list
            if c.args[0] == "<FocusOut>"
        )
        focus_out()
        widgets["walk_radius"].configure.call_args.kwargs["command"]()
        stat_cb.assert_not_called()
        radius_cb.assert_not_called()

        # Reading values flushes pending updates so Start sees fresh values.
        self.assertEqual(
            window.get_stat_limits(), {"str": "10", "dex": "0", "int": "0"}
        )
        self.assertEqual(window.get_walk_radius(), "15")

        # After draining/flushing, subsequent edits commit normally.
        widgets["stat_limit_str"].configure.call_args.kwargs["command"]()
        widgets["walk_radius"].configure.call_args.kwargs["command"]()
        stat_cb.assert_called_once()
        radius_cb.assert_called_once()


class TrainingPlanTests(unittest.TestCase):
    """Check bracket labels and incremental row highlighting."""

    def test_bracket_change_reuses_existing_rows(self):
        """At the exclusive threshold, move the highlight without rebuilding."""
        with patch("gui.training_plan.ttk"):
            plan = TrainingPlan(MagicMock())
        tree = plan.tree
        tree.insert.side_effect = ["staves", "stool", "chair"]
        rows = [(25, "Barrel Staves"), (36, "Foot Stool"), (46, "straw chair")]
        self.assertTrue(plan.update(rows=rows, skill_value=24.9))
        self.assertEqual(
            [item.kwargs["values"][0] for item in tree.insert.call_args_list],
            ["0.0–<25.0", "25.0–<36.0", "36.0–<46.0"],
        )
        tree.item.assert_called_once_with("staves", tags=("active",))
        tree.reset_mock()
        self.assertFalse(plan.update(skill_value=25.0))
        self.assertFalse(plan.update(rows=rows, skill_value=25.1))
        self.assertEqual(
            tree.item.call_args_list,
            [call("staves", tags=()), call("stool", tags=("active",))],
        )
        tree.insert.assert_not_called()
        tree.delete.assert_not_called()
        plan.update(skill_value=45.9)
        tree.item.assert_called_with("chair", tags=("active",))
        plan.update(skill_value=46)
        tree.item.assert_called_with("chair", tags=())
        self.assertIsNone(plan._active)
        tree.insert.side_effect = ["staves", "stool", "chair"]
        plan.update(skill_value=5, minimum_skill=10)
        self.assertIsNone(plan._active)
        self.assertTrue(plan.update(rows=[]))
        self.assertFalse(plan.visible)
