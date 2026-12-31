"""Color palette and ttk theme for the training window."""

import tkinter as tk
from tkinter import ttk

PALETTE = {
    "bg": "#efe6de",
    "surface": "#efe6de",
    "border": "#c5b3a1",
    "panel_border": "#d3c4b5",
    "fg": "#463527",
    "muted": "#6e5a49",
    "gold": "#8c5e14",
    "char_fg": "#72685f",
    "accent": "#b89b6a",
    "start": "#cfd9c6",
    "start_active": "#c1cfb4",
    "start_fg": "#2b472a",
    "stop": "#873c36",
    "stop_active": "#71312c",
    "stop_fg": "#fff9f3",
    "disabled_bg": "#e4d7ca",
    "disabled_fg": "#8f7e6e",
    "status_bg": "#d9cab9",
    "plan_active": "#dce5d5",
    "plan_active_fg": "#2b472a",
}


def configure_styles(root: tk.Tk) -> None:
    """Apply the trainer theme before constructing any widgets."""
    root.configure(bg=PALETTE["bg"])
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    base_font = ("TkDefaultFont", 10)
    bold_font = ("TkDefaultFont", 10, "bold")
    title_font = ("TkDefaultFont", 11, "bold")

    style.configure(
        ".",
        background=PALETTE["bg"],
        foreground=PALETTE["fg"],
        font=base_font,
    )
    style.configure("TFrame", background=PALETTE["bg"])
    style.configure("Card.TFrame", background=PALETTE["surface"])
    style.configure(
        "TLabelframe",
        background=PALETTE["surface"],
        bordercolor=PALETTE["panel_border"],
        relief="solid",
        borderwidth=1,
    )
    style.configure(
        "TLabelframe.Label",
        background=PALETTE["surface"],
        foreground=PALETTE["gold"],
        font=title_font,
    )
    style.configure(
        "TLabel",
        background=PALETTE["surface"],
        foreground=PALETTE["fg"],
    )
    style.configure(
        "Muted.TLabel",
        background=PALETTE["surface"],
        foreground=PALETTE["muted"],
        font=bold_font,
    )
    style.configure(
        "Value.TLabel",
        background=PALETTE["surface"],
        foreground=PALETTE["fg"],
        font=base_font,
    )
    style.configure(
        "Gold.TLabel",
        background=PALETTE["surface"],
        foreground=PALETTE["gold"],
        font=base_font,
    )
    style.configure(
        "Header.TLabel",
        background=PALETTE["bg"],
        foreground=PALETTE["muted"],
        font=bold_font,
    )
    style.configure("Running.TLabel", foreground=PALETTE["plan_active_fg"],
                    font=bold_font)
    style.configure("Score.TLabel", font=("TkDefaultFont", 17, "bold"))
    style.configure("Status.TFrame", background=PALETTE["status_bg"])
    style.configure(
        "Status.TLabel",
        background=PALETTE["status_bg"],
        foreground=PALETTE["fg"],
        font=("TkDefaultFont", 9),
    )
    style.configure(
        "StatusMuted.TLabel",
        background=PALETTE["status_bg"],
        foreground=PALETTE["char_fg"],
        font=("TkDefaultFont", 9, "bold"),
    )
    root.option_add("*TCombobox*Listbox.background", PALETTE["surface"])
    root.option_add("*TCombobox*Listbox.foreground", PALETTE["fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", PALETTE["status_bg"])
    root.option_add("*TCombobox*Listbox.selectForeground", PALETTE["fg"])

    style.configure(
        "TCombobox",
        fieldbackground=PALETTE["surface"],
        background=PALETTE["status_bg"],
        foreground=PALETTE["fg"],
        arrowcolor=PALETTE["fg"],
        bordercolor=PALETTE["border"],
        lightcolor=PALETTE["surface"],
        darkcolor=PALETTE["border"],
        arrowsize=18,
        padding=(8, 5),
    )
    style.map(
        "TCombobox",
        fieldbackground=[
            ("readonly", PALETTE["surface"]),
            ("disabled", PALETTE["disabled_bg"]),
        ],
        foreground=[
            ("readonly", PALETTE["fg"]),
            ("disabled", PALETTE["disabled_fg"]),
        ],
        selectbackground=[("readonly", PALETTE["surface"])],
        selectforeground=[("readonly", PALETTE["fg"])],
        bordercolor=[("focus", PALETTE["accent"])],
    )
    for name, background, foreground, active, padding in (
        ("Start", "start", "start_fg", "start_active", (12, 5)),
        ("Stop", "stop", "stop_fg", "stop_active", (12, 5)),
        ("Secondary", "disabled_bg", "fg", "status_bg", (8, 4)),
    ):
        selector = f"{name}.TButton"
        style.configure(
            selector,
            background=PALETTE[background],
            foreground=PALETTE[foreground],
            bordercolor=PALETTE["border"],
            borderwidth=1,
            padding=padding,
            font=base_font if name == "Secondary" else bold_font,
        )
        style.map(
            selector,
            background=[
                ("disabled", PALETTE["disabled_bg"]),
                ("active", PALETTE[active]),
            ],
            foreground=[("disabled", PALETTE["disabled_fg"])],
        )
    # The base theme turns disabled and hovered checkboxes grey.
    style.map(
        "TCheckbutton",
        background=[
            ("disabled", PALETTE["bg"]),
            ("active", PALETTE["bg"]),
        ],
        foreground=[("disabled", PALETTE["disabled_fg"])],
    )
    style.configure(
        "Details.TButton",
        background=PALETTE["bg"],
        foreground=PALETTE["gold"],
        font=(*base_font, "underline"),
        borderwidth=0,
        padding=2,
        anchor="w",
    )
    style.configure(
        "Gold.Horizontal.TProgressbar",
        troughcolor=PALETTE["status_bg"],
        background=PALETTE["accent"],
        bordercolor=PALETTE["border"],
        thickness=10,
    )
    style.configure(
        "Plan.Treeview",
        background=PALETTE["surface"],
        fieldbackground=PALETTE["surface"],
        foreground=PALETTE["fg"],
        rowheight=26,
        bordercolor=PALETTE["border"],
    )
    style.configure(
        "Plan.Treeview.Heading",
        background=PALETTE["status_bg"],
        foreground=PALETTE["muted"],
        font=bold_font,
    )
    style.map(
        "Plan.Treeview",
        background=[("selected", PALETTE["accent"])],
        foreground=[("selected", PALETTE["fg"])],
    )
