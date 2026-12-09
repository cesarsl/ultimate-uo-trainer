"""Tkinter/ttk GUI model for Ultimate UO Trainer."""

import datetime as dt
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Dict, Tuple

from gui.config.window import IMAGES, SIZE, TEXTS, TITLE

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_PALETTE = {
    "bg": "#efe6de",
    "surface": "#efe6de",
    "border": "#c5b3a1",
    "fg": "#463527",
    "muted": "#6e5a49",
    "gold": "#8c5e14",
    "char_fg": "#72685f",
    "accent": "#b89b6a",
    "start": "#cfd9c6",
    "start_active": "#c1cfb4",
    "start_fg": "#2b472a",
    "stop": "#dfc5be",
    "stop_active": "#d4b4ab",
    "stop_fg": "#6b2623",
    "disabled_bg": "#e4d7ca",
    "disabled_fg": "#8f7e6e",
    "status_bg": "#d9cab9",
}


def _resolve_asset_path(path_str: str) -> str:
    path = Path(path_str)
    if path.exists():
        return str(path)
    cleaned = path_str.lstrip("./")
    while cleaned.startswith("../"):
        cleaned = cleaned[3:]
    candidate = PROJECT_ROOT / cleaned
    return str(candidate) if candidate.exists() else path_str


class _ElementProxy:
    """Thread-safe PySimpleGUI-compatible wrapper around a tkinter/ttk widget."""

    def __init__(self, window: "TrainerWindow", key: str) -> None:
        self._window = window
        self._key = key

    def Update(self, value: Any = None, **kwargs: Any) -> None:
        """Queue a thread-safe update for this UI element."""
        self._window.update_element(self._key, value=value, **kwargs)

    update = Update


