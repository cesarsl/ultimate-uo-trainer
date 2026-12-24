"""Window and training-plan behavior without a display or Stealth client."""

import threading
import unittest
from unittest.mock import MagicMock, call, patch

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
