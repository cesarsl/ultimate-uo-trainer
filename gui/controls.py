"""Shared control updates for training and in-game selection."""

# Key, initial label, and grid row in the instructions panel.
SELECTION_BUTTONS = (
    ("pick_target", "Pick Target", 1),
    ("resource_container", "Pick Resource Container", 1),
    ("bank_resources", "Resources: Use Bank Box", 2),
    ("output_container", "Pick Output Container", 3),
    ("bank_output", "Output: Use Bank Box", 4),
)
SELECTION_KEYS = tuple(key for key, _, _ in SELECTION_BUTTONS)


def lock_skill_controls(window, locked: bool) -> None:
    """Prevent changing skills, targets or containers during an operation."""
    for key in ("skill_combo", *SELECTION_KEYS):
        window.Element(key).Update(disabled=locked)


def set_training(window, running: bool) -> None:
    """Update the training toggle and selection controls together."""
    lock_skill_controls(window, running)
    window.Element("toggle").Update(running=running)
