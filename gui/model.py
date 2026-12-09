from pathlib import Path
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Dict, Optional, Tuple

from gui.config.window import IMAGES, SIZE, TEXTS, TITLE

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


class _ElementProxy:
    """Thread-safe PySimpleGUI-compatible wrapper around a tkinter/ttk widget."""

    def __init__(self, window: "TrainerWindow", key: str) -> None:
        self._window = window
        self._key = key

    def Update(self, value: Any = None, **kwargs: Any) -> None:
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

        self._widgets: Dict[str, tk.Widget] = {}
        self._vars: Dict[str, tk.StringVar] = {}
        self._images: Dict[str, tk.PhotoImage] = {}
        self._closing = False

        self._build_ui()

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        # Skill selector
        combo_var = tk.StringVar(value="Choose a skill...")
        skill_combo = ttk.Combobox(
            container,
            textvariable=combo_var,
            values=["Choose a skill..."],
            state="readonly",
        )
        skill_combo.pack(fill=tk.X, pady=(0, 12))
        self._vars["skill_combo"] = combo_var
        self._widgets["skill_combo"] = skill_combo

        # Middle split frames
        middle = ttk.Frame(container)
        middle.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
        middle.columnconfigure(0, weight=1, uniform="pane")
        middle.columnconfigure(2, weight=1, uniform="pane")
        middle.rowconfigure(0, weight=1)

        # Left: Instructions
        req_frame = ttk.LabelFrame(middle, text="Instructions", padding=12)
        req_frame.grid(row=0, column=0, sticky="nsew")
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

        # Separator
        sep = ttk.Separator(middle, orient=tk.VERTICAL)
        sep.grid(row=0, column=1, sticky="ns", padx=10)

        # Right: Training Information
        stats_frame = ttk.LabelFrame(middle, text="Training Information", padding=12)
        stats_frame.grid(row=0, column=2, sticky="nsew")

        flag_path = _resolve_asset_path(IMAGES.get("default_flag", ""))
        flag_img = tk.PhotoImage(file=flag_path)
        self._images["skill_flag"] = flag_img
        flag_label = ttk.Label(stats_frame, image=flag_img, anchor="center")
        flag_label.pack(fill=tk.X, pady=(0, 12))
        self._widgets["skill_flag"] = flag_label

        stats_grid = ttk.Frame(stats_frame)
        stats_grid.pack(fill=tk.BOTH, expand=True)
        stats_grid.columnconfigure(1, weight=1)

        rows = [
            ("Skill", "skill_name", TEXTS.get("default_skill_name", "")),
            ("Current", "skill_current", TEXTS.get("default_skill_current", "")),
            ("Real", "skill_real", TEXTS.get("default_skill_real", "")),
            ("Cap", "skill_cap", TEXTS.get("default_skill_cap", "")),
            ("Session Gain", "skill_session", TEXTS.get("default_skill_session", "")),
        ]
        for idx, (label_text, key, default_val) in enumerate(rows):
            ttk.Label(stats_grid, text=label_text).grid(
                row=idx, column=0, sticky="w", padx=(0, 16), pady=3
            )
            var = tk.StringVar(value=default_val)
            val_label = ttk.Label(stats_grid, textvariable=var, anchor="w")
            val_label.grid(row=idx, column=1, sticky="ew", pady=3)
            self._vars[key] = var
            self._widgets[key] = val_label

        # Buttons
        btn_frame = ttk.Frame(container)
        btn_frame.pack(fill=tk.X, pady=(0, 12))
        btn_frame.columnconfigure(0, weight=1)
        btn_frame.columnconfigure(1, weight=1)

        start_btn = ttk.Button(btn_frame, text="Start")
        start_btn.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self._widgets["start"] = start_btn

        stop_btn = ttk.Button(btn_frame, text="Stop", state=tk.DISABLED)
        stop_btn.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self._widgets["stop"] = stop_btn

        # Status bar
        status_var = tk.StringVar(value="")
        status_bar = ttk.Label(
            self.root,
            textvariable=status_var,
            relief=tk.SUNKEN,
            anchor="w",
            padding=(6, 3),
        )
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        self._vars["status_bar"] = status_var
        self._widgets["status_bar"] = status_bar

    def Element(self, key: str) -> _ElementProxy:
        return _ElementProxy(self, key)

    def update_element(self, key: str, value: Any = None, **kwargs: Any) -> None:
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

        if "disabled" in kwargs:
            widget.configure(state=tk.DISABLED if kwargs["disabled"] else tk.NORMAL)

        if value is not None and key in self._vars:
            self._vars[key].set(str(value))

    def get_skill_choice(self) -> str:
        return self._vars["skill_combo"].get()

    def bind_skill_selected(self, callback: Callable[[str], None]) -> None:
        combo = self._widgets["skill_combo"]
        combo.bind("<<ComboboxSelected>>", lambda _evt: callback(self.get_skill_choice()))

    def bind_start(self, callback: Callable[[], None]) -> None:
        self._widgets["start"].configure(command=callback)

    def bind_stop(self, callback: Callable[[], None]) -> None:
        self._widgets["stop"].configure(command=callback)

    def bind_close(self, callback: Callable[[], None]) -> None:
        def _on_close() -> None:
            self._closing = True
            callback()
            self.root.destroy()

        self.root.protocol("WM_DELETE_WINDOW", _on_close)

    def mainloop(self) -> None:
        self.root.mainloop()

