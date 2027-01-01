"""Shared control updates for training and in-game selection."""

# Key, label, row and column in the instructions panel.
SELECTION_BUTTONS = (
    ("pick_target", "Pick Target", 1, 0),
    ("resource_container", "Pick Resources", 1, 0),
    ("bank_resources", "Use Bank", 1, 1),
    ("output_container", "Pick Output", 2, 0),
    ("bank_output", "Use Bank", 2, 1),
)
SELECTION_KEYS = tuple(key for key, *_ in SELECTION_BUTTONS)


def lock_state_name(state) -> str:
    """Name a skill or stat lock state; unknown values show a dash."""
    return {0: "Up", 1: "Down", 2: "Locked"}.get(state, "—")


def stat_rows(values=None, initial=None, states=None):
    """Keep observed locks separate from configured limits."""
    rows = {}
    for i, key in enumerate(("str", "dex", "int")):
        text = str(values[i]) if values else "—"
        if initial and values and values[i] != initial[i]:
            text += f" ({values[i] - initial[i]:+d})"
        rows[key] = text
        state = states.get(key) if states else None
        rows[key + "_state"] = lock_state_name(state)
    return rows


def lock_skill_controls(window, locked: bool) -> None:
    """Prevent changing skills, targets or containers during an operation."""
    stat_limits = tuple(f"stat_limit_{key}" for key in ("str", "dex", "int"))
    buttons = ("queue", "sell", "tidy", *SELECTION_KEYS)
    options = ("walk_radius", "health_limit", "resume")
    for key in ("skill_combo", *options, *buttons, *stat_limits):
        window.Element(key).Update(disabled=locked)


def set_training(window, running: bool, *, can_start: bool = True) -> None:
    """Update the training toggle and selection controls together."""
    lock_skill_controls(window, running)
    window.Element("toggle").Update(running=running)
    if not running and not can_start:
        window.Element("toggle").Update(disabled=True)
