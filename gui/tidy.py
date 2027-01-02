"""Window for sorting backpack items into bags and chests by category."""

from __future__ import annotations

import threading
import tkinter as tk
from functools import partial
from tkinter import ttk

from stealth import BankLayer, ObjAtLayer

from gui.styles import PALETTE
from gui.updates import UpdateQueue
from logger import logger
from packages.client import character
from packages.events import Status
from packages.tidying import (
    CATEGORIES,
    Tidy,
    TidyStopped,
    destination,
    pick_destination,
    scan,
)

LEAVE, PICK = "Leave", "Pick in game…"
_TICKED, _UNTICKED = "☑", "☐"
_OUTSIDE_WARNING = (
    "Trainers can't use items moved outside your backpack unless you pick that "
    "container for training."
)


def destination_labels(destinations) -> dict:
    """Map each destination's serial to a unique label."""
    labels = {}
    for target in destinations:
        base = target.name if target.in_backpack else f"{target.name} (outside)"
        label, number = base, 1
        while label in labels.values():
            number += 1
            label = f"{base} #{number}"
        labels[target.serial] = label
    return labels


def will_move(item, target: int, ticked: bool = True) -> bool:
    """Report whether an item would move to its category's destination."""
    return bool(ticked and target and not item.problem and target not in item.holders)


def item_note(item, target: int, label: str, ticked: bool) -> str:
    """Describe what Tidy would do with one item."""
    if item.problem:
        return f"Stays: {item.problem}"
    if target and target in item.holders:
        return "Already there"
    return f"Moves to {label}" if will_move(item, target, ticked) else "Stays"


def tidy_summary(tidy) -> str:
    """Summarize a finished run in one line."""
    text = f"Moved {tidy.moved} of {len(tidy.results)}."
    if tidy.stop_detail:
        return f"{text} Ended early: {tidy.stop_detail}."
    left = tidy.moved < len(tidy.results)
    return f"{text} See Notes for what stayed." if left else text


