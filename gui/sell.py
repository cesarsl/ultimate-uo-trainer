"""Window for choosing plain items and selling them to a nearby vendor."""

from __future__ import annotations

import threading
import tkinter as tk
from functools import partial
from tkinter import ttk

from gui.styles import PALETTE
from gui.updates import UpdateQueue
from logger import logger
from packages.client import character
from packages.events import Status
from packages.selling import (
    VENDOR_RANGE,
    HiddenContents,
    Sale,
    SaleStopped,
    nearby_vendors,
    scan,
)

_TICKED, _UNTICKED = "☑", "☐"


def group_row(group, ticked: bool = False) -> tuple:
    """Format one group; kept items show the reason instead of a checkbox."""
    return (
        "" if group.problem else (_TICKED if ticked else _UNTICKED),
        group.name,
        f"0x{group.hue:04X}" if group.hue else "—",
        group.in_backpack or "—",
        group.in_container or "—",
        f"Kept: {group.problem}" if group.problem else "",
    )


def sale_summary(sale) -> str:
    """Summarize a finished sale in one line."""
    text = f"Sold {sale.sold} item{'' if sale.sold == 1 else 's'} for {sale.gold} gold."
    if sale.stop_detail:
        return f"{text} Ended early: {sale.stop_detail}."
    unsold = any(result.reason for result in sale.results)
    return f"{text} See Notes for items not sold." if unsold else text


def result_note(result) -> str:
    """Describe what happened to one group."""
    sold = f"Sold {result.sold}" if result.sold else "Not sold"
    return f"{sold}: {result.reason}" if result.reason else sold


