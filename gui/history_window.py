"""Window for filtering, charting and exporting saved training sessions."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from gui.history import (
    character_labels,
    export_csv,
    format_duration,
    format_history_rows,
    load_session_history,
)
from gui.history_chart import GainChart
from logger import _LOG_DIR

ALL_SKILLS = "All skills"
ALL_CHARACTERS = "All characters"

_COLUMNS = (
    ("time", "Time (UTC)", 145),
    ("character", "Character", 120),
    ("skill", "Skill", 140),
    ("gain", "Gain", 60),
    ("rate", "Rate", 70),
    ("duration", "Duration", 90),
    ("reason", "Stop reason", 125),
)


class HistoryWindow:
    """Show every saved session, narrowed by skill and character."""

    def __init__(self, parent, directory: Path = _LOG_DIR) -> None:
        self._directory = directory
        self._rows = []
        self._shown = []
        self._characters = {}  # label: character ID
        window = self.window = tk.Toplevel(parent)
        window.title("Session History")
        window.geometry("800x560")
        window.minsize(640, 420)
        window.transient(parent)
        window.bind("<Escape>", lambda _event: window.destroy())
        body = ttk.Frame(window, padding=12)
        body.pack(fill=tk.BOTH, expand=True)

        filters = ttk.Frame(body)
        filters.pack(fill=tk.X, pady=(0, 10))
        self.skill = self._add_filter(filters, "Skill", 20)
        self.character = self._add_filter(filters, "Character", 24)
        self.export_button = ttk.Button(
            filters, text="Export CSV", style="Secondary.TButton", command=self._export
        )
        self.export_button.pack(side=tk.RIGHT, fill=tk.Y)

        ttk.Label(body, text="Total skill gain", style="Muted.TLabel").pack(anchor="w")
        self.chart = GainChart(body)
        self.chart.pack(fill=tk.X, pady=(0, 8))

        self.status = tk.StringVar(master=window)
        ttk.Label(body, textvariable=self.status).pack(
            side=tk.BOTTOM, fill=tk.X, pady=(8, 0)
        )
        frame = ttk.Frame(body)
        frame.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(
            frame, columns=[key for key, *_ in _COLUMNS], show="headings", height=6
        )
        for key, heading, width in _COLUMNS:
            self.tree.heading(key, text=heading)
            self.tree.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.reload()

    def _add_filter(self, parent, label: str, width: int) -> ttk.Combobox:
        ttk.Label(parent, text=label).pack(side=tk.LEFT, padx=(0, 6))
        combo = ttk.Combobox(parent, state="readonly", width=width)
        combo.pack(side=tk.LEFT, padx=(0, 12))
        combo.bind("<<ComboboxSelected>>", lambda _event: self.apply_filters())
        return combo

    def reload(self) -> None:
        """Read the saved sessions again, keeping filters that still apply."""
        self._rows = load_session_history(self._directory)
        labels = character_labels(self._rows)
        self._characters = {label: key for key, label in labels.items()}
        skills = sorted({row.skill for row in self._rows})
        for combo, first, values in (
            (self.skill, ALL_SKILLS, skills),
            (self.character, ALL_CHARACTERS, sorted(self._characters)),
        ):
            combo.configure(values=[first, *values])
            if combo.get() not in values:
                combo.set(first)
        self.apply_filters()

    def apply_filters(self) -> None:
        """Update the chart, table and totals together."""
        skill, character = self.skill.get(), self.character.get()
        rows = self._shown = [
            row
            for row in self._rows
            if skill in (ALL_SKILLS, row.skill)
            and (
                character == ALL_CHARACTERS
                or row.character_id == self._characters[character]
            )
        ]
        self.tree.delete(*self.tree.get_children())
        for values in format_history_rows(rows):
            self.tree.insert("", "end", values=values)
        self.chart.show(rows)
        gain = sum(row.gain for row in rows)
        duration = format_duration(sum(row.elapsed_seconds for row in rows))
        self.status.set(f"{self._count()}, {gain:+.1f} skill in {duration}")
        self.export_button.state(["!disabled" if rows else "disabled"])

    def _count(self) -> str:
        total = len(self._shown)
        return f"{total} session" if total == 1 else f"{total} sessions"

    def _export(self) -> None:
        name = filedialog.asksaveasfilename(
            parent=self.window,
            title="Export session history",
            initialfile="session-history.csv",
            defaultextension=".csv",
            filetypes=(("CSV files", "*.csv"), ("All files", "*")),
        )
        if not name:
            return
        try:
            export_csv(self._shown, Path(name))
        except OSError as exc:
            self.status.set(f"Could not export: {exc.strerror or exc}")
        else:
            self.status.set(f"Exported {self._count()} to {Path(name).name}")


def show_history_window(parent, directory: Path = _LOG_DIR) -> None:
    """Open the history window, or refresh and raise the one already open."""
    existing = getattr(parent, "_uuot_history_window", None)
    if existing is not None:
        try:
            if existing.window.winfo_exists():
                existing.reload()
                existing.window.lift()
                existing.window.focus_set()
                return
        except tk.TclError:
            pass
    parent._uuot_history_window = HistoryWindow(parent, directory)