class TidyWindow:
    """Modal item list; ``start_run`` moves items as the trainer's own run.

    Listing the backpack and picking a container use a worker thread here.
    """

    def __init__(self, parent, character_id: str, settings, start_run) -> None:
        self._character_id = character_id
        self._start_run = start_run
        self._settings = settings
        # Saved containers stay chosen here even while they are out of reach.
        saved = settings.tidy(character_id)
        self._targets = {key: saved[key] for key in CATEGORIES if key in saved}
        self._items = {}
        self._destinations = {}
        self._labels = {}
        # Never pruned: a failed read or closed bag must not tick an item again.
        self._unticked = set()
        self._notes = {}
        self._combos = {}
        self._tidy = None
        self._closing = False
        self._summary = ""
        self._stop = threading.Event()
        self.worker = None
        self._build(parent)
        self._updates = UpdateQueue(self._dialog, self._apply)
        self._updates.drain()
        self._refresh()

    def _build(self, parent) -> None:
        dialog = self._dialog = tk.Toplevel(parent)
        dialog.title("Tidy Backpack")
        dialog.geometry("980x700")
        dialog.minsize(900, 700)
        dialog.transient(parent)
        dialog.protocol("WM_DELETE_WINDOW", self.close)
        dialog.bind("<Escape>", lambda _event: self.close())

        body = ttk.Frame(dialog, padding=12)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(
            body,
            text="Choose where each category goes. Untick anything that should stay.\n"
            "To list your bank box, open it in the game, then click Refresh.",
        ).pack(fill=tk.X, pady=(0, 8))

        # Packed before the list so a short window never hides the buttons.
        actions = ttk.Frame(body)
        actions.pack(side=tk.BOTTOM, fill=tk.X)
        self._status = tk.StringVar(master=dialog)
        status = ttk.Label(body, textvariable=self._status, wraplength=860)
        status.pack(side=tk.BOTTOM, fill=tk.X, pady=8)

        self._build_choices(body)
        self._build_list(body)

        self._tidy_button = ttk.Button(
            actions, text="Tidy", width=10, command=self._on_tidy
        )
        self._tidy_button.pack(side=tk.RIGHT, fill=tk.Y)
        self._refresh_button = ttk.Button(
            actions, text="Refresh", style="Secondary.TButton", command=self._refresh
        )
        self._refresh_button.pack(side=tk.RIGHT, fill=tk.Y, padx=6)
        self._warning = tk.StringVar(master=dialog)
        ttk.Label(actions, textvariable=self._warning, wraplength=600).pack(
            side=tk.LEFT
        )

        dialog.update_idletasks()
        dialog.wait_visibility()
        dialog.grab_set()
        self._tree.focus_set()

    def _build_choices(self, body) -> None:
        panel = ttk.LabelFrame(body, text="Move to", padding=10)
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(10, 0))
        for key, label in CATEGORIES.items():
            ttk.Label(panel, text=label).pack(anchor="w")
            combo = ttk.Combobox(panel, state="readonly", width=28)
            combo.pack(fill=tk.X, pady=(2, 6))
            combo.bind(
                "<<ComboboxSelected>>", lambda _event, key=key: self._on_choice(key)
            )
            self._combos[key] = combo

    def _build_list(self, body) -> None:
        frame = ttk.Frame(body)
        frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        columns = (
            ("#0", "Item", 230, "w"),
            ("amount", "Amount", 65, "center"),
            ("place", "In", 100, "w"),
            ("note", "Notes", 240, "w"),
        )
        self._tree = ttk.Treeview(
            frame,
            columns=[key for key, *_ in columns[1:]],
            show="tree headings",
            style="Plan.Treeview",
            selectmode="browse",
        )
        for key, heading, width, anchor in columns:
            self._tree.heading(key, text=heading)
            stretch = key in ("#0", "note")
            self._tree.column(key, width=width, anchor=anchor, stretch=stretch)
        self._tree.tag_configure("kept", foreground=PALETTE["disabled_fg"])
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._tree.bind("<ButtonRelease-1>", self._on_click)
        self._tree.bind("<space>", self._on_space)

    @property
    def busy(self) -> bool:
        """Report whether client work is still running."""
        return self.worker is not None or self._tidy is not None

    def _start(self, target, *args) -> None:
        self.worker = threading.Thread(target=target, args=args, daemon=True)
        self._sync()
        try:
            self.worker.start()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Could not start Tidy background task.")
            self.worker = None
            self._status.set(f"Could not start ({type(exc).__name__}). Try again.")
            self._sync()

    def _refresh(self, *, keep_notes: bool = False) -> None:
        if self.busy:
            return
        if not keep_notes:
            self._notes = {}
        self._status.set("Reading your backpack…")
        self._start(self._scan, dict(self._targets))

    def _scan(self, wanted) -> None:
        """List items and check the saved containers, off the Tk thread."""
        items, found, problems = [], {}, []
        try:
            current = character.identity()
            if not current:
                raise ConnectionError("Stealth disconnected")
            if current != self._character_id:
                raise TidyStopped("Your character changed. Close this window")
            items, bags, closed = scan(self._stop)
            found = {bag.serial: bag for bag in bags}
            bank = int(ObjAtLayer(BankLayer()) or 0)
            for serial in dict.fromkeys([bank, *wanted.values()]):
                if not serial or serial in found:
                    continue
                try:
                    found[serial] = destination(serial)
                except TidyStopped as exc:
                    uses = [CATEGORIES[k] for k, v in wanted.items() if v == serial]
                    if uses:
                        problems.append(f"{', '.join(uses)}: {exc}.")
            if closed:
                problems.append(
                    f"Could not see inside {', '.join(closed)}. "
                    "Open it in the game, then click Refresh."
                )
        except TidyStopped as exc:
            problems.append(f"{exc}.")
        except ConnectionError:
            problems.append("Stealth disconnected.")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Could not list the backpack.")
            problems.append(f"Could not read your backpack ({type(exc).__name__}).")
        self._updates.post("scanned", (items, found, " ".join(problems)))

    def _on_choice(self, key: str) -> None:
        choice = self._combos[key].get()
        if choice == PICK:
            self._show_choices()
            self._status.set(
                f"Click a bag or chest in the game for {CATEGORIES[key]} "
                "(15 seconds)."
            )
            self._start(self._pick, key)
            return
        serials = {label: serial for serial, label in self._labels.items()}
        self._choose(key, serials.get(choice, 0))

    def _choose(self, key: str, serial: int) -> None:
        if serial:
            self._targets[key] = serial
        else:
            self._targets.pop(key, None)
        saved = self._settings.save_tidy(self._character_id, key, serial)
        self._status.set("" if saved else "Could not save this choice for next time.")
        self._notes = {}
        self._show_choices()
        self._show_items()
        self._sync()

    def _pick(self, key: str) -> None:
        target, error = None, ""
        try:
            target = pick_destination(self._stop)
            current = character.identity()
            if not current:
                target, error = None, "Stealth disconnected"
            elif current != self._character_id:
                target, error = None, "the character changed"
        except TidyStopped as exc:
            error = str(exc)
        except ConnectionError:
            error = "Stealth disconnected"
        except Exception as exc:  # noqa: BLE001
            logger.exception("Could not pick a container.")
            error = f"unexpected error ({type(exc).__name__})"
        self._updates.post("picked", (key, target, error))

    def _moves(self) -> list:
        moves = []
        for serial, item in self._items.items():
            target = self._target(item.category)
            if will_move(item, target, serial not in self._unticked):
                moves.append((item, self._destinations[target]))
        return moves

    def _target(self, category: str) -> int:
        """Return a category's destination if it can be used now."""
        serial = self._targets.get(category, 0)
        return serial if serial in self._destinations else 0

    def _on_tidy(self) -> None:
        if self._tidy is not None:
            self._tidy.terminate()
            self._status.set("Stopping…")
            return
        moves = self._moves()
        if self.busy or not moves:
            return
        self._notes = {}
        self._tidy = self._start_run(
            partial(Tidy, moves),
            self._show_event,
            partial(self._updates.post, "tidied"),
        )
        if self._tidy is None:
            self._status.set("Could not start tidying. Try again.")
        self._sync()

    def _show_event(self, event) -> None:
        """Queue the run's progress from its worker thread."""
        if isinstance(event, Status):
            self._updates.post("status", event.message)

    def _apply(self, key: str, value, _kwargs) -> None:
        if key == "status":
            # A late progress line must not hide that a stop is in progress.
            if self._tidy is not None and not self._tidy.stopping:
                self._status.set(value)
            return
        self.worker = None
        if key == "tidied":
            self._tidy = None
        if self._closing:
            self._destroy()
        elif key == "scanned":
            self._show_scan(*value)
        elif key == "picked":
            self._show_pick(*value)
        elif key == "tidied":
            self._notes = {
                result.item.serial: f"Stayed: {result.reason}"
                for result in value.results
                if result.reason
            }
            self._summary = tidy_summary(value)
            self._refresh(keep_notes=True)

    def _show_pick(self, key: str, target, error: str) -> None:
        if target is None:
            self._status.set(
                f"Not changed: {error}." if error else "No container was picked."
            )
            self._sync()
            return
        self._destinations.setdefault(target.serial, target)
        self._labels = destination_labels(self._destinations.values())
        self._choose(key, target.serial)

    def _show_scan(self, items, destinations, problems: str) -> None:
        self._items = {item.serial: item for item in items}
        self._destinations = destinations
        self._labels = destination_labels(destinations.values())
        self._show_choices()
        self._show_items()
        message = problems
        if not message and not items:
            message = "Nothing to tidy."
        self._status.set(f"{self._summary} {message}".strip())
        self._summary = ""
        self._sync()

    def _show_choices(self) -> None:
        for key, combo in self._combos.items():
            combo.configure(values=[LEAVE, *self._labels.values(), PICK])
            combo.set(self._labels.get(self._target(key), LEAVE))
        chosen = [self._target(key) for key in CATEGORIES]
        outside = any(
            serial and not self._destinations[serial].in_backpack for serial in chosen
        )
        self._warning.set(_OUTSIDE_WARNING if outside else "")

    def _show_items(self) -> None:
        """Redraw the list, keeping collapsed categories and the position."""
        tree = self._tree
        collapsed = {key for key in tree.get_children() if not tree.item(key, "open")}
        focus, position = tree.focus(), tree.yview()[0]
        tree.delete(*tree.get_children())
        for key, label in CATEGORIES.items():
            items = [item for item in self._items.values() if item.category == key]
            if not items:
                continue
            target = self._target(key)
            free = [item for item in items if not item.problem]
            ticked = [item for item in free if item.serial not in self._unticked]
            mark = _TICKED if len(ticked) == len(free) else _UNTICKED
            count = sum(will_move(item, target) for item in ticked)
            tree.insert(
                "",
                "end",
                iid=key,
                text=f"{mark}  {label}" if free else label,
                values=(len(items), "", f"{count} to move" if target else ""),
                open=key not in collapsed,
            )
            for item in items:
                chosen = item.serial not in self._unticked
                note = item_note(item, target, self._labels.get(target, ""), chosen)
                if not item.problem:
                    note = self._notes.get(item.serial, note)
                mark = "" if item.problem else (_TICKED if chosen else _UNTICKED)
                tree.insert(
                    key,
                    "end",
                    iid=str(item.serial),
                    text=f"{mark}  {item.name}".strip(),
                    values=(item.quantity, item.place or "Backpack", note),
                    tags=("kept",) if item.problem else (),
                )
        if focus and tree.exists(focus):
            tree.focus(focus)
            tree.selection_set(focus)
        tree.yview_moveto(position)

    def _on_click(self, event) -> None:
        region = self._tree.identify_region(event.x, event.y)
        arrow = "indicator" in self._tree.identify_element(event.x, event.y)
        if region in ("tree", "cell") and not arrow:
            self._toggle(self._tree.identify_row(event.y))

    def _on_space(self, _event) -> str:
        self._toggle(self._tree.focus())
        return "break"  # Tk would also fold the category.

    def _toggle(self, row: str) -> None:
        """Tick or untick one item, or every item in a category."""
        if self.busy or not row:
            return
        if row in CATEGORIES:
            chosen = [i for i in self._items.values() if i.category == row]
        else:
            chosen = [self._items[int(row)]]
        serials = {item.serial for item in chosen if not item.problem}
        if not serials:
            return
        if serials & self._unticked:
            self._unticked -= serials
        else:
            self._unticked |= serials
        self._show_items()
        self._sync()

    def _sync(self) -> None:
        """Match the controls to the current work and choices."""
        tidying = self._tidy is not None
        ready = not self.busy and bool(self._moves())
        self._tidy_button.configure(
            text="Stop" if tidying else "Tidy",
            style="Stop.TButton" if tidying else "Start.TButton",
            state=tk.NORMAL if tidying or ready else tk.DISABLED,
        )
        self._refresh_button.configure(state=tk.DISABLED if self.busy else tk.NORMAL)
        for combo in self._combos.values():
            combo.configure(state=tk.DISABLED if self.busy else "readonly")

    def close(self) -> None:
        """Close now, or as soon as the current work has stopped."""
        self._closing = True
        self._stop.set()
        if self._tidy is not None:
            self._tidy.terminate()
        if self.busy:
            self._status.set("Stopping…")
        else:
            self._destroy()

    def _destroy(self) -> None:
        self._updates.close()
        self._dialog.destroy()

    def abandon(self) -> None:
        """Stop reading when the main window closes, which also ends the run."""
        self._closing = True
        self._updates.close()
        self._stop.set()
