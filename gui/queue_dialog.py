"""Tkinter dialog for building, reordering and running a multi-skill queue."""

from __future__ import annotations

from packages.queue import QueuePlan, QueueStep


def parse_target_text(text: str) -> float | None:
    """Parse an optional target input; blank means the character's skill cap."""
    cleaned = text.strip()
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError as exc:
        raise ValueError(f"Invalid target: {cleaned!r}") from exc
    if not 0.0 < value <= 120.0:
        raise ValueError("Target must be between 0 and 120 (or blank for cap).")
    return value


def prompt_queue_steps(
    parent,
    skill_names: list[str],
    initial: QueuePlan | None = None,
) -> QueuePlan | None:
    """Open a modal queue builder dialog; return the chosen plan or None."""
    import tkinter as tk
    from tkinter import ttk

    result: dict[str, QueuePlan | None] = {"plan": None}
    steps: list[QueueStep] = list(initial.steps if initial else ())

    dialog = tk.Toplevel(parent)
    dialog.title("Skill Queue")
    dialog.geometry("460x430")
    dialog.minsize(445, 420)
    dialog.transient(parent)
    dialog.update_idletasks()
    dialog.wait_visibility()
    dialog.grab_set()

    body = ttk.Frame(dialog, padding=12)
    body.pack(fill=tk.BOTH, expand=True)

    add_row = ttk.Frame(body)
    add_row.pack(fill=tk.X, pady=(0, 8))
    ttk.Label(add_row, text="Skill").pack(side=tk.LEFT, padx=(0, 6))
    skill_var = tk.StringVar(value=skill_names[0] if skill_names else "")
    combo = ttk.Combobox(
        add_row, textvariable=skill_var, values=skill_names, state="readonly"
    )
    combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
    ttk.Label(add_row, text="Target").pack(side=tk.LEFT, padx=(10, 4))
    target_var = tk.StringVar(value="")
    target_entry = ttk.Entry(add_row, textvariable=target_var, width=6)
    target_entry.pack(side=tk.LEFT)
    add_btn = ttk.Button(add_row, text="Add", width=6)
    add_btn.pack(side=tk.LEFT, padx=(8, 0))

    list_frame = ttk.Frame(body)
    list_frame.pack(fill=tk.BOTH, expand=True)
    tree = ttk.Treeview(
        list_frame, columns=("order", "skill", "goal"), show="headings", height=8
    )
    tree.heading("order", text="#")
    tree.heading("skill", text="Skill")
    tree.heading("goal", text="Target")
    tree.column("order", width=36, anchor="center")
    tree.column("skill", width=230, anchor="w")
    tree.column("goal", width=90, anchor="w")
    scroll = ttk.Scrollbar(list_frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scroll.pack(side=tk.RIGHT, fill=tk.Y)

    error_var = tk.StringVar(value="Leave Target blank to train to skill cap.")
    error_label = ttk.Label(body, textvariable=error_var)
    error_label.pack(fill=tk.X, pady=(6, 8))

    controls = ttk.Frame(body)
    controls.pack(fill=tk.X, pady=(0, 8))

    def _selected_index() -> int | None:
        sel = tree.selection()
        return int(sel[0]) if sel else None

    def _refresh(select: int | None = None) -> None:
        for item in tree.get_children():
            tree.delete(item)
        for idx, step in enumerate(steps):
            goal = "Cap" if step.target is None else f"{step.target:.1f}"
            tree.insert("", "end", iid=str(idx), values=(idx + 1, step.skill, goal))
        if select is not None and 0 <= select < len(steps):
            iid = str(select)
            tree.selection_set(iid)
            tree.focus(iid)
            tree.see(iid)

    def _add(_event=None) -> None:
        skill = skill_var.get().strip()
        if not skill:
            error_var.set("Select a skill to add.")
            return
        try:
            target = parse_target_text(target_var.get())
        except ValueError as exc:
            error_var.set(str(exc))
            return
        steps.append(QueueStep(skill=skill, target=target))
        target_var.set("")
        error_var.set("")
        _refresh(len(steps) - 1)

    def _move(delta: int) -> None:
        idx = _selected_index()
        if idx is None:
            return
        new_idx = idx + delta
        if not 0 <= new_idx < len(steps):
            return
        steps[idx], steps[new_idx] = steps[new_idx], steps[idx]
        _refresh(new_idx)

    def _remove(_event=None) -> None:
        idx = _selected_index()
        if idx is None:
            return
        steps.pop(idx)
        next_idx = min(idx, len(steps) - 1) if steps else None
        _refresh(next_idx)

    def _clear() -> None:
        steps.clear()
        _refresh()

    def _run() -> None:
        if not steps:
            error_var.set("Add at least one skill before running the queue.")
            return
        result["plan"] = QueuePlan(list(steps), continue_var.get())
        dialog.destroy()

    def _cancel(_event=None) -> None:
        result["plan"] = None
        dialog.destroy()

    add_btn.configure(command=_add)
    target_entry.bind("<Return>", _add)
    tree.bind("<Delete>", _remove)
    dialog.bind("<Escape>", _cancel)
    ttk.Button(controls, text="Up", width=6, command=lambda: _move(-1)).pack(
        side=tk.LEFT, padx=(0, 4)
    )
    ttk.Button(controls, text="Down", width=6, command=lambda: _move(1)).pack(
        side=tk.LEFT, padx=(0, 4)
    )
    ttk.Button(controls, text="Remove", width=8, command=_remove).pack(
        side=tk.LEFT, padx=(0, 4)
    )
    ttk.Button(controls, text="Clear", width=7, command=_clear).pack(side=tk.LEFT)

    continue_var = tk.BooleanVar(
        dialog, value=bool(initial and initial.continue_on_failure)
    )
    ttk.Checkbutton(
        body, text="Skip a failed skill and continue", variable=continue_var
    ).pack(anchor="w", pady=(0, 8))

    actions = ttk.Frame(body)
    actions.pack(fill=tk.X)
    ttk.Button(actions, text="Run Queue", width=11, command=_run).pack(side=tk.RIGHT)
    ttk.Button(actions, text="Cancel", width=9, command=_cancel).pack(
        side=tk.RIGHT, padx=(0, 6)
    )

    _refresh(0 if steps else None)
    combo.focus_set()
    dialog.wait_window()
    return result["plan"]
