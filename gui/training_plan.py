"""Training bracket table and active-row highlighting."""

import tkinter as tk
from tkinter import ttk

from gui.styles import PALETTE


def _range_label(rows, index: int, minimum_skill: float) -> str:
    lower = rows[index - 1][0] if index else minimum_skill
    return f"{lower:.1f}–<{rows[index][0]:.1f}"


class TrainingPlan:
    """Own the optional bracket panel and update highlights without rebuilding it."""

    def __init__(self, middle) -> None:
        self._rows = ()
        self._items = []
        self._active = None
        self._skill_value = 0.0
        self._minimum_skill = 0.0
        plan_panel = ttk.LabelFrame(middle, text="Training plan", padding=10)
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
            stretch=True,
        )
        plan_tree.tag_configure(
            "active",
            background=PALETTE["plan_active"],
            foreground=PALETTE["plan_active_fg"],
            font=("TkDefaultFont", 10, "bold"),
        )
        plan_tree.grid(row=0, column=0, sticky="nsew")
        self.tree = plan_tree
        self._scroll = ttk.Scrollbar(plan_frame, command=plan_tree.yview)
        plan_tree.configure(yscrollcommand=self._scroll.set)

    @property
    def visible(self) -> bool:
        """Show the panel only for skills with a plan."""
        return bool(self._rows)

    def update(self, *, rows=None, skill_value=None, minimum_skill=None) -> bool:
        """Apply plan or skill changes and report whether layout needs updating."""
        changed = False
        normalized = (
            self._rows
            if rows is None
            else tuple((float(limit), str(name)) for limit, name in rows)
        )
        minimum = self._minimum_skill if minimum_skill is None else float(minimum_skill)
        if normalized != self._rows or minimum != self._minimum_skill:
            self._minimum_skill = minimum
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
        self.tree.configure(height=min(6, len(rows)))
        if len(rows) > 6:
            self._scroll.grid(row=0, column=1, sticky="ns")
        else:
            self._scroll.grid_remove()
        for index, (_, name) in enumerate(rows):
            values = (_range_label(rows, index, self._minimum_skill), name)
            self._items.append(self.tree.insert("", tk.END, values=values))

    def _highlight(self) -> None:
        index = None
        if self._skill_value >= self._minimum_skill:
            index = next(
                (
                    i
                    for i, (limit, _) in enumerate(self._rows)
                    if self._skill_value < limit
                ),
                None,
            )
        if index == self._active:
            return
        if self._active is not None:
            self.tree.item(self._items[self._active], tags=())
        if index is not None:
            self.tree.item(self._items[index], tags=("active",))
            self.tree.see(self._items[index])
        self._active = index
