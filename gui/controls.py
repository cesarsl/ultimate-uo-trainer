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


def lock_skill_controls(window, locked: bool) -> None:
    """Prevent changing skills, targets or containers during an operation."""
    for key in ("skill_combo", *SELECTION_KEYS):
        window.Element(key).Update(disabled=locked)


def set_training(window, running: bool) -> None:
    """Update the training toggle and selection controls together."""
    lock_skill_controls(window, running)
    window.Element("toggle").Update(running=running)