class SellWindow:
    """Modal item list; sales run as the trainer's own run."""

    def __init__(self, parent, character_id: str, container: int, start_run) -> None:
        self._character_id = character_id
        self._start_run = start_run
        self._container = container
        self._groups = {}
        self._ticked = set()
        self._notes = {}
        self._vendors = []
        self._sale = None
        self._closing = False
        self._summary = ""
        self._scan_stop = threading.Event()
        self.worker = None
        self._build(parent)
        self._updates = UpdateQueue(self._dialog, self._apply)
        self._updates.drain()
        self._refresh()

    def _build(self, parent) -> None:
        dialog = self._dialog = tk.Toplevel(parent)
        dialog.title("Sell Items")
        dialog.geometry("760x460")
        dialog.minsize(620, 360)
        dialog.transient(parent)
        dialog.protocol("WM_DELETE_WINDOW", self.close)
        dialog.bind("<Escape>", lambda _event: self.close())

        body = ttk.Frame(dialog, padding=12)
        body.pack(fill=tk.BOTH, expand=True)
        source = "backpack and output container" if self._container else "backpack"
        ttk.Label(
            body,
            text=f"Tick what to sell from your {source}. Ticked rows are sold in full.",
        ).pack(fill=tk.X, pady=(0, 8))

        # Packed before the list so a short window never hides the buttons.
        actions = ttk.Frame(body)
        actions.pack(side=tk.BOTTOM, fill=tk.X)
        self._status = tk.StringVar(master=dialog)
        status = ttk.Label(body, textvariable=self._status, wraplength=720)
        status.pack(side=tk.BOTTOM, fill=tk.X, pady=8)

        frame = ttk.Frame(body)
        frame.pack(fill=tk.BOTH, expand=True)
        columns = (
            ("tick", "", 34, "center"),
            ("name", "Item", 190, "w"),
            ("hue", "Hue", 70, "center"),
            ("backpack", "Backpack", 80, "center"),
            ("container", "Container", 80, "center"),
            ("note", "Notes", 270, "w"),
        )
        self._tree = ttk.Treeview(
            frame,
            columns=[key for key, *_ in columns],
            show="headings",
            style="Plan.Treeview",
            selectmode="browse",
        )
        for key, heading, width, anchor in columns:
            self._tree.heading(key, text=heading)
            stretch = key in ("name", "note")
            self._tree.column(key, width=width, anchor=anchor, stretch=stretch)
        self._tree.tag_configure("kept", foreground=PALETTE["disabled_fg"])
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._tree.bind("<ButtonRelease-1>", self._on_click)
        self._tree.bind("<space>", lambda _event: self._toggle(self._tree.focus()))

        ttk.Label(actions, text="Vendor").pack(side=tk.LEFT, padx=(0, 6))
        self._vendor = ttk.Combobox(actions, state="readonly", width=34)
        self._vendor.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._vendor.bind("<<ComboboxSelected>>", lambda _event: self._sync())
        self._refresh_button = ttk.Button(
            actions, text="Refresh", style="Secondary.TButton", command=self._refresh
        )
        self._refresh_button.pack(side=tk.LEFT, fill=tk.Y, padx=6)
        self._sell_button = ttk.Button(
            actions, text="Sell", width=10, command=self._on_sell
        )
        self._sell_button.pack(side=tk.LEFT, fill=tk.Y)

        dialog.update_idletasks()
        dialog.wait_visibility()
        dialog.grab_set()
        self._tree.focus_set()

    @property
    def busy(self) -> bool:
        """Report whether a scan or sale still uses the client."""
        return self.worker is not None or self._sale is not None

    def _start(self, target, *args) -> None:
        self.worker = threading.Thread(target=target, args=args, daemon=True)
        self._sync()
        try:
            self.worker.start()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Could not start Sell background task.")
            self.worker = None
            self._status.set(f"Could not start ({type(exc).__name__}). Try again.")
            self._sync()

    def _refresh(self, *, keep_notes: bool = False) -> None:
        if self.busy:
            return
        if not keep_notes:
            self._notes = {}
        self._status.set("Reading your items…")
        self._start(self._scan)

    def _scan(self) -> None:
        groups, vendors, error = [], [], ""
        try:
            current = character.identity()
            if not current:
                raise ConnectionError("Stealth disconnected")
            if current != self._character_id:
                raise SaleStopped("Your character changed. Close this window.")
            vendors = nearby_vendors()
            groups = scan(
                self._container, self._scan_stop, character_id=self._character_id
            )
            current = character.identity()
            if not current:
                groups, vendors = [], []
                raise ConnectionError("Stealth disconnected")
            if current != self._character_id:
                groups, vendors = [], []
                raise SaleStopped("Your character changed. Close this window.")
        except SaleStopped as exc:
            groups, vendors = [], []
            if exc.reason != "manual":
                error = str(exc)
        except HiddenContents as exc:
            error = (
                f"Could not see inside {exc} in your backpack. "
                "Open it or move it out, then refresh."
            )
        except ConnectionError:
            groups, vendors = [], []
            error = "Stealth disconnected."
        except Exception as exc:  # noqa: BLE001
            logger.exception("Could not list items to sell.")
            error = f"Could not read your items ({type(exc).__name__})."
        self._updates.post("scanned", (groups, vendors, error))

    def _on_sell(self) -> None:
        if self._sale is not None:
            self._sale.terminate()
            self._status.set("Stopping…")
            return
        chosen = [self._groups[key] for key in self._groups if key in self._ticked]
        index = self._vendor.current()
        if self.busy or not chosen or index < 0:
            return
        self._notes = {}
        self._status.set("Checking your items…")
        self._sale = self._start_run(
            partial(Sale, chosen, self._vendors[index], self._container),
            self._show_event,
            partial(self._updates.post, "sold"),
        )
        if self._sale is None:
            self._status.set("Could not start the sale. Try again.")
        self._sync()

    def _show_event(self, event) -> None:
        """Queue the run's progress from its worker thread."""
        if isinstance(event, Status):
            self._updates.post("status", event.message)

    def _apply(self, key: str, value, _kwargs) -> None:
        if key == "status":
            # A late progress line must not hide that a stop is in progress.
            if self._sale is not None and not self._sale.stopping:
                self._status.set(value)
            return
        self.worker = None
        if key == "sold":
            self._sale = None
        if self._closing:
            self._destroy()
        elif key == "scanned":
            self._show_scan(*value)
        elif key == "sold":
            self._notes = {
                self._key(result.group): result_note(result)
                for result in value.results
            }
            self._summary = sale_summary(value)
            self._refresh(keep_notes=True)

    @staticmethod
    def _key(group) -> str:
        return f"{group.graphic}:{group.hue}"

    def _show_scan(self, groups, vendors, error: str) -> None:
        previous = self._vendor.current()
        chosen = self._vendors[previous].serial if previous >= 0 else 0
        self._groups = {self._key(group): group for group in groups}
        self._vendors = vendors
        self._ticked.clear()
        self._tree.delete(*self._tree.get_children())
        for key, group in self._groups.items():
            values = group_row(group)
            if not group.problem and key in self._notes:
                values = (*values[:-1], self._notes[key])
            tags = ("kept",) if group.problem else ()
            self._tree.insert("", "end", iid=key, values=values, tags=tags)
        self._vendor.configure(
            values=[f"{v.name} ({v.distance} tiles)" for v in vendors]
        )
        serials = [vendor.serial for vendor in vendors]
        self._vendor.set("")
        if vendors:
            self._vendor.current(serials.index(chosen) if chosen in serials else 0)
        message = error
        if not message and not vendors:
            message = (
                f"No vendors within {VENDOR_RANGE} tiles. "
                "Walk up to one, then click Refresh."
            )
        elif not message and not groups:
            message = "Nothing to sell here."
        self._status.set(f"{self._summary} {message}".strip())
        self._summary = ""
        self._sync()

    def _on_click(self, event) -> None:
        if self._tree.identify_region(event.x, event.y) == "cell":
            self._toggle(self._tree.identify_row(event.y))

    def _toggle(self, key: str) -> None:
        group = self._groups.get(key)
        if self.busy or group is None or group.problem:
            return
        self._ticked ^= {key}
        self._tree.set(key, "tick", group_row(group, key in self._ticked)[0])
        self._sync()

    def _sync(self) -> None:
        """Match the controls to the current work and selection."""
        selling = self._sale is not None
        ready = bool(self._ticked) and self._vendor.current() >= 0 and not self.busy
        self._sell_button.configure(
            text="Stop" if selling else "Sell",
            style="Stop.TButton" if selling else "Start.TButton",
            state=tk.NORMAL if selling or ready else tk.DISABLED,
        )
        self._refresh_button.configure(state=tk.DISABLED if self.busy else tk.NORMAL)
        self._vendor.configure(state=tk.DISABLED if self.busy else "readonly")

    def close(self) -> None:
        """Close now, or as soon as the current scan or sale has stopped."""
        self._closing = True
        self._scan_stop.set()
        if self._sale is not None:
            self._sale.terminate()
        if self.busy:
            self._status.set("Stopping…")
        else:
            self._destroy()

    def _destroy(self) -> None:
        self._updates.close()
        self._dialog.destroy()

    def abandon(self) -> None:
        """Stop listing items when the main window closes; Tk is going away.

        The main window stops its own run, including a sale.
        """
        self._closing = True
        self._updates.close()
        self._scan_stop.set()