class TrainerWindow:
    """Main tkinter/ttk window for Ultimate UO Trainer."""

    def __init__(
        self,
        title: str = TITLE,
        size: Tuple[int, int] = SIZE,
    ) -> None:
        self.root = tk.Tk()
        self.root.title(title)
        self.root.geometry(f"{size[0]}x{size[1]}")
        self.root.minsize(size[0], size[1])
        self.root.configure(bg=_PALETTE["bg"])

        self._widgets: Dict[str, tk.Widget] = {}
        self._vars: Dict[str, tk.StringVar] = {}
        self._images: Dict[str, tk.PhotoImage] = {}
        self._closing = False

        self._configure_styles()
        self._build_ui()

        self.root.update_idletasks()
        req_w = max(size[0], self.root.winfo_reqwidth())
        req_h = max(size[1], self.root.winfo_reqheight())
        pos_x = max(0, (self.root.winfo_screenwidth() - req_w) // 2)
        pos_y = max(0, (self.root.winfo_screenheight() - req_h) // 2)
        self.root.geometry(f"{req_w}x{req_h}+{pos_x}+{pos_y}")
        self.root.minsize(req_w, req_h)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        base_font = ("TkDefaultFont", 10)
        bold_font = ("TkDefaultFont", 10, "bold")
        title_font = ("TkDefaultFont", 11, "bold")

        style.configure(
            ".",
            background=_PALETTE["bg"],
            foreground=_PALETTE["fg"],
            font=base_font,
        )
        style.configure("TFrame", background=_PALETTE["bg"])
        style.configure("Card.TFrame", background=_PALETTE["surface"])
        style.configure(
            "TLabelframe",
            background=_PALETTE["surface"],
            bordercolor=_PALETTE["border"],
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "TLabelframe.Label",
            background=_PALETTE["surface"],
            foreground=_PALETTE["gold"],
            font=title_font,
        )
        style.configure(
            "TLabel",
            background=_PALETTE["surface"],
            foreground=_PALETTE["fg"],
        )
        style.configure(
            "Muted.TLabel",
            background=_PALETTE["surface"],
            foreground=_PALETTE["muted"],
            font=bold_font,
        )
        style.configure(
            "Value.TLabel",
            background=_PALETTE["surface"],
            foreground=_PALETTE["fg"],
            font=base_font,
        )
        style.configure(
            "Gold.TLabel",
            background=_PALETTE["surface"],
            foreground=_PALETTE["gold"],
            font=base_font,
        )
        style.configure(
            "Header.TLabel",
            background=_PALETTE["bg"],
            foreground=_PALETTE["muted"],
            font=bold_font,
        )
        style.configure("Status.TFrame", background=_PALETTE["status_bg"])
        style.configure(
            "Status.TLabel",
            background=_PALETTE["status_bg"],
            foreground=_PALETTE["fg"],
            font=("TkDefaultFont", 9),
        )
        style.configure(
            "StatusMuted.TLabel",
            background=_PALETTE["status_bg"],
            foreground=_PALETTE["char_fg"],
            font=("TkDefaultFont", 9, "bold"),
        )
        self.root.option_add("*TCombobox*Listbox.background", _PALETTE["surface"])
        self.root.option_add("*TCombobox*Listbox.foreground", _PALETTE["fg"])
        self.root.option_add(
            "*TCombobox*Listbox.selectBackground", _PALETTE["status_bg"]
        )
        self.root.option_add("*TCombobox*Listbox.selectForeground", _PALETTE["fg"])

        style.configure(
            "TCombobox",
            fieldbackground=_PALETTE["surface"],
            background=_PALETTE["status_bg"],
            foreground=_PALETTE["fg"],
            arrowcolor=_PALETTE["fg"],
            bordercolor=_PALETTE["border"],
            lightcolor=_PALETTE["surface"],
            darkcolor=_PALETTE["border"],
            arrowsize=18,
            padding=(10, 7),
        )
        style.map(
            "TCombobox",
            fieldbackground=[
                ("readonly", _PALETTE["surface"]),
                ("disabled", _PALETTE["disabled_bg"]),
            ],
            foreground=[
                ("readonly", _PALETTE["fg"]),
                ("disabled", _PALETTE["disabled_fg"]),
            ],
            selectbackground=[("readonly", _PALETTE["surface"])],
            selectforeground=[("readonly", _PALETTE["fg"])],
            bordercolor=[("focus", _PALETTE["accent"])],
        )
        style.configure(
            "Start.TButton",
            background=_PALETTE["start"],
            foreground=_PALETTE["start_fg"],
            bordercolor=_PALETTE["border"],
            borderwidth=1,
            padding=(14, 9),
            font=bold_font,
        )
        style.map(
            "Start.TButton",
            background=[
                ("disabled", _PALETTE["disabled_bg"]),
                ("active", _PALETTE["start_active"]),
            ],
            foreground=[("disabled", _PALETTE["disabled_fg"])],
        )
        style.configure(
            "Stop.TButton",
            background=_PALETTE["stop"],
            foreground=_PALETTE["stop_fg"],
            bordercolor=_PALETTE["border"],
            borderwidth=1,
            padding=(14, 9),
            font=bold_font,
        )
        style.map(
            "Stop.TButton",
            background=[
                ("disabled", _PALETTE["disabled_bg"]),
                ("active", _PALETTE["stop_active"]),
            ],
            foreground=[("disabled", _PALETTE["disabled_fg"])],
        )
        style.configure(
            "Secondary.TButton",
            background=_PALETTE["disabled_bg"],
            foreground=_PALETTE["fg"],
            bordercolor=_PALETTE["border"],
            borderwidth=1,
            padding=(12, 9),
            font=bold_font,
        )
        style.map(
            "Secondary.TButton",
            background=[
                ("disabled", _PALETTE["disabled_bg"]),
                ("active", _PALETTE["status_bg"]),
            ],
            foreground=[("disabled", _PALETTE["disabled_fg"])],
        )
        style.configure(
            "Gold.Horizontal.TProgressbar",
            troughcolor=_PALETTE["status_bg"],
            background=_PALETTE["accent"],
            bordercolor=_PALETTE["border"],
            thickness=10,
        )

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        # Skill selector
        selector_frame = ttk.Frame(container)
        selector_frame.pack(fill=tk.X, pady=(0, 12))
        ttk.Label(selector_frame, text="Skill", style="Header.TLabel").pack(
            anchor="w", pady=(0, 4)
        )

        combo_var = tk.StringVar(value="Choose a skill...")
        skill_combo = ttk.Combobox(
            selector_frame,
            textvariable=combo_var,
            values=["Choose a skill..."],
            state="readonly",
        )
        skill_combo.pack(fill=tk.X)
        self._vars["skill_combo"] = combo_var
        self._widgets["skill_combo"] = skill_combo

        # Middle split frames
        middle = ttk.Frame(container)
        middle.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
        middle.columnconfigure(0, weight=1, uniform="pane")
        middle.columnconfigure(1, weight=1, uniform="pane")
        middle.rowconfigure(0, weight=1)

        # Left: Instructions
        req_frame = ttk.LabelFrame(middle, text="Instructions", padding=14)
        req_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        req_var = tk.StringVar(value=TEXTS.get("default_requirements", ""))
        req_label = ttk.Label(
            req_frame,
            textvariable=req_var,
            justify=tk.LEFT,
            anchor="nw",
            wraplength=260,
        )
        req_label.pack(fill=tk.BOTH, expand=True)
        self._vars["requirements_text"] = req_var
        self._widgets["requirements_text"] = req_label

        pick_btn = ttk.Button(
            req_frame,
            text="Pick Target",
            style="Secondary.TButton",
            state=tk.DISABLED,
        )
        pick_btn.pack(fill=tk.X, pady=(12, 0))
        self._widgets["pick_target"] = pick_btn

        # Right: Training Information
        stats_frame = ttk.LabelFrame(
            middle, text="Training Information", padding=14
        )
        stats_frame.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        flag_path = _resolve_asset_path(IMAGES.get("default_flag", ""))
        flag_img = tk.PhotoImage(file=flag_path)
        self._images["skill_flag"] = flag_img
        flag_label = ttk.Label(stats_frame, image=flag_img, anchor="center")
        flag_label.pack(fill=tk.X, pady=(0, 12))
        self._widgets["skill_flag"] = flag_label

        stats_grid = ttk.Frame(stats_frame, style="Card.TFrame")
        stats_grid.pack(fill=tk.BOTH, expand=True)
        stats_grid.columnconfigure(1, weight=1)

        rows = [
            (
                "Current",
                "skill_current",
                TEXTS.get("default_skill_current", ""),
                "Value.TLabel",
            ),
            (
                "Real",
                "skill_real",
                TEXTS.get("default_skill_real", ""),
                "Value.TLabel",
            ),
            (
                "Cap",
                "skill_cap",
                TEXTS.get("default_skill_cap", ""),
                "Value.TLabel",
            ),
            (
                "Session Gain",
                "skill_session",
                TEXTS.get("default_skill_session", ""),
                "Gold.TLabel",
            ),
            (
                "Gain / hr",
                "skill_gain_rate",
                TEXTS.get("default_skill_gain_rate", ""),
                "Gold.TLabel",
            ),
        ]
        for idx, (label_text, key, default_val, val_style) in enumerate(rows):
            ttk.Label(stats_grid, text=label_text, style="Muted.TLabel").grid(
                row=idx, column=0, sticky="w", padx=(0, 12), pady=4
            )
            var = tk.StringVar(value=default_val)
            val_label = ttk.Label(
                stats_grid, textvariable=var, style=val_style, anchor="e"
            )
            val_label.grid(row=idx, column=1, sticky="ew", pady=4)
            self._vars[key] = var
            self._widgets[key] = val_label

        progress = ttk.Progressbar(
            stats_frame,
            style="Gold.Horizontal.TProgressbar",
            orient=tk.HORIZONTAL,
            mode="determinate",
            maximum=100.0,
            value=0.0,
        )
        progress.pack(fill=tk.X, pady=(10, 0))
        self._widgets["skill_progress"] = progress

        # Activity log
        log_frame = ttk.LabelFrame(container, text="Activity", padding=(10, 6))
        log_frame.pack(fill=tk.X, pady=(0, 12))
        log_text = tk.Text(
            log_frame,
            height=4,
            bg=_PALETTE["surface"],
            fg=_PALETTE["muted"],
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=0,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=("TkDefaultFont", 9),
        )
        log_text.pack(fill=tk.X)
        self._widgets["activity_log"] = log_text

        # Action button
        toggle_btn = ttk.Button(
            container, text="Start", style="Start.TButton", state=tk.DISABLED
        )
        toggle_btn.pack(fill=tk.X)
        self._widgets["toggle"] = toggle_btn

        # Status footer (split cells)
        footer = tk.Frame(self.root, bg=_PALETTE["bg"], padx=16, pady=8)
        footer.pack(side=tk.BOTTOM, fill=tk.X)

        left_cell = tk.Frame(
            footer,
            bg=_PALETTE["status_bg"],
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
        self._vars["status_bar"] = status_var
        self._widgets["status_bar"] = status_bar

        right_cell = tk.Frame(
            footer,
            bg=_PALETTE["status_bg"],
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
        self._vars["char_name"] = char_var
        self._widgets["char_name"] = char_label

    def Element(self, key: str) -> _ElementProxy:
        """Return a thread-safe proxy for the widget identified by key."""
        return _ElementProxy(self, key)

    def update_element(self, key: str, value: Any = None, **kwargs: Any) -> None:
        """Schedule a thread-safe widget update on the Tk main loop."""
        if self._closing:
            return
        self.root.after(0, lambda: self._apply_update(key, value, kwargs))

    def _apply_update(self, key: str, value: Any, kwargs: Dict[str, Any]) -> None:
        if self._closing:
            return
        widget = self._widgets.get(key)
        if widget is None:
            return

        if key == "skill_combo" and "values" in kwargs:
            values = list(kwargs["values"])
            widget["values"] = values
            if values and self._vars[key].get() not in values:
                self._vars[key].set(values[0])

        if "filename" in kwargs and key == "skill_flag":
            img_path = _resolve_asset_path(kwargs["filename"])
            img = tk.PhotoImage(file=img_path)
            self._images[key] = img
            widget.configure(image=img)

        if "running" in kwargs and key == "toggle":
            running = bool(kwargs["running"])
            widget.configure(
                text="Stop" if running else "Start",
                style="Stop.TButton" if running else "Start.TButton",
                state=tk.NORMAL,
            )

        if "disabled" in kwargs:
            if key == "skill_combo":
                widget.configure(
                    state=tk.DISABLED if kwargs["disabled"] else "readonly"
                )
            else:
                widget.configure(
                    state=tk.DISABLED if kwargs["disabled"] else tk.NORMAL
                )

        if key == "skill_progress" and value is not None:
            widget.configure(value=float(value))

        if key == "activity_log":
            widget.configure(state=tk.NORMAL)
            if kwargs.get("clear"):
                widget.delete("1.0", tk.END)
            if value:
                stamp = dt.datetime.now().strftime("%H:%M:%S")
                widget.insert(tk.END, f"[{stamp}] {value}\n")
                lines = int(widget.index("end-1c").split(".")[0])
                if lines > 50:
                    widget.delete("1.0", f"{lines - 50}.0")
                widget.see(tk.END)
            widget.configure(state=tk.DISABLED)

        if value is not None and key in self._vars:
            self._vars[key].set(str(value))

    def get_skill_choice(self) -> str:
        """Return the currently selected skill name."""
        return self._vars["skill_combo"].get()

    def bind_skill_selected(self, callback: Callable[[str], None]) -> None:
        """Bind a callback for skill dropdown selection changes."""
        combo = self._widgets["skill_combo"]

        def _on_selected(_evt) -> None:
            combo.selection_clear()
            self.root.focus_set()
            callback(self.get_skill_choice())

        combo.bind("<<ComboboxSelected>>", _on_selected)

    def bind_toggle(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the Start/Stop toggle button."""
        self._widgets["toggle"].configure(command=callback)

    def bind_pick_target(self, callback: Callable[[], None]) -> None:
        """Bind a callback for the Pick Target button."""
        self._widgets["pick_target"].configure(command=callback)

    def bind_close(self, callback: Callable[[], None]) -> None:
        """Bind a cleanup callback for the window close event."""

        def _on_close() -> None:
            self._closing = True
            callback()
            self.root.destroy()

        self.root.protocol("WM_DELETE_WINDOW", _on_close)

    def mainloop(self) -> None:
        """Start the Tkinter event loop."""
        self.root.mainloop()
