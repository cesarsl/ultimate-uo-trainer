"""Build the Tk panels and apply queued changes on the GUI thread."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any

from gui.config.window import CHOOSE_SKILL, IMAGES, TEXTS
from gui.controls import SELECTION_BUTTONS, SELECTION_KEYS
from gui.styles import PALETTE
from gui.tooltip import Tooltip
from gui.training_plan import TrainingPlan

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _resolve_asset_path(path_str: str) -> str:
    path = Path(path_str)
    if path.exists():
        return str(path)
    cleaned = path_str.lstrip("./")
    while cleaned.startswith("../"):
        cleaned = cleaned[3:]
    candidate = PROJECT_ROOT / cleaned
    return str(candidate) if candidate.exists() else path_str


class TrainerWidgets:
    """Construct and retain the widgets, Tk variables and flag image."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.widgets: dict[str, tk.Widget] = {}
        self.variables: dict[str, tk.StringVar] = {}
        self._images: dict[str, tk.PhotoImage] = {}
        container = ttk.Frame(self.root, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        self._build_selector(container)
        # Main panels: the training plan gets its own compact panel when present.
        middle = ttk.Frame(container)
        middle.pack(fill=tk.BOTH, expand=True)
        middle.columnconfigure(0, weight=3)
        middle.columnconfigure(1, weight=2)
        middle.rowconfigure(0, weight=1)
        self.widgets["middle"] = middle

        self._build_instructions(middle)
        self._plan = TrainingPlan(middle)
        self._build_stats(middle)
        self._sync_training_plan_visibility()
        self._build_footer()

    def _build_selector(self, container) -> None:
        selector_frame = ttk.Frame(container)
        selector_frame.pack(fill=tk.X, pady=(0, 12))
        ttk.Label(selector_frame, text="Skill", style="Header.TLabel").pack(
            anchor="w", pady=(0, 4)
        )

        combo_var = tk.StringVar(value=CHOOSE_SKILL)
        skill_combo = ttk.Combobox(
            selector_frame,
            textvariable=combo_var,
            values=[CHOOSE_SKILL],
            state="readonly",
        )
        skill_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.variables["skill_combo"] = combo_var
        self.widgets["skill_combo"] = skill_combo
        toggle = ttk.Button(
            selector_frame,
            text="Start",
            width=10,
            style="Start.TButton",
            state=tk.DISABLED,
        )
        toggle.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        self.widgets["toggle"] = toggle
        self._toggle_tip = Tooltip(toggle, "Start training the selected skill.")

    def _build_instructions(self, middle) -> None:
        req_frame = ttk.LabelFrame(middle, text="Setup", padding=12)
        req_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        req_frame.columnconfigure(0, weight=1)
        req_var = tk.StringVar(value=TEXTS.get("default_requirements", ""))
        req_label = ttk.Label(
            req_frame,
            textvariable=req_var,
            justify=tk.LEFT,
            anchor="nw",
            wraplength=420,
        )
        req_label.grid(row=0, column=0, columnspan=2, sticky="new", pady=(0, 6))
        self._details_toggle = ttk.Button(
            req_frame,
            text="Show details",
            style="Details.TButton",
            command=self._toggle_details,
        )
        self._details = ttk.Label(req_frame, justify=tk.LEFT, wraplength=320)
        self._details.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self._details.grid_remove()

        def wrap_text(event):
            """Fit both setup labels to the available panel width."""
            width = max(200, event.width - 32)
            req_label.configure(wraplength=width)
            self._details.configure(wraplength=width)

        req_frame.bind("<Configure>", wrap_text)
        self.variables["requirements_text"] = req_var
        self.widgets["requirements_text"] = req_label

        tips = {
            "pick_target": "Click a target in-game to use it for this skill.",
            "resource_container": (
                "Choose a container outside your backpack for materials and tools."
            ),
            "bank_resources": "Take materials and tools from your open bank box.",
            "output_container": (
                "Choose where to deposit items crafted this run. "
                "A trash barrel discards them."
            ),
            "bank_output": "Deposit items crafted this run in your open bank box.",
        }
        for key, label, row, column in SELECTION_BUTTONS:
            button = ttk.Button(
                req_frame,
                text=label,
                width=-1,
                style="Secondary.TButton",
                state=tk.DISABLED,
            )
            button.grid(
                row=row,
                column=column,
                sticky="w" if key == "pick_target" else "ew",
                padx=(6 if column else 0, 0),
                pady=(5, 0),
            )
            tip = tips[key]
            if key in ("resource_container", "output_container"):
                tip += "\nRight-click or press Delete to clear."
            Tooltip(button, tip)
            button.grid_remove()
            self.widgets[key] = button

    def _toggle_details(self):
        if self._details.winfo_manager():
            self._details.grid_remove()
            self._details_toggle.configure(text="Show details")
        else:
            self._details.grid()
            self._details_toggle.configure(text="Hide details")

    def _build_stats(self, middle) -> None:
        stats_frame = ttk.LabelFrame(middle, text="Training Information", padding=14)
        self.widgets["training_information"] = stats_frame

        flag_path = _resolve_asset_path(IMAGES.get("default_flag", ""))
        flag_img = tk.PhotoImage(file=flag_path)
        self._images["skill_flag"] = flag_img
        flag_label = ttk.Label(stats_frame, image=flag_img, anchor="center")
        flag_label.pack(fill=tk.X, pady=(0, 12))
        self.widgets["skill_flag"] = flag_label

        stats_grid = ttk.Frame(stats_frame, style="Card.TFrame")
        stats_grid.pack(fill=tk.BOTH, expand=True)
        stats_grid.columnconfigure(1, weight=1)

        rows = (
            ("Current", "skill_current", "Value.TLabel"),
            ("Real", "skill_real", "Value.TLabel"),
            ("Cap", "skill_cap", "Value.TLabel"),
            ("Session Gain", "skill_session", "Gold.TLabel"),
            ("Gain / hr", "skill_gain_rate", "Gold.TLabel"),
            ("Str / Dex / Int", "char_stats", "Value.TLabel"),
            ("Stat Total", "stat_total", "Value.TLabel"),
        )
        for idx, (label_text, key, val_style) in enumerate(rows):
            ttk.Label(stats_grid, text=label_text, style="Muted.TLabel").grid(
                row=idx, column=0, sticky="w", padx=(0, 12), pady=4
            )
            var = tk.StringVar(value=TEXTS[f"default_{key}"])
            val_label = ttk.Label(
                stats_grid, textvariable=var, style=val_style, anchor="e"
            )
            val_label.grid(row=idx, column=1, sticky="ew", pady=4)
            self.variables[key] = var
            self.widgets[key] = val_label

        progress = ttk.Progressbar(
            stats_frame,
            style="Gold.Horizontal.TProgressbar",
            orient=tk.HORIZONTAL,
            mode="determinate",
            maximum=100.0,
            value=0.0,
        )
        progress.pack(fill=tk.X, pady=(10, 0))
        self.widgets["skill_progress"] = progress

    def _build_footer(self) -> None:
        footer = tk.Frame(self.root, bg=PALETTE["bg"], padx=16, pady=8)
        footer.pack(side=tk.BOTTOM, fill=tk.X)

        left_cell = tk.Frame(
            footer,
            bg=PALETTE["status_bg"],
            relief=tk.SUNKEN,
            bd=1,
            padx=10,
            pady=4,
        )
        left_cell.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        status_var = tk.StringVar(value="Ready")
        status_bar = ttk.Label(
            left_cell,
            textvariable=status_var,
            style="Status.TLabel",
            anchor="w",
        )
        status_bar.pack(fill=tk.X)
        self.variables["status_bar"] = status_var
        self.widgets["status_bar"] = status_bar

        right_cell = tk.Frame(
            footer,
            bg=PALETTE["status_bg"],
            relief=tk.SUNKEN,
            bd=1,
            padx=10,
            pady=4,
        )
        right_cell.pack(side=tk.RIGHT)

        char_var = tk.StringVar(value="")
        char_label = ttk.Label(
            right_cell,
            textvariable=char_var,
            style="StatusMuted.TLabel",
            anchor="e",
        )
        char_label.pack()
        self.variables["char_name"] = char_var
        self.widgets["char_name"] = char_label

    def _sync_training_plan_visibility(self) -> None:
        """Lay out a compact plan panel only for skills that have brackets."""
        middle = self.widgets["middle"]
        plan_panel = self._plan.panel
        stats_frame = self.widgets["training_information"]
        if not self._plan.visible:
            middle.columnconfigure(0, weight=3)
            middle.columnconfigure(1, weight=2)
            middle.columnconfigure(2, weight=0)
            plan_panel.grid_remove()
            stats_frame.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
            return

        middle.columnconfigure(0, weight=1)
        middle.columnconfigure(1, weight=0)
        middle.columnconfigure(2, weight=0)
        plan_panel.grid(row=0, column=1, sticky="nsew", padx=8)
        stats_frame.grid(row=0, column=2, sticky="nsew", padx=(8, 0))

    def apply(self, key: str, value: Any, kwargs: dict[str, Any]) -> bool:
        """Update one widget and indicate whether its requested size may change."""
        if key == "training_plan":
            if not self._plan.update(**kwargs):
                return False
            self._sync_training_plan_visibility()
            return True
        widget = self.widgets.get(key)
        if widget is None:
            return False

        if key == "skill_combo" and "values" in kwargs:
            values = list(kwargs["values"])
            widget["values"] = values
            if values and self.variables[key].get() not in values:
                self.variables[key].set(values[0])

        if key == "requirements_text":
            details = kwargs.get("details", "")
            self._details.grid_remove()
            self._details.configure(text=details)
            self._details_toggle.configure(text="Show details")
            if details:
                self._details_toggle.grid(row=3, column=0, sticky="w", pady=(8, 0))
            else:
                self._details_toggle.grid_remove()

        if "filename" in kwargs and key == "skill_flag":
            img_path = _resolve_asset_path(kwargs["filename"])
            img = tk.PhotoImage(file=img_path)
            self._images[key] = img
            widget.configure(image=img)

        if "running" in kwargs and key == "toggle":
            running = bool(kwargs["running"])
            self._toggle_tip.text = (
                "Stop the current training session."
                if running
                else "Start training the selected skill."
            )
            widget.configure(
                text="Stop" if running else "Start",
                style="Stop.TButton" if running else "Start.TButton",
                state=tk.NORMAL,
            )

        if key in SELECTION_KEYS:
            if "text" in kwargs:
                widget.configure(text=kwargs["text"])
            if "visible" in kwargs:
                if kwargs["visible"]:
                    # grid_remove remembers the row and padding set at construction.
                    widget.grid()
                else:
                    widget.grid_remove()

        if "disabled" in kwargs:
            enabled = "readonly" if key == "skill_combo" else tk.NORMAL
            widget.configure(state=tk.DISABLED if kwargs["disabled"] else enabled)

        if key == "skill_progress" and value is not None:
            widget.configure(value=float(value))

        if value is not None and key in self.variables:
            self.variables[key].set(str(value))

        return key in SELECTION_KEYS or key in {"requirements_text", "char_name"}
