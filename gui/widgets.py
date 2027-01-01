"""Build the Tk panels and apply queued changes on the GUI thread."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any

from gui.config.window import CHOOSE_SKILL, IMAGES, TEXTS
from gui.controls import SELECTION_BUTTONS, SELECTION_KEYS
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
        self._build_progress(container)
        middle = ttk.Frame(container)
        middle.pack(fill=tk.BOTH, expand=True)
        middle.columnconfigure((0, 1), weight=1, uniform="panel")
        middle.rowconfigure(0, weight=1)
        self._build_instructions(middle)
        self._plan = TrainingPlan(middle)
        self._build_stats(middle)
        self._build_crafting(middle)
        self._crafting = False
        self._layout()
        self._build_footer()

    def _value(self, parent, key, default="—", style="Value.TLabel", **options):
        var = tk.StringVar(value=default)
        label = ttk.Label(parent, textvariable=var, style=style, **options)
        self.variables[key] = var
        self.widgets[key] = label
        return label

    def _flag(self, filename):
        image = tk.PhotoImage(file=_resolve_asset_path(filename))
        self._images["skill_flag"] = image.subsample(2)
        self.widgets["skill_flag"].configure(image=self._images["skill_flag"])

    def _build_selector(self, container) -> None:
        selector_frame = ttk.Frame(container)
        selector_frame.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(selector_frame, text="Skill", style="Header.TLabel").pack(
            side=tk.LEFT, padx=(0, 10)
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
        self._value(selector_frame, "session_clock", "Idle", "Muted.TLabel").pack(
            side=tk.LEFT, padx=16
        )
        self._value(selector_frame, "char_name", "", "Header.TLabel").pack(
            side=tk.LEFT, padx=8
        )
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
        history = ttk.Button(
            selector_frame,
            text="History",
            width=-1,
            style="Secondary.TButton",
        )
        history.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 0))
        self.widgets["history"] = history
        Tooltip(history, "View all finished training sessions.")
        queue = ttk.Button(
            selector_frame,
            text="Queue",
            width=-1,
            style="Secondary.TButton",
        )
        queue.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 0))
        self.widgets["queue"] = queue
        Tooltip(queue, "Run several skills in sequence (e.g. Hiding:30, Stealth:100).")
        sell = ttk.Button(
            selector_frame,
            text="Sell",
            width=-1,
            style="Secondary.TButton",
        )
        sell.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 0))
        self.widgets["sell"] = sell
        Tooltip(sell, "Choose crafted items to sell to a nearby vendor.")
        tidy = ttk.Button(
            selector_frame,
            text="Tidy",
            width=-1,
            style="Secondary.TButton",
        )
        tidy.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 0))
        self.widgets["tidy"] = tidy
        Tooltip(tidy, "Sort loose backpack items into bags or a chest.")

    def _build_instructions(self, middle) -> None:
        req_frame = ttk.LabelFrame(middle, text="Setup", padding=12)
        self._setup = req_frame
        req_frame.columnconfigure(0, weight=1)
        body = ttk.Frame(req_frame)
        body.grid(row=0, column=0, columnspan=2, sticky="new", pady=(0, 6))
        body.columnconfigure(1, weight=1)
        self._setup_body = body
        self._setup_row_widgets: list[tuple[ttk.Label, ttk.Label]] = []
        self._setup_plain_wrap = 420
        self._setup_value_wrap = 340
        req_var = tk.StringVar(value=TEXTS.get("default_requirements", ""))
        req_label = ttk.Label(
            body,
            textvariable=req_var,
            justify=tk.LEFT,
            anchor="nw",
            wraplength=self._setup_plain_wrap,
        )
        req_label.grid(row=0, column=0, columnspan=2, sticky="new")
        self._setup_plain = req_label
        self._details_toggle = ttk.Button(
            req_frame,
            text="Show details",
            style="Details.TButton",
        )
        self._details = Tooltip(self._details_toggle, "", wraplength=360)
        self._details_toggle.configure(command=self._details.show)
        self.root.bind("<Escape>", self._details.hide, add="+")
        self._details_toggle.bind("<FocusOut>", self._details.hide, add="+")

        def wrap_text(event):
            """Fit the setup labels to the available panel width."""
            self._setup_plain_wrap = max(200, event.width - 32)
            self._setup_value_wrap = max(160, event.width - 104)
            req_label.configure(wraplength=self._setup_plain_wrap)
            for _, value_label in self._setup_row_widgets:
                value_label.configure(wraplength=self._setup_value_wrap)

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
                "Choose where to deposit items made or gathered this run. "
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
            if key in ("pick_target", "resource_container", "output_container"):
                tip += "\nRight-click or press Delete to clear."
            Tooltip(button, tip)
            button.grid_remove()
            self.widgets[key] = button
        self._build_walk_radius(req_frame)
        resume_var = tk.BooleanVar(value=False)
        resume = ttk.Checkbutton(
            req_frame, text="Resume after a disconnect", variable=resume_var
        )
        resume.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        Tooltip(
            resume,
            "Wait up to 10 minutes for Stealth to reconnect, check your "
            "character and containers, then continue. Also applies to Queue.",
        )
        self.variables["resume"] = resume_var
        self.widgets["resume"] = resume

    def _build_walk_radius(self, parent) -> None:
        row = ttk.Frame(parent)
        ttk.Label(row, text="Walk radius (tiles)").pack(side=tk.LEFT, padx=(0, 6))
        var = tk.StringVar(value="20")
        control = ttk.Spinbox(row, from_=2, to=50, width=4, textvariable=var)
        control.pack(side=tk.LEFT)
        Tooltip(control, "How far from where training starts to look for spots.")
        ttk.Label(row, text="Stop below health (%)").pack(
            side=tk.LEFT, padx=(16, 6)
        )
        limit_var = tk.StringVar(value="50")
        limit = ttk.Spinbox(
            row, from_=0, to=95, increment=5, width=4, textvariable=limit_var
        )
        limit.pack(side=tk.LEFT)
        Tooltip(
            limit,
            "Stop, alert you and try to run away when health drops below this, "
            "or when a sea serpent surfaces. 0 turns this off.",
        )
        row.grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
        row.grid_remove()
        self._radius_row = row
        self.variables["health_limit"] = limit_var
        self.widgets["health_limit"] = limit
        self.variables["walk_radius"] = var
        self.widgets["walk_radius"] = control

    def _build_progress(self, parent):
        frame = ttk.LabelFrame(parent, padding=(12, 10))
        frame.pack(fill=tk.X, pady=(0, 10))
        self.widgets["skill_flag"] = ttk.Label(frame)
        self._flag(IMAGES["default_flag"])
        self.widgets["skill_flag"].grid(row=0, column=0, rowspan=2, padx=(0, 12))
        frame.columnconfigure((2, 3, 4), weight=1, uniform="metric")
        self._value(frame, "score", "—", "Score.TLabel").grid(
            row=0, column=1, sticky="w", padx=(0, 20)
        )
        self._value(frame, "modified", "Real skill / cap", "Muted.TLabel").grid(
            row=1, column=1, sticky="w"
        )
        self._scores = dict.fromkeys(("skill_current", "skill_real", "skill_cap"), "-")
        bar = ttk.Progressbar(frame, style="Gold.Horizontal.TProgressbar")
        bar.grid(row=0, column=2, columnspan=2, sticky="ew")
        self.widgets["skill_progress"] = bar
        state = ttk.Frame(frame)
        state.grid(row=0, column=4)
        ttk.Label(state, text="State").pack(side=tk.LEFT)
        self._value(state, "skill_state", style="Muted.TLabel").pack(
            side=tk.LEFT, padx=(7, 0)
        )
        for col, (key, title) in enumerate((
            ("skill_session", "Session gain"),
            ("skill_gain_rate", "Est. gain/hr"),
            ("skill_eta", "Time to cap"),
        ), 2):
            cell = ttk.Frame(frame)
            cell.grid(row=1, column=col, pady=(4, 0))
            ttk.Label(cell, text=title).pack(side=tk.LEFT)
            self._value(cell, key, TEXTS["default_" + key], "Muted.TLabel").pack(
                side=tk.LEFT, padx=(7, 0)
            )

    def _build_crafting(self, middle):
        frame = ttk.LabelFrame(middle, text="Crafting session", padding=12)
        self._craft_panel = frame
        frame.columnconfigure(1, weight=1)
        for i, (key, title) in enumerate((
            ("attempts", "Attempts"),
            ("pace", "Attempts per hour"),
            ("success", "Success rate"),
            ("units", "Material units used"),
        )):
            frame.rowconfigure(i, weight=1)
            ttk.Label(frame, text=title, style="Muted.TLabel").grid(
                row=i, column=0, sticky="w", pady=4
            )
            self._value(frame, key).grid(row=i, column=1, sticky="e")

    def _build_stats(self, middle):
        frame = ttk.LabelFrame(middle, text="Character stats", padding=12)
        self._stats = frame
        for col, title in enumerate(("Stat", "Current", "Limit", "State")):
            frame.columnconfigure(col, weight=1)
            ttk.Label(frame, text=title, style="Muted.TLabel").grid(
                row=0, column=col, sticky="w", pady=(0, 4)
            )
        for row, key in enumerate(("str", "dex", "int"), 1):
            ttk.Label(frame, text=key.upper()).grid(row=row, column=0, sticky="w")
            self._value(frame, key).grid(row=row, column=1, sticky="w")
            name = "stat_limit_" + key
            var = tk.StringVar(value="0")
            control = ttk.Spinbox(frame, from_=0, to=255, width=4, textvariable=var)
            control.grid(row=row, column=2, sticky="w", pady=2)
            self.variables[name] = var
            self.widgets[name] = control
            self._value(frame, key + "_state").grid(row=row, column=3, sticky="w")
        ttk.Separator(frame).grid(row=4, columnspan=4, sticky="ew", pady=6)
        ttk.Label(frame, text="Total", style="Muted.TLabel").grid(
            row=5, column=0, sticky="w"
        )
        self._value(frame, "stat_total").grid(row=5, column=1, sticky="w")
        ttk.Label(frame, text="0 disables a limit").grid(row=5, column=2, columnspan=2)

    def _build_footer(self):
        footer = ttk.Frame(self.root, style="Status.TFrame", padding=(14, 7))
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        self._value(footer, "rate_hint", "", "StatusMuted.TLabel").pack(side=tk.RIGHT)
        self._value(footer, "queue_progress", "", "StatusMuted.TLabel").pack(
            side=tk.LEFT
        )
        self._value(footer, "status_bar", "Ready", "Status.TLabel", anchor="w").pack(
            fill=tk.X, expand=True
        )

    def _set_setup_rows(self, rows) -> None:
        for label_widget, value_widget in self._setup_row_widgets:
            label_widget.destroy()
            value_widget.destroy()
        self._setup_row_widgets.clear()
        if not rows:
            self._setup_plain.grid(row=0, column=0, columnspan=2, sticky="new")
            return
        self._setup_plain.grid_remove()
        for idx, (label, text) in enumerate(rows):
            pad_top = 0 if idx == 0 else 4
            key_label = ttk.Label(
                self._setup_body,
                text=label,
                style="Muted.TLabel",
                anchor="nw",
            )
            key_label.grid(
                row=idx, column=0, sticky="nw", padx=(0, 12), pady=(pad_top, 0)
            )
            value_label = ttk.Label(
                self._setup_body,
                text=text,
                justify=tk.LEFT,
                anchor="nw",
                wraplength=self._setup_value_wrap,
            )
            value_label.grid(row=idx, column=1, sticky="new", pady=(pad_top, 0))
            self._setup_row_widgets.append((key_label, value_label))

    def _layout(self):
        plan = self._plan.visible
        self._setup.grid(
            row=0, column=0, sticky="nsew", padx=(0, 6),
            rowspan=2 if plan and not self._crafting else 1,
        )
        if plan:
            self._plan.panel.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        else:
            self._plan.panel.grid_remove()
        if self._crafting:
            self._craft_panel.grid(
                row=1, column=0, sticky="nsew", padx=(0, 6), pady=(10, 0)
            )
        else:
            self._craft_panel.grid_remove()
        self._stats.grid(
            row=int(plan), column=1, sticky="nsew", padx=(6, 0),
            rowspan=2 if self._crafting and not plan else 1,
            pady=(10 if plan else 0, 0),
        )

    def apply(self, key: str, value: Any, kwargs: dict[str, Any]) -> bool:
        """Update one widget and indicate whether its requested size may change."""
        if key == "training_plan":
            if not self._plan.update(**kwargs):
                return False
            self._layout()
            return True
        if key in self._scores:
            self._scores[key] = value
            current, real, cap = self._scores.values()
            self.variables["score"].set(f"{real} / {cap}")
            detail = f"Current {current}" if current != real else "Real skill / cap"
            self.variables["modified"].set(detail)
            return False
        if key in ("char_stats", "craft_summary"):
            for field, text in value.items():
                self.variables[field].set(text)
            return False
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
            rows = kwargs.get("rows")
            self._crafting = kwargs.get("crafting", False)
            self._set_setup_rows(rows)
            if value is None and rows:
                value = "\n".join(f"{label}: {text}" for label, text in rows)
            self._layout()
            self._details.hide()
            self._details.text = details
            if details:
                self._details_toggle.grid(row=3, column=0, sticky="w", pady=(8, 0))
            else:
                self._details_toggle.grid_remove()

        if "filename" in kwargs and key == "skill_flag":
            self._flag(kwargs["filename"])

        if "running" in kwargs and key == "toggle":
            running = bool(kwargs["running"])
            self.widgets["session_clock"].configure(
                style="Running.TLabel" if running else "Muted.TLabel"
            )
            self.variables["session_clock"].set("Running" if running else "Idle")
            if not running:
                self.variables["rate_hint"].set("")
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

        if key == "walk_radius" and "visible" in kwargs:
            if kwargs["visible"]:
                self._radius_row.grid()
            else:
                self._radius_row.grid_remove()

        if "disabled" in kwargs:
            enabled = "readonly" if key == "skill_combo" else tk.NORMAL
            widget.configure(state=tk.DISABLED if kwargs["disabled"] else enabled)

        if key == "skill_progress" and value is not None:
            widget.configure(value=float(value))

        if value is not None and key in self.variables:
            self.variables[key].set(str(value))

        return key in SELECTION_KEYS or key in {
            "requirements_text", "char_name", "walk_radius", "health_limit"
        }
