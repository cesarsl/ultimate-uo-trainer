"""Tkinter/ttk GUI model for Ultimate UO Trainer."""

from __future__ import annotations

import threading
import tkinter as tk
from collections.abc import Callable
from typing import Any

from gui.attention import Attention
from gui.config.window import MIN_SIZE, SIZE, TITLE
from gui.styles import configure_styles
from gui.updates import ElementProxy, UpdateQueue
from gui.widgets import TrainerWidgets

# Fields whose queued updates must land before an edit is read or saved.
_PENDING_GROUPS = ("stat_limits", "walk_radius", "health_limit")


class TrainerWindow:
    """Main tkinter/ttk window for Ultimate UO Trainer."""

    def __init__(
        self,
        title: str = TITLE,
        size: tuple[int, int] = SIZE,
        min_size: tuple[int, int] = MIN_SIZE,
    ) -> None:
        self.root = tk.Tk()
        self.root.title(title)
        self.root.geometry(f"{size[0]}x{size[1]}")
        self._resize_pending = False
        self._pending_lock = threading.Lock()
        self._pending_fields = dict.fromkeys(_PENDING_GROUPS, 0)
        self._attention = Attention(self.root, title)
        configure_styles(self.root)
        self._view = TrainerWidgets(self.root)
        self._updates = UpdateQueue(self.root, self._apply_update)

        self.root.update_idletasks()
        req_w = max(size[0], self.root.winfo_reqwidth())
        req_h = max(size[1], self.root.winfo_reqheight())
        pos_x = max(0, (self.root.winfo_screenwidth() - req_w) // 2)
        pos_y = max(0, (self.root.winfo_screenheight() - req_h) // 2)
        self.root.geometry(f"{req_w}x{req_h}+{pos_x}+{pos_y}")
        self.root.minsize(
            max(min_size[0], self.root.winfo_reqwidth()),
            max(min_size[1], self.root.winfo_reqheight()),
        )

    def Element(self, key: str) -> ElementProxy:
        """Return a thread-safe proxy for the widget identified by key."""
        return ElementProxy(self._updates, key)

    def update_element(self, key: str, value: Any = None, **kwargs: Any) -> None:
        """Queue a widget update without accessing Tk from a worker thread."""
        self._updates.post(key, value, **kwargs)

    def _adjust_pending(self, group: str, delta: int) -> None:
        lock = getattr(self, "_pending_lock", None)
        if lock is None:
            lock = self._pending_lock = threading.Lock()
        with lock:
            counts = getattr(self, "_pending_fields", None)
            if counts is None:
                counts = self._pending_fields = dict.fromkeys(_PENDING_GROUPS, 0)
            counts[group] = max(0, counts[group] + delta)

    def _has_pending(self, group: str) -> bool:
        lock = getattr(self, "_pending_lock", None)
        if lock is None:
            return False
        with lock:
            counts = getattr(self, "_pending_fields", None)
            return bool(counts and counts[group])

    def _apply_update(self, key: str, value: Any, kwargs: dict[str, Any]) -> None:
        if key == "alert":
            self._attention.alert(value)
            return
        if value is not None:
            if key in ("stat_limit_str", "stat_limit_dex", "stat_limit_int"):
                self._adjust_pending("stat_limits", -1)
            elif key in _PENDING_GROUPS:
                self._adjust_pending(key, -1)
        if self._view.apply(key, value, kwargs):
            self._schedule_content_resize()

    def _schedule_content_resize(self) -> None:
        """Schedule a window growth check after Tk recalculates widget sizes."""
        if self._updates.closed or self._resize_pending:
            return
        self._resize_pending = True
        self.root.after_idle(self._resize_to_content)

    def _resize_to_content(self) -> None:
        """Grow the window when updated content needs more space."""
        self._resize_pending = False
        if self._updates.closed:
            return

        self.root.update_idletasks()
        width = max(self.root.winfo_width(), self.root.winfo_reqwidth())
        height = max(self.root.winfo_height(), self.root.winfo_reqheight())
        if width != self.root.winfo_width() or height != self.root.winfo_height():
            self.root.geometry(f"{width}x{height}")

    def get_skill_choice(self) -> str:
        """Return the currently selected skill name."""
        return self._view.variables["skill_combo"].get()

    def get_stat_limits(self) -> dict[str, str]:
        """Return the editable STR, DEX and INT targets."""
        if self._has_pending("stat_limits"):
            self._updates.flush()
        return {
            key: self._view.variables[f"stat_limit_{key}"].get()
            for key in ("str", "dex", "int")
        }

    def set_stat_limits(self, limits: dict) -> None:
        """Show a character's saved stat targets."""
        self._adjust_pending("stat_limits", 3)
        for key in ("str", "dex", "int"):
            value = limits.get(key, 0)
            self.Element(f"stat_limit_{key}").Update(str(value))

    def get_walk_radius(self) -> str:
        """Return the editable walking radius."""
        if self._has_pending("walk_radius"):
            self._updates.flush()
        return self._view.variables["walk_radius"].get()

    def set_walk_radius(self, radius: int) -> None:
        """Show a character's saved walking radius."""
        self._adjust_pending("walk_radius", 1)
        self.Element("walk_radius").Update(str(radius))

    def bind_walk_radius_changed(self, callback: Callable[[], None]) -> None:
        """Save the radius when a user commits an edited spinbox."""
        self._bind_spinbox("walk_radius", callback)

    def get_health_limit(self) -> str:
        """Return the editable health limit for gathering."""
        if self._has_pending("health_limit"):
            self._updates.flush()
        return self._view.variables["health_limit"].get()

    def set_health_limit(self, percent: int) -> None:
        """Show a character's saved health limit."""
        self._adjust_pending("health_limit", 1)
        self.Element("health_limit").Update(str(percent))

    def bind_health_limit_changed(self, callback: Callable[[], None]) -> None:
        """Save the health limit when a user commits an edited spinbox."""
        self._bind_spinbox("health_limit", callback)

    def _bind_spinbox(self, key: str, callback: Callable[[], None]) -> None:
        widget = self._view.widgets[key]

        def _on_commit(_event=None) -> None:
            if self._has_pending(key):
                return
            callback()

        widget.configure(command=_on_commit)
        for event in ("<FocusOut>", "<Return>"):
            widget.bind(event, _on_commit, add="+")

    def get_resume(self) -> bool:
        """Return whether to resume training after a disconnect."""
        return bool(self._view.variables["resume"].get())

    def set_resume(self, enabled: bool) -> None:
        """Show a character's saved choice to resume after a disconnect."""
        self.Element("resume").Update(enabled)

    def bind_resume_changed(self, callback: Callable[[], None]) -> None:
        """Save the choice when the user ticks or clears the checkbox."""
        self._view.widgets["resume"].configure(command=callback)

    def bind_stat_limits_changed(self, callback: Callable[[], None]) -> None:
        """Save limits when a user commits an edited spinbox."""
        for key in ("str", "dex", "int"):
            widget = self._view.widgets[f"stat_limit_{key}"]

            def _on_commit(_event=None) -> None:
                if self._has_pending("stat_limits"):
                    return
                callback()

            widget.configure(command=_on_commit)
            widget.bind("<FocusOut>", _on_commit, add="+")
            widget.bind("<Return>", _on_commit, add="+")

    def bind_skill_selected(self, callback: Callable[[str], None]) -> None:
        """Bind a callback for skill dropdown selection changes."""
        combo = self._view.widgets["skill_combo"]

        def _on_selected(_evt) -> None:
            combo.selection_clear()
            self.root.focus_set()
            callback(self.get_skill_choice())

        combo.bind("<<ComboboxSelected>>", _on_selected)

    def bind_toggle(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the Start/Stop toggle button."""
        self._view.widgets["toggle"].configure(command=callback)

    def bind_queue(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the multi-skill Queue button."""
        self._view.widgets["queue"].configure(command=callback)

    def bind_history(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the session History button."""
        self._view.widgets["history"].configure(command=callback)

    def bind_sell(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the Sell button."""
        self._view.widgets["sell"].configure(command=callback)

    def open_sell_window(self, character_id: str, container: int, start_run):
        """Open the modal selling window and return it."""
        from gui.sell import SellWindow

        return SellWindow(self.root, character_id, container, start_run)

    def bind_tidy(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the Tidy button."""
        self._view.widgets["tidy"].configure(command=callback)

    def open_tidy_window(self, character_id: str, settings, start_run):
        """Open the modal tidying window and return it."""
        from gui.tidy import TidyWindow

        return TidyWindow(self.root, character_id, settings, start_run)

    def prompt_queue_steps(self, skill_names: list[str], initial=None):
        """Open the modal skill-queue builder dialog."""
        from gui.queue_dialog import prompt_queue_steps

        return prompt_queue_steps(self.root, skill_names, initial)

    def bind_pick_target(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the Pick Target button."""
        self._view.widgets["pick_target"].configure(command=callback)

    def bind_resource_container(self, callback: Callable[[], None]) -> None:
        """Bind the resource-container picker."""
        self._view.widgets["resource_container"].configure(command=callback)

    def bind_bank_resources(self, callback: Callable[[], None]) -> None:
        """Bind the resource bank-box shortcut."""
        self._view.widgets["bank_resources"].configure(command=callback)

    def bind_output_container(self, callback: Callable[[], None]) -> None:
        """Bind the output-container picker."""
        self._view.widgets["output_container"].configure(command=callback)

    def bind_clear_container(self, key: str, callback: Callable[[], None]) -> None:
        """Clear a focused or right-clicked container without opening the picker."""
        button = self._view.widgets[key]
        for event in ("<Button-3>", "<Delete>"):
            button.bind(event, lambda _event: callback(), add="+")

    def bind_bank_output(self, callback: Callable[[], None]) -> None:
        """Bind the output bank-box shortcut."""
        self._view.widgets["bank_output"].configure(command=callback)

    def bind_close(self, callback: Callable[[], None]) -> None:
        """Bind a cleanup callback for the window close event."""

        def _on_close() -> None:
            self._updates.close()
            callback()
            self.root.destroy()

        self.root.protocol("WM_DELETE_WINDOW", _on_close)

    def mainloop(self) -> None:
        """Start the Tkinter event loop."""
        self.root.after(0, self._updates.drain)
        self.root.mainloop()
