"""Training bracket table and active-row highlighting."""

import tkinter as tk
from tkinter import ttk

from gui.styles import PALETTE


def _range_label(rows, index: int) -> str:
    if len(rows) == 1:
        return "All skill levels"
    lower = rows[index - 1][0] if index else 0.0
    if index == len(rows) - 1:
        return f"{lower:.1f}+"
    return f"{lower:.1f}–<{rows[index][0]:.1f}"


class TrainingPlan:
    """Own the optional bracket panel and update highlights without rebuilding it."""

    def __init__(self, middle) -> None:
        self._rows = ()
        self._items = []
        self._active = None
        self._skill_value = 0.0
        plan_panel = ttk.LabelFrame(middle, text="Brackets / Spells", padding=10)
        plan_panel.columnconfigure(0, weight=1)
        plan_panel.rowconfigure(0, weight=1)
        self.panel = plan_panel
        plan_frame = ttk.Frame(plan_panel, style="Card.TFrame")
        plan_frame.columnconfigure(0, weight=1)
        plan_frame.rowconfigure(0, weight=1)
        plan_frame.grid(row=0, column=0, sticky="nsew")

        longest_plan_label = "Elven Composite Longbow"
        recipe_width = (
            int(middle.tk.call("font", "measure", "TkDefaultFont", longest_plan_label))
            + 20
        )
        plan_tree = ttk.Treeview(
            plan_frame,
            columns=("range", "recipe"),
            show="",
            height=9,
            style="Plan.Treeview",
            selectmode="none",
        )
        plan_tree.column("range", width=100, minwidth=75, stretch=False)
        plan_tree.column(
            "recipe",
            width=recipe_width,
            minwidth=recipe_width,
            stretch=False,
        )
        plan_tree.tag_configure(
            "active",
            background=PALETTE["plan_active"],
            foreground=PALETTE["plan_active_fg"],
            font=("TkDefaultFont", 10, "bold"),
        )
        plan_tree.grid(row=0, column=0, sticky="nsew")
        self.tree = plan_tree

    @property
    def visible(self) -> bool:
        """Show the panel only for skills with a plan."""
        return bool(self._rows)

    def update(self, *, rows=None, skill_value=None) -> bool:
        """Apply plan or skill changes and report whether layout needs updating."""
        changed = False
        if rows is not None:
            normalized = tuple((float(limit), str(name)) for limit, name in rows)
            if normalized != self._rows:
                self._replace_rows(normalized)
                changed = True
        if skill_value is not None:
            self._skill_value = float(skill_value)
        if self._rows:
            self._highlight()
        return changed

    def _replace_rows(self, rows) -> None:
        if self._items:
            self.tree.delete(*self._items)
        self._rows = rows
        self._active = None
        self._items = []
        if not rows:
            return
        self.tree.configure(height=len(rows))
        for index, (_, name) in enumerate(rows):
            values = (_range_label(rows, index), name)
            self._items.append(self.tree.insert("", tk.END, values=values))

    def _highlight(self) -> None:
        index = next(
            (i for i, (limit, _) in enumerate(self._rows) if self._skill_value < limit),
            len(self._rows) - 1,
        )
        if index == self._active:
            return
        if self._active is not None:
            self.tree.item(self._items[self._active], tags=())
        self.tree.item(self._items[index], tags=("active",))
        self._active = index
